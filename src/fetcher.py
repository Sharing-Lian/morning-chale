from __future__ import annotations

import asyncio
import calendar
import difflib
import html
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import feedparser
import httpx
from bs4 import BeautifulSoup

from src.history import filter_previously_sent
from src.models import FeedConfig, FeedFetchResult, FetchReport, RawArticle, TaxonomyConfig
from src.text_utils import canonicalize_url, normalize_title

logger = logging.getLogger(__name__)

_DEFAULT_HEADERS = {
    "User-Agent": (
        "MorningChaleBot/1.0 (+https://github.com/morning-chale; "
        "compatible; RSS Reader)"
    ),
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
}


_JUNK_IMAGE_KEYWORDS = (
    "pixel",
    "tracker",
    "beacon",
    "doubleclick",
    "gravatar",
    "avatar",
    "emoji",
    "smilies",
    "1x1",
    "spacer",
    "scorecardresearch",
    "feeds.feedburner.com",
    "/logo",
    "/icon",
    "favicon",
    "badge",
)
_BLOCKED_IMAGE_EXTS = (".svg", ".ico", ".gif")
_NON_IMAGE_EXTS = (".mp4", ".webm", ".mov", ".mp3", ".wav", ".m4a", ".ogg", ".pdf", ".xml", ".json", ".html")


def _parse_dim(val: object) -> int | None:
    if val is None:
        return None
    m = re.search(r"\d+", str(val))
    if not m:
        return None
    try:
        return int(m.group(0))
    except ValueError:
        return None


def is_candidate_image_url(url: str | None) -> bool:
    """过滤非 HTTPS、矢量/动图/图标及广告追踪像素等低质量图片 URL。"""
    if not url:
        return False
    cleaned = url.strip()
    if not cleaned:
        return False
    lower = cleaned.lower()
    if "data:" in lower or not lower.startswith("https://"):
        return False
    parsed = urlparse(cleaned)
    if not parsed.netloc:
        return False
    path_lower = (parsed.path or "").lower()
    if path_lower.endswith(_BLOCKED_IMAGE_EXTS) or path_lower.endswith(_NON_IMAGE_EXTS):
        return False
    haystack = f"{parsed.netloc.lower()}{path_lower}?{(parsed.query or '').lower()}"
    if any(kw in haystack for kw in _JUNK_IMAGE_KEYWORDS):
        return False
    return True


def _extract_entry_image(entry: dict) -> str:
    """按优先级提取单条 RSS/Atom 条目自带的高质量新闻配图 URL。"""
    # 1. media:content（优先显式 image 且尺寸最大）
    media_content = entry.get("media_content") or []
    mc_candidates: list[tuple[int, str]] = []
    if isinstance(media_content, list):
        for item in media_content:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not is_candidate_image_url(url):
                continue
            medium = str(item.get("medium") or "").lower()
            mime = str(item.get("type") or "").lower()
            if medium and medium != "image":
                continue
            if mime and not mime.startswith("image/"):
                continue
            width = _parse_dim(item.get("width"))
            height = _parse_dim(item.get("height"))
            if (width is not None and width < 280) or (height is not None and height < 160):
                continue
            mc_candidates.append((width or 0, url))
    if mc_candidates:
        mc_candidates.sort(key=lambda pair: pair[0], reverse=True)
        return mc_candidates[0][1]

    # 2. media:thumbnail（优先尺寸最大）
    media_thumbs = entry.get("media_thumbnail") or []
    mt_candidates: list[tuple[int, str]] = []
    if isinstance(media_thumbs, list):
        for item in media_thumbs:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not is_candidate_image_url(url):
                continue
            width = _parse_dim(item.get("width"))
            height = _parse_dim(item.get("height"))
            if (width is not None and width < 280) or (height is not None and height < 160):
                continue
            mt_candidates.append((width or 0, url))
    if mt_candidates:
        mt_candidates.sort(key=lambda pair: pair[0], reverse=True)
        return mt_candidates[0][1]

    # 3. enclosures 与 links(rel=enclosure) 图片
    for list_key in ("enclosures", "links"):
        items = entry.get(list_key) or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            if list_key == "links" and str(item.get("rel") or "").lower() != "enclosure":
                continue
            mime = str(item.get("type") or "").lower()
            if not mime.startswith("image/"):
                continue
            url = str(item.get("href") or item.get("url") or "").strip()
            if is_candidate_image_url(url):
                return url

    # 4. 正文 HTML 首张合规 <img>
    html_blobs: list[str] = []
    contents = entry.get("content") or []
    if isinstance(contents, list) and contents and isinstance(contents[0], dict):
        val = contents[0].get("value")
        if val:
            html_blobs.append(str(val))
    for field in ("summary", "description"):
        val = entry.get(field)
        if val:
            html_blobs.append(str(val))

    for blob in html_blobs:
        if "<img" not in blob.lower():
            continue
        soup = BeautifulSoup(blob, "html.parser")
        for img in soup.find_all("img"):
            width = _parse_dim(img.get("width"))
            height = _parse_dim(img.get("height"))
            if (width is not None and width < 280) or (height is not None and height < 160):
                continue
            for attr in ("src", "data-src"):
                raw_src = img.get(attr)
                if raw_src and is_candidate_image_url(str(raw_src)):
                    return str(raw_src).strip()

    return ""


