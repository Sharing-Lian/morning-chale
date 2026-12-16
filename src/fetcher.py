from __future__ import annotations

import asyncio
import calendar
import difflib
import html
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser
import httpx
from bs4 import BeautifulSoup

from src.models import FeedConfig, FeedFetchResult, FetchReport, RawArticle, TaxonomyConfig

logger = logging.getLogger(__name__)

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "ref",
    "source",
    "from",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "spm",
    "ocid",
    "cmpid",
}

_DEFAULT_HEADERS = {
    "User-Agent": (
        "MorningChaleBot/1.0 (+https://github.com/morning-chale; "
        "compatible; RSS Reader)"
    ),
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
}


def clean_html(raw_html: str | None, max_len: int = 420) -> str:
    """清除 HTML 标签、反转义实体并规范空白字符。"""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    truncated = text[:max_len].rsplit(" ", 1)[0].strip()
    if len(truncated) < max_len * 0.6:
        truncated = text[:max_len].strip()
    return f"{truncated}..."


def canonicalize_url(url: str) -> str:
    """移除常见追踪参数以做规范化 URL 去重，保留原始链接用于最终展示。"""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except ValueError:
        return raw
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    cleaned_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            cleaned_path,
            "",
            urlencode(filtered_query),
            "",
        )
    )


def normalize_title(title: str) -> str:
    """标准化标题，降低标点与大小写对相似度对比的干扰。"""
    lowered = html.unescape(title or "").lower()
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def is_blocked(title: str, summary: str, blocked_keywords: list[str]) -> bool:
    """按配置屏蔽词清单过滤八卦、营销软文与标题党。"""
    if not blocked_keywords:
        return False
    haystack = f"{title} {summary}".lower()
    return any(kw.lower() in haystack for kw in blocked_keywords if kw.strip())


def deduplicate_articles(
    articles: list[RawArticle], similarity_threshold: float = 0.78
) -> list[RawArticle]:
    """按规范化 URL 精确去重 + 标题相似度模糊去重，保留摘要更丰富的一条。"""
    by_url: dict[str, RawArticle] = {}
    for article in articles:
        canon = canonicalize_url(article.url) or article.url
        existing = by_url.get(canon)
        if existing is None or len(article.summary) > len(existing.summary):
            by_url[canon] = article

    kept: list[RawArticle] = []
    kept_norm_titles: list[str] = []

    for candidate in by_url.values():
        norm_title = normalize_title(candidate.title)
        if not norm_title:
            continue

        matched_idx: int | None = None
        for idx, existing_norm in enumerate(kept_norm_titles):
            ratio = difflib.SequenceMatcher(None, norm_title, existing_norm).ratio()
            if ratio >= similarity_threshold:
                matched_idx = idx
                break

        if matched_idx is None:
            kept.append(candidate)
            kept_norm_titles.append(norm_title)
        else:
            if len(candidate.summary) > len(kept[matched_idx].summary):
                kept[matched_idx] = candidate
                kept_norm_titles[matched_idx] = norm_title

    return kept


