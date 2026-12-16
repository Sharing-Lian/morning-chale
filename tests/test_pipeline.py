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
from src.history import filter_previously_sent, load_history, record_sent_digest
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

    assert len(feeds) == 18
    assert [c.key for c in taxonomy.categories] == [
        "world",
        "china",
        "tech",
        "agritech",
    ]
    assert [c.quota for c in taxonomy.categories] == [2, 3, 4, 3]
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
                category_key="world",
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
    world_sec = next(s for s in digest.sections if s.key == "world")
    assert len(world_sec.items) == 1
    assert len(world_sec.items[0].sources) == 1
    assert world_sec.items[0].sources[0].url == "https://feeds.bbci.co.uk/news/world-europe-mock-ecb-rates"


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
    assert "成功抓取 18 / 18 个原生信源" in html_doc
    assert "Morning Chale" in plain_doc

    # 天河 6 模块 + 天气 + 农历 + 网页跳转完整断言
    assert "中国 · 广州天河" in html_doc
    assert "农历冬月初八" in html_doc
    assert "01 · 今日导读" in html_doc
    assert "中国与广州本地" in html_doc
    assert "农业技术与智慧育种" in html_doc
    assert "05 · 今日前瞻" in html_doc
    assert "https://sharing-lian.github.io/morning-chale/" in html_doc

    # 去 AI / 去 SaaS 纸媒约束断言
    assert "border-radius:999px" not in html_doc
    assert "#161A23" not in html_doc
    assert "DAILY WORLD BRIEFING" not in html_doc
    assert "TODAY'S PULSE" not in html_doc
    assert "GLOBAL &amp; MACRO" not in html_doc
    assert "GLOBAL & MACRO" not in html_doc
    assert "&#8599;" not in html_doc
    assert "↗" not in html_doc

    # 天河暖纸邮件视觉与 4 张纪实配图断言（零 <script> 标签）
    assert "#FAF6F0" in html_doc
    assert "#8C2318" in html_doc
    assert "<script" not in html_doc.lower()
    assert html_doc.count("https://images.unsplash.com/photo-") == 4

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


def test_same_source_dedup_and_title_period_strip() -> None:
    taxonomy = load_taxonomy()
    issue_dt = datetime(2026, 12, 16, 7, 0, tzinfo=timezone(timedelta(hours=8)))
    report = get_mock_fetch_report(issue_dt)
    # 添加一条同源（BBC News World）不同 URL 的候选文章，验证同一条新闻只保留 1 个代表链接
    extra = RawArticle(
        article_id="N099",
        title="ECB rate path follow-up video",
        url="https://feeds.bbci.co.uk/news/world-europe-mock-video",
        summary="Follow up clip.",
        source_name="BBC News World",
        category="world",
        language="en",
        published_at=issue_dt,
    )
    report = report.model_copy(update={"articles": [*report.articles, extra]})

    llm_output = CuratedDigestLLM(
        daily_pulse="测试同源去重与标题清洗。",
        estimated_read_minutes=5,
        sections=[
            CuratedSectionLLM(
                category_key="world",
                items=[
                    CuratedItemLLM(
                        title="欧洲央行放缓降息节奏。",
                        summary="摘要正文。**核心结论。**",
                        source_ids=["N001", "N099", "N002"],
                    )
                ],
            )
        ],
        closing_slice=ClosingSliceLLM(label="今日切片", text="测试。"),
    )

    digest = resolve_and_validate_digest(llm_output, report, taxonomy, issue_dt)
    world_sec = next(s for s in digest.sections if s.key == "world")
    assert world_sec.items[0].title == "欧洲央行放缓降息节奏"
    assert [s.source_name for s in world_sec.items[0].sources] == [
        "BBC News World",
        "The Guardian World",
    ]


def test_per_feed_lookback_hours_config() -> None:
    feeds = {f.name: f for f in load_feeds()}
    assert feeds["The Economist"].lookback_hours == 168
    assert feeds["Nature Plants"].lookback_hours == 168
    assert feeds["Phys.org Agriculture"].lookback_hours == 72
    assert feeds["FT中文网"].lookback_hours == 72
    assert feeds["BBC News World"].lookback_hours is None


