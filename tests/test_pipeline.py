from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.config_loader import load_feeds, load_taxonomy
from src.curator import curate_mock, resolve_and_validate_digest
from src.fetcher import (
    canonicalize_url,
    clean_html,
    deduplicate_articles,
    is_blocked,
    parse_feed_bytes,
)
from src.main import run_pipeline
from src.models import (
    ClosingSliceLLM,
    CuratedDigestLLM,
    CuratedItemLLM,
    CuratedSectionLLM,
    FeedConfig,
    RawArticle,
)
from src.renderer import format_inline_emphasis, render_html, render_plain_text
from tests.mock_data import get_mock_fetch_report


def test_configs_match_spec() -> None:
    feeds = load_feeds()
    taxonomy = load_taxonomy()

    assert len(feeds) == 14
    assert [c.key for c in taxonomy.categories] == [
        "global",
        "ai_tech",
        "business",
        "horizon",
    ]
    assert [c.quota for c in taxonomy.categories] == [2, 3, 2, 3]
    assert taxonomy.publication.brand_display == "Morning Chale"


def test_clean_html_and_blocklist() -> None:
    raw = "<p>Breaking &amp; <b>Important</b> news <script>alert(1)</script> update.</p>"
    assert clean_html(raw) == "Breaking & Important news update."

    taxonomy = load_taxonomy()
    assert is_blocked("Black Friday Best Deals on Headphones", "", taxonomy.blocked_keywords)
    assert is_blocked("突发", "限时特惠优惠码立减", taxonomy.blocked_keywords)
    assert not is_blocked("European Central Bank holds rates steady", "Macro policy update", taxonomy.blocked_keywords)


def test_url_canonicalization_and_title_dedup() -> None:
    u1 = canonicalize_url("https://Example.com/world/story/?utm_source=rss&id=42")
    u2 = canonicalize_url("https://example.com/world/story?id=42&fbclid=xyz")
    assert u1 == u2

    now = datetime.now(timezone.utc)
    a1 = RawArticle(
        title="Federal Reserve signals pause on interest rate cuts this winter",
        url="https://a.example.com/1?utm_source=x",
        summary="Short summary.",
        source_name="Source A",
        category="global",
        published_at=now,
    )
    a2 = RawArticle(
        title="Federal Reserve signals pause on interest rate cuts this winter!",
        url="https://b.example.com/2",
        summary="Much longer and more informative summary about Fed policy.",
        source_name="Source B",
        category="global",
        published_at=now,
    )
    deduped = deduplicate_articles([a1, a2])
    assert len(deduped) == 1
    assert deduped[0].source_name == "Source B"


def test_parse_feed_bytes_time_window() -> None:
    now = datetime(2026, 12, 16, 4, 0, tzinfo=timezone.utc)
    cutoff = now - timedelta(hours=36)
    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Test</title>
      <item>
        <title>Fresh Story</title>
        <link>https://example.com/fresh</link>
        <description>&lt;p&gt;Valid body&lt;/p&gt;</description>
        <pubDate>Wed, 16 Dec 2026 02:00:00 GMT</pubDate>
      </item>
      <item>
        <title>Stale Story</title>
        <link>https://example.com/stale</link>
        <description>Too old</description>
        <pubDate>Mon, 14 Dec 2026 01:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    feed = FeedConfig(name="TestFeed", category="global", url="https://example.com/rss")
    articles, raw_count = parse_feed_bytes(rss_xml, feed, cutoff)
    assert raw_count == 2
    assert len(articles) == 1
    assert articles[0].title == "Fresh Story"
    assert articles[0].summary == "Valid body"


def test_anti_hallucination_url_lookup() -> None:
    taxonomy = load_taxonomy()
    issue_dt = datetime(2026, 12, 16, 7, 0, tzinfo=timezone(timedelta(hours=8)))
    report = get_mock_fetch_report(issue_dt)

    llm_output = CuratedDigestLLM(
        daily_pulse="测试核心脉搏。",
        estimated_read_minutes=5,
        sections=[
            CuratedSectionLLM(
                category_key="global",
                items=[
                    CuratedItemLLM(
                        title="有效新闻合并假编号过滤",
                        summary="正文摘要，**核心结论在此。**",
                        source_ids=["N001", "N999_FAKE"],
                    ),
                    CuratedItemLLM(
                        title="完全虚构信源应被整条丢弃",
                        summary="这条不应出现。",
                        source_ids=["N888_FAKE"],
                    ),
                ],
            )
        ],
        closing_slice=ClosingSliceLLM(label="今日切片", text="测试切片。"),
    )

    digest = resolve_and_validate_digest(llm_output, report, taxonomy, issue_dt)
    global_sec = next(s for s in digest.sections if s.key == "global")
    assert len(global_sec.items) == 1
    assert len(global_sec.items[0].sources) == 1
    assert global_sec.items[0].sources[0].url == "https://feeds.bbci.co.uk/news/world-europe-mock-ecb-rates"


def test_renderer_escapes_html_and_builds_mobile_email(tmp_path: Path) -> None:
    escaped = str(format_inline_emphasis("正常文字 <script>bad()</script> 与 **核心加粗**"))
    assert "<script>" not in escaped
    assert "&lt;script&gt;" in escaped
    assert "<strong" in escaped and "核心加粗</strong>" in escaped

    taxonomy = load_taxonomy()
    issue_dt = datetime(2026, 12, 16, 7, 0, tzinfo=timezone(timedelta(hours=8)))
    digest = curate_mock(taxonomy=taxonomy, issue_dt=issue_dt)

    html_doc = render_html(digest)
    plain_doc = render_plain_text(digest)
    assert "MORNING CHALE" in html_doc
    assert "max-width:600px" in html_doc
    assert "成功抓取 14 / 14 个原生信源" in html_doc
    assert "Morning Chale" in plain_doc

    # 去 AI / 去 SaaS 纸媒约束断言
    assert "border-radius:999px" not in html_doc
    assert "#161A23" not in html_doc
    assert "DAILY WORLD BRIEFING" not in html_doc
    assert "TODAY'S PULSE" not in html_doc
    assert "GLOBAL &amp; MACRO" not in html_doc
    assert "GLOBAL & MACRO" not in html_doc
    assert "&#8599;" not in html_doc
    assert "↗" not in html_doc

    # 焦点条目单次加粗且不超过 25 字
    for section in digest.sections:
        for item in section.items:
            bolds = re.findall(r"\*\*(.+?)\*\*", item.summary)
            if section.style == "feature":
                assert len(bolds) == 1
                assert len(bolds[0]) <= 25

    preview_path, json_path = run_pipeline(dry_run=True, use_mock=True, output_dir=tmp_path)
    assert preview_path.exists() and preview_path.stat().st_size > 2000
    assert json_path.exists() and json_path.stat().st_size > 1000
