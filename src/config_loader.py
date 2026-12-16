from __future__ import annotations

from pathlib import Path

import yaml

from src.models import FeedConfig, FeedsFile, TaxonomyConfig

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_feeds(path: Path | str | None = None) -> list[FeedConfig]:
    """读取并校验 RSS 源配置。"""
    target = Path(path) if path else PROJECT_ROOT / "config" / "feeds.yaml"
    with target.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    parsed = FeedsFile.model_validate(raw)
    return [feed for feed in parsed.feeds if feed.enabled]


def load_taxonomy(path: Path | str | None = None) -> TaxonomyConfig:
    """读取并校验分类与屏蔽词配置。"""
    target = Path(path) if path else PROJECT_ROOT / "config" / "taxonomy.yaml"
    with target.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return TaxonomyConfig.model_validate(raw)