def clean_html(raw_html: str | None, max_len: int = 650) -> str:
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


def is_blocked(title: str, summary: str, blocked_keywords: list[str]) -> bool:
    """按配置屏蔽词清单过滤八卦、营销软文与标题党。"""
    if not blocked_keywords:
        return False
    haystack = f"{title} {summary}".lower()
    return any(kw.lower() in haystack for kw in blocked_keywords if kw.strip())


def deduplicate_articles(
    articles: list[RawArticle], similarity_threshold: float = 0.78
) -> list[RawArticle]:
    """按规范化 URL 精确去重 + 标题相似度模糊去重，保留摘要更丰富的一条，并尽量保留可用配图。"""
    by_url: dict[str, RawArticle] = {}
    for article in articles:
        canon = canonicalize_url(article.url) or article.url
        existing = by_url.get(canon)
        if existing is None:
            by_url[canon] = article
        elif len(article.summary) > len(existing.summary):
            if not article.image_url and existing.image_url:
                article = article.model_copy(update={"image_url": existing.image_url})
            by_url[canon] = article
        elif not existing.image_url and article.image_url:
            by_url[canon] = existing.model_copy(update={"image_url": article.image_url})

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
            existing = kept[matched_idx]
            if len(candidate.summary) > len(existing.summary):
                if not candidate.image_url and existing.image_url:
                    candidate = candidate.model_copy(update={"image_url": existing.image_url})
                kept[matched_idx] = candidate
                kept_norm_titles[matched_idx] = norm_title
            elif not existing.image_url and candidate.image_url:
                kept[matched_idx] = existing.model_copy(update={"image_url": candidate.image_url})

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
            image_url=_extract_entry_image(entry),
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
    now_utc: datetime | None = None,
) -> tuple[list[RawArticle], FeedFetchResult]:
    """单源并发抓取，发生超时、HTTP 错误或解析异常时仅记录 warning 并跳过。"""
    effective_cutoff = cutoff_utc
    if feed.lookback_hours is not None:
        ref_now = now_utc or datetime.now(timezone.utc)
        effective_cutoff = ref_now - timedelta(hours=feed.lookback_hours)

    try:
        response = await client.get(
            feed.url,
            timeout=feed.timeout_seconds,
            follow_redirects=True,
        )
        response.raise_for_status()
        articles, raw_count = parse_feed_bytes(response.content, feed, effective_cutoff)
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
    history_entries: list[dict[str, str]] | None = None,
) -> FetchReport:
    """并发抓取所有启用 RSS 源，执行时间窗过滤、屏蔽词过滤、跨天历史去重、预去重并编号。"""
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=lookback_hours)

    async with httpx.AsyncClient(headers=_DEFAULT_HEADERS) as client:
        tasks = [
            fetch_single_feed(client, feed, cutoff_utc, now_utc=now_utc)
            for feed in feeds
        ]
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

    fresh_articles, history_removed = filter_previously_sent(
        unblocked, history_entries or []
    )

    # 按分类分组、排序、去重、限流，并分配稳定 ID
    category_order = [c.key for c in taxonomy.categories]
    grouped: dict[str, list[RawArticle]] = {k: [] for k in category_order}
    for art in fresh_articles:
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
        filtered_history_count=history_removed,
        deduped_count=deduped_removed,
        feed_results=feed_results,
        articles=final_articles,
    )
