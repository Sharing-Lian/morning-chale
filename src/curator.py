from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from src.media_resolver import build_fallback_section_media
from src.models import (
    BriefingPointLLM,
    CuratedDigestLLM,
    DayAheadItemLLM,
    DigestItem,
    DigestSection,
    FetchReport,
    FinalDigest,
    RawArticle,
    SourceLink,
    TaxonomyConfig,
)
from src.weather_lunar import (
    DEFAULT_TIANHE_WEATHER,
    fetch_tianhe_weather,
    format_lunar_date_zh,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WEB_URL = "https://sharing-lian.github.io/morning-chale/"
_WEEKDAYS_ZH = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def format_issue_date_zh(dt: datetime) -> tuple[str, str]:
    """格式化中文日期与星期。"""
    return f"{dt.year}年{dt.month}月{dt.day}日", _WEEKDAYS_ZH[dt.weekday()]


def build_curator_input(fetch_report: FetchReport, taxonomy: TaxonomyConfig) -> str:
    """将过滤去重后的候选条目序列化为结构化策展输入。"""
    cat_map = {c.key: c for c in taxonomy.categories}
    grouped: dict[str, list[dict[str, str]]] = {c.key: [] for c in taxonomy.categories}

    for art in fetch_report.articles:
        grouped.setdefault(art.category, []).append(
            {
                "article_id": art.article_id,
                "source_name": art.source_name,
                "language": art.language,
                "published_at": art.published_at.isoformat() if art.published_at else "",
                "title": art.title,
                "summary": art.summary,
            }
        )

    payload = {
        "issue_date": fetch_report.fetched_at.date().isoformat(),
        "categories": [
            {
                "category_key": c.key,
                "category_name": c.name,
                "quota": c.quota,
                "style": c.style,
                "description": c.description,
                "candidates": grouped.get(c.key, []),
            }
            for c in taxonomy.categories
            if c.key in cat_map
        ],
    }
    return (
        "以下是今日经过时间窗过滤与基础去重后的候选 RSS 新闻列表。\n"
        "请严格按照系统提示词与 Schema 要求完成跨源聚类、筛选、中文改写与配额控制：\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )


def resolve_and_validate_digest(
    llm_output: CuratedDigestLLM,
    fetch_report: FetchReport,
    taxonomy: TaxonomyConfig,
    issue_dt: datetime,
    is_mock: bool = False,
) -> FinalDigest:
    """用原始 RSS 字典严格查表回填链接，彻底拦截任何不存在的 source_id。"""
    article_index: dict[str, RawArticle] = {
        art.article_id: art for art in fetch_report.articles if art.article_id
    }
    llm_sections = {sec.category_key: sec for sec in llm_output.sections}

    resolved_sections: list[DigestSection] = []
    for cat in taxonomy.categories:
        raw_sec = llm_sections.get(cat.key)
        resolved_items: list[DigestItem] = []

        if raw_sec:
            for item in raw_sec.items[: cat.quota]:
                seen_urls: set[str] = set()
                seen_sources: set[str] = set()
                valid_sources: list[SourceLink] = []
                for sid in item.source_ids:
                    art = article_index.get(sid.strip())
                    if art is None:
                        logger.warning("模型返回了无效的 source_id=%r，已丢弃", sid)
                        continue
                    source_key = art.source_name.strip().lower()
                    if art.url in seen_urls or source_key in seen_sources:
                        continue
                    seen_urls.add(art.url)
                    seen_sources.add(source_key)
                    valid_sources.append(
                        SourceLink(
                            source_name=art.source_name,
                            url=art.url,
                            image_url=art.image_url,
                        )
                    )

                if not valid_sources:
                    logger.warning(
                        "条目《%s》没有任何合法原始信源，已拦截丢弃", item.title
                    )
                    continue

                clean_title = item.title.strip().rstrip("。.")
                resolved_items.append(
                    DigestItem(
                        title=clean_title,
                        tag=item.tag.strip(),
                        metric=item.metric.strip(),
                        summary=item.summary.strip(),
                        sources=valid_sources,
                    )
                )

        resolved_sections.append(
            DigestSection(
                key=cat.key,
                name=cat.name,
                subtitle_en=cat.subtitle_en,
                accent_color=cat.accent_color,
                accent_bg=cat.accent_bg,
                style=cat.style,
                items=resolved_items,
            )
        )

    issue_date_zh, weekday_zh = format_issue_date_zh(issue_dt)
    lunar_date_zh = format_lunar_date_zh(issue_dt)
    weather_text = DEFAULT_TIANHE_WEATHER if is_mock else fetch_tianhe_weather()
    web_url = (os.getenv("WEB_DIGEST_URL") or DEFAULT_WEB_URL).strip()
    failed_names = [r.name for r in fetch_report.feed_results if not r.ok]

    # 若模型未返回导读或前瞻，按正文板块自动兜底补齐 3 条，保证 6 模块稳定完整
    briefing_points = list(llm_output.briefing_points[:3])
    if not briefing_points:
        fallback_order = ("world", "tech", "agritech")
        sec_lookup = {sec.key: sec for sec in resolved_sections}
        for sec_key in fallback_order:
            sec = sec_lookup.get(sec_key)
            if sec and sec.items:
                briefing_points.append(
                    BriefingPointLLM(text=sec.items[0].title, section_key=sec_key)  # type: ignore[arg-type]
                )

    day_ahead = list(llm_output.day_ahead[:3])
    if not day_ahead:
        date_short = issue_dt.strftime("%Y-%m-%d")
        day_ahead = [
            DayAheadItemLLM(
                time="09:30 CST · 广州天河",
                title="粤港澳大湾区科创与智慧农科动态跟进",
                desc="关注华南地区智慧育种田间转化与数字基础设施落地进展。",
                is_agri=True,
            ),
            DayAheadItemLLM(
                time="15:00 CST · 亚欧窗口",
                title="跨国经贸协调与科技供应链规则观察",
                desc="跟踪欧洲与亚太主要经济体监管声明及产业合作动向。",
                is_agri=False,
            ),
            DayAheadItemLLM(
                time=f"{date_short} · {llm_output.closing_slice.label}",
                title=llm_output.closing_slice.label,
                desc=llm_output.closing_slice.text,
                is_agri=False,
            ),
        ]

    return FinalDigest(
        brand_en=taxonomy.publication.brand_en,
        brand_display=taxonomy.publication.brand_display,
        tagline=taxonomy.publication.tagline,
        issue_date_zh=issue_date_zh,
        weekday_zh=weekday_zh,
        lunar_date_zh=lunar_date_zh,
        weather_text=weather_text,
        web_url=web_url,
        generated_at_iso=issue_dt.isoformat(),
        estimated_read_minutes=max(3, min(8, llm_output.estimated_read_minutes)),
        daily_pulse=llm_output.daily_pulse.strip(),
        briefing_points=briefing_points,
        sections=resolved_sections,
        day_ahead=day_ahead,
        closing_slice=llm_output.closing_slice,
        total_feeds=fetch_report.total_feeds,
        succeeded_feeds=fetch_report.succeeded_feeds,
        failed_feed_names=failed_names,
        section_media=build_fallback_section_media(issue_dt),
        is_mock=is_mock,
    )


def curate_with_gemini(
    fetch_report: FetchReport,
    taxonomy: TaxonomyConfig,
    issue_dt: datetime,
    prompt_path: Path | str | None = None,
    model_name: str | None = None,
) -> FinalDigest:
    """调用官方 google-genai SDK 并启用 Pydantic Structured Outputs 完成策展。"""
    if not fetch_report.articles:
        raise RuntimeError("没有可用候选新闻，无法执行 Gemini 策展。")

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("缺少 GEMINI_API_KEY 环境变量。本地调试请先配置或使用 --mock。")

    chosen_model = (model_name or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash").strip()
    fallback_models = ("gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite")
    candidate_models = list(dict.fromkeys([chosen_model, *fallback_models]))

    system_prompt_file = (
        Path(prompt_path) if prompt_path else PROJECT_ROOT / "prompts" / "editor_prompt.md"
    )
    system_instruction = system_prompt_file.read_text(encoding="utf-8")
    user_content = build_curator_input(fetch_report, taxonomy)

    client = genai.Client(api_key=api_key)
    gen_config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        response_mime_type="application/json",
        response_schema=CuratedDigestLLM,
        temperature=0.35,
    )

    response = None
    last_exc: Exception | None = None
    for idx, candidate in enumerate(candidate_models):
        try:
            if idx > 0:
                logger.info("切换备用 Gemini 模型重试：%s", candidate)
            response = client.models.generate_content(
                model=candidate,
                contents=user_content,
                config=gen_config,
            )
            logger.info("Gemini 策展成功，使用模型：%s", candidate)
            break
        except (genai_errors.ServerError, genai_errors.ClientError) as exc:
            last_exc = exc
            code = getattr(exc, "code", None)
            if isinstance(exc, genai_errors.ClientError) and code not in (404, 429):
                raise
            logger.warning("Gemini 模型 [%s] 暂不可用 (code=%s)，准备回退重试: %s", candidate, code, exc)
            if idx < len(candidate_models) - 1:
                time.sleep(3)

    if response is None:
        raise last_exc or RuntimeError("所有候选 Gemini 模型均调用失败。")

    parsed: CuratedDigestLLM | None = getattr(response, "parsed", None)
    if parsed is None:
        if not response.text:
            raise RuntimeError("Gemini 未返回有效结构化输出。")
        parsed = CuratedDigestLLM.model_validate_json(response.text)

    return resolve_and_validate_digest(
        llm_output=parsed,
        fetch_report=fetch_report,
        taxonomy=taxonomy,
        issue_dt=issue_dt,
        is_mock=False,
    )


def curate_mock(
    taxonomy: TaxonomyConfig,
    issue_dt: datetime,
    fetch_report: FetchReport | None = None,
) -> FinalDigest:
    """使用内置高质量模拟数据运行策展与查表回填，便于无密钥预览调试。"""
    from tests.mock_data import get_mock_curated_output, get_mock_fetch_report

    report = fetch_report or get_mock_fetch_report(issue_dt)
    llm_output = get_mock_curated_output()
    return resolve_and_validate_digest(
        llm_output=llm_output,
        fetch_report=report,
        taxonomy=taxonomy,
        issue_dt=issue_dt,
        is_mock=True,
    )