def _extract_entry_datetime(entry: dict) -> datetime | None:
    for field in ("published_parsed", "updated_parsed", "created_parsed"):
        ts = entry.get(field)
        if ts is not None:
            try:
                epoch = calendar.timegm(ts)
                return datetime.fromtimestamp(epoch, tz=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                continue
    return None


def _extract_entry_summary(entry: dict) -> str:
    raw = entry.get("summary") or entry.get("description") or ""
    if not raw and entry.get("content"):
        contents = entry.get("content") or []
        if isinstance(contents, list) and contents:
            raw = contents[0].get("value", "")
    return clean_html(raw)


def parse_feed_bytes(
    content: bytes,
    feed: FeedConfig,
    cutoff_utc: datetime,
) -> tuple[list[RawArticle], int]:
    """解析单个 RSS/Atom 字节流并应用时间窗过滤。"""
    parsed = feedparser.parse(content)
    if getattr(parsed, "bozo", False) and not getattr(parsed, "entries", None):
        exc = getattr(parsed, "bozo_exception", None)
        raise ValueError(f"RSS 解析失败: {exc}")

    entries = list(getattr(parsed, "entries", []) or [])
    raw_count = len(entries)
    recent_articles: list[RawArticle] = []
    undated_articles: list[RawArticle] = []

    for entry in entries:
        title = clean_html(entry.get("title", ""), max_len=240)
        link = (entry.get("link") or "").strip()
        if not title or not link:
            continue

        published_at = _extract_entry_datetime(entry)
        article = RawArticle(
            title=title,
            url=link,
            summary=_extract_entry_summary(entry),
            source_name=feed.name,
            category=feed.category,
            language=feed.language,
            published_at=published_at,
        )
        if published_at is None:
            undated_articles.append(article)
        elif published_at >= cutoff_utc:
            recent_articles.append(article)

    # 若整个源的所有条目均缺失发布时间，保留前 3 条作为兜底
    if not recent_articles and undated_articles and len(undated_articles) == raw_count:
        recent_articles = undated_articles[:3]

    return recent_articles, raw_count


async def fetch_single_feed(
    client: httpx.AsyncClient,
    feed: FeedConfig,
    cutoff_utc: datetime,
) -> tuple[list[RawArticle], FeedFetchResult]:
    """单源并发抓取，发生超时、HTTP 错误或解析异常时仅记录 warning 并跳过。"""
    try:
        response = await client.get(
            feed.url,
            timeout=feed.timeout_seconds,
            follow_redirects=True,
        )
        response.raise_for_status()
        articles, raw_count = parse_feed_bytes(response.content, feed, cutoff_utc)
        return articles, FeedFetchResult(
            name=feed.name,
            category=feed.category,
            url=feed.url,
            ok=True,
            raw_count=raw_count,
            recent_count=len(articles),
        )
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        logger.warning("信源 [%s] (%s) 抓取跳过: %s", feed.name, feed.url, err_msg)
        return [], FeedFetchResult(
            name=feed.name,
            category=feed.category,
            url=feed.url,
            ok=False,
            error=err_msg,
        )


async def fetch_all_feeds(
    feeds: list[FeedConfig],
    taxonomy: TaxonomyConfig,
    lookback_hours: int = 36,
    max_per_category: int = 25,
) -> FetchReport:
    """并发抓取所有启用 RSS 源，执行时间窗过滤、屏蔽词过滤、预去重并编号。"""
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=lookback_hours)

    async with httpx.AsyncClient(headers=_DEFAULT_HEADERS) as client:
        tasks = [fetch_single_feed(client, feed, cutoff_utc) for feed in feeds]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    feed_results: list[FeedFetchResult] = []
    collected: list[RawArticle] = []
    total_raw_items = 0

    for feed, res in zip(feeds, results):
        if isinstance(res, Exception):
            logger.warning("信源 [%s] 任务异常跳过: %s", feed.name, res)
            feed_results.append(
                FeedFetchResult(
                    name=feed.name,
                    category=feed.category,
                    url=feed.url,
                    ok=False,
                    error=str(res),
                )
            )
            continue
        articles, meta = res
        feed_results.append(meta)
        total_raw_items += meta.raw_count
        collected.extend(articles)

    unblocked: list[RawArticle] = []
    blocked_count = 0
    for art in collected:
        if is_blocked(art.title, art.summary, taxonomy.blocked_keywords):
            blocked_count += 1
            continue
        unblocked.append(art)

    # 按分类分组、排序、去重、限流，并分配稳定 ID
    category_order = [c.key for c in taxonomy.categories]
    grouped: dict[str, list[RawArticle]] = {k: [] for k in category_order}
    for art in unblocked:
        grouped.setdefault(art.category, []).append(art)

    final_articles: list[RawArticle] = []
    deduped_removed = 0
    seq = 1
    epoch_floor = datetime(1970, 1, 1, tzinfo=timezone.utc)

    for cat_key in category_order:
        items = grouped.get(cat_key, [])
        items.sort(key=lambda a: a.published_at or epoch_floor, reverse=True)
        deduped = deduplicate_articles(items)
        deduped_removed += len(items) - len(deduped)
        for art in deduped[:max_per_category]:
            final_articles.append(
                art.model_copy(update={"article_id": f"N{seq:03d}"})
            )
            seq += 1

    succeeded = sum(1 for r in feed_results if r.ok)
    failed = len(feed_results) - succeeded

    return FetchReport(
        fetched_at=now_utc,
        lookback_hours=lookback_hours,
        total_feeds=len(feeds),
        succeeded_feeds=succeeded,
        failed_feeds=failed,
        total_raw_items=total_raw_items,
        filtered_blocked_count=blocked_count,
        deduped_count=deduped_removed,
        feed_results=feed_results,
        articles=final_articles,
    )
