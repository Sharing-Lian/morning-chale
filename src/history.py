from __future__ import annotations

import difflib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.models import FinalDigest, RawArticle
from src.text_utils import canonicalize_url, normalize_title

logger = logging.getLogger(__name__)


def _parse_iso_utc(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _prune_entries(
    entries: list[dict[str, str]],
    cutoff_utc: datetime,
) -> list[dict[str, str]]:
    kept: list[dict[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        sent_dt = _parse_iso_utc(str(entry.get("sent_at", "")))
        if sent_dt is None or sent_dt < cutoff_utc:
            continue
        kept.append(
            {
                "url": str(entry.get("url", "")),
                "title": str(entry.get("title", "")),
                "sent_at": sent_dt.isoformat(),
            }
        )
    return kept


def load_history(
    path: Path,
    retention_days: int = 3,
    now_utc: datetime | None = None,
) -> list[dict[str, str]]:
    """读取最近 N 天已推送的历史记录，缺失或损坏时安全回退为空列表。"""
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("读取历史去重文件失败 (%s)，已忽略: %s", path, exc)
        return []

    if not isinstance(raw, list):
        return []

    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = ref_now - timedelta(days=retention_days)
    return _prune_entries(raw, cutoff)


def filter_previously_sent(
    articles: list[RawArticle],
    history_entries: list[dict[str, str]],
    similarity_threshold: float = 0.78,
) -> tuple[list[RawArticle], int]:
    """过滤掉最近几天已发送过的相同链接或高相似标题新闻。"""
    if not history_entries:
        return list(articles), 0

    sent_urls: set[str] = set()
    sent_norm_titles: list[str] = []
    for entry in history_entries:
        canon = canonicalize_url(entry.get("url", ""))
        if canon:
            sent_urls.add(canon)
        norm = normalize_title(entry.get("title", ""))
        if norm:
            sent_norm_titles.append(norm)

    kept: list[RawArticle] = []
    removed = 0
    for art in articles:
        canon_url = canonicalize_url(art.url) or art.url
        if canon_url in sent_urls:
            removed += 1
            continue

        norm_title = normalize_title(art.title)
        if norm_title and any(
            difflib.SequenceMatcher(None, norm_title, old_title).ratio()
            >= similarity_threshold
            for old_title in sent_norm_titles
        ):
            removed += 1
            continue

        kept.append(art)

    return kept, removed


def record_sent_digest(
    path: Path,
    digest: FinalDigest,
    retention_days: int = 3,
    now_utc: datetime | None = None,
) -> None:
    """仅在真实发信成功后追加当日推送条目，并裁剪超出保留期的旧记录。"""
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    existing = load_history(path, retention_days=retention_days, now_utc=ref_now)
    sent_iso = ref_now.isoformat()

    existing_urls = {canonicalize_url(e.get("url", "")) for e in existing}
    for section in digest.sections:
        for item in section.items:
            for src in item.sources:
                canon = canonicalize_url(src.url) or src.url
                if canon in existing_urls:
                    continue
                existing_urls.add(canon)
                existing.append(
                    {
                        "url": canon,
                        "title": item.title,
                        "sent_at": sent_iso,
                    }
                )

    cutoff = ref_now - timedelta(days=retention_days)
    pruned = _prune_entries(existing, cutoff)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pruned, ensure_ascii=False, indent=2), encoding="utf-8")