def test_cross_day_history_dedup_and_pruning(tmp_path: Path) -> None:
    hist_path = tmp_path / "sent_history.json"
    now_utc = datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc)
    taxonomy = load_taxonomy()
    digest = curate_mock(taxonomy=taxonomy, issue_dt=now_utc)

    record_sent_digest(hist_path, digest, retention_days=3, now_utc=now_utc)
    loaded = load_history(hist_path, retention_days=3, now_utc=now_utc)
    assert len(loaded) >= 10

    # 3 天内相同 URL（含追踪参数）与相似标题均应被过滤，全新新闻保留
    candidates = [
        RawArticle(
            title="Unrelated Fresh Story",
            url="https://feeds.bbci.co.uk/news/world-europe-mock-ecb-rates?utm_source=rss",
            summary="Same URL.",
            source_name="BBC News World",
            category="global",
        ),
        RawArticle(
            title="服务业薪资粘性未消，欧洲央行放缓降息节奏！",
            url="https://example.com/similar-title",
            summary="Similar title.",
            source_name="NYT World",
            category="global",
        ),
        RawArticle(
            title="Solid-state battery pilot line reaches 92% yield in Tokyo",
            url="https://example.com/brand-new-story",
            summary="Brand new story.",
            source_name="MIT Technology Review",
            category="ai_tech",
        ),
    ]
    kept, removed = filter_previously_sent(candidates, loaded)
    assert removed == 2
    assert len(kept) == 1
    assert kept[0].url == "https://example.com/brand-new-story"

    # 超过 3 天后历史记录应自动过期裁剪
    future_utc = now_utc + timedelta(days=4)
    expired = load_history(hist_path, retention_days=3, now_utc=future_utc)
    assert expired == []


def test_web_editorial_extract_and_render_default(tmp_path: Path) -> None:
    from src.web_publisher import DEFAULT_WEB_TEMPLATE_PATH, extract_default_issue, render_web_editorial

    html = DEFAULT_WEB_TEMPLATE_PATH.read_text(encoding="utf-8")
    issue = extract_default_issue(html)
    assert issue["id"] == "2026-12-16"
    assert len(issue["briefing"]) == 3
    assert len(issue["articles"]) == 12
    assert {a["section"] for a in issue["articles"]} == {"world", "china", "tech", "agritech"}
    assert len(issue["ahead"]) == 3

    out_path = tmp_path / "index.html"
    render_web_editorial(DEFAULT_WEB_TEMPLATE_PATH, out_path, digest=None)
    assert out_path.read_text(encoding="utf-8") == html


def test_web_editorial_build_and_inject_from_digest(tmp_path: Path) -> None:
    from src.main import run_pipeline
    from src.models import FinalDigest
    from src.web_publisher import (
        DEFAULT_WEB_TEMPLATE_PATH,
        build_web_issue_from_digest,
        extract_default_issue,
        render_web_editorial,
    )

    taxonomy = load_taxonomy()
    issue_dt = datetime(2026, 12, 16, 7, 0, tzinfo=timezone.utc)
    digest: FinalDigest = curate_mock(taxonomy=taxonomy, issue_dt=issue_dt)
    digest.sections[0].items[0].summary += " 含敏感标签</script>避免闭合。"

    base_issue = extract_default_issue(DEFAULT_WEB_TEMPLATE_PATH.read_text(encoding="utf-8"))
    web_issue = build_web_issue_from_digest(digest, base_issue)
    assert web_issue["id"] == "2026-12-16"
    assert len(web_issue["briefing"]) >= 2
    assert {a["section"] for a in web_issue["articles"]} == {"world", "china", "tech", "agritech"}
    assert len(web_issue["ahead"]) == 3

    expected_urls = {
        src.url for sec in digest.sections for item in sec.items for src in item.sources if src.url
    }
    injected_urls = {a["url"] for a in web_issue["articles"] if a.get("url")}
    assert injected_urls.issubset(expected_urls)

    rendered_path = render_web_editorial(
        DEFAULT_WEB_TEMPLATE_PATH,
        tmp_path / "web_editorial_out.html",
        digest=digest,
    )
    rendered_html = rendered_path.read_text(encoding="utf-8")
    assert rendered_html.strip().lower().startswith("<!doctype html>")
    assert rendered_html.strip().lower().endswith("</html>")
    assert "</script>避免闭合" not in rendered_html
    assert r"<\/script>避免闭合" in rendered_html
    for marker in ("MEDIA_ASSETS", "handleEditorialImgError", "resolveArticleUrl", "fetchTianheWeather"):
        assert marker in rendered_html

    reparsed = extract_default_issue(rendered_html)
    assert reparsed["id"] == web_issue["id"]
    assert len(reparsed["articles"]) == len(web_issue["articles"])

    web_cli_out = tmp_path / "cli_web.html"
    preview_path, json_path = run_pipeline(
        dry_run=True,
        use_mock=True,
        output_dir=tmp_path / "out",
        use_history=False,
        web_output=web_cli_out,
    )
    assert preview_path.exists()
    assert json_path.exists()
    assert web_cli_out.exists()


def test_weather_and_lunar_calendar_helpers() -> None:
    from datetime import date
    from src.weather_lunar import format_lunar_date_zh, format_open_meteo_payload

    assert format_lunar_date_zh(date(2026, 12, 16)) == "农历冬月初八"
    assert format_lunar_date_zh(date(2026, 2, 17)) == "农历正月初一"
    payload = {
        "current": {"relative_humidity_2m": 82, "weather_code": 61},
        "daily": {
            "temperature_2m_min": [11.4],
            "temperature_2m_max": [14.2],
            "precipitation_probability_max": [90],
        },
    }
    assert format_open_meteo_payload(payload) == "11°–14°C · 湿度 82% · 小雨 · 降水 90% 建议带伞"

