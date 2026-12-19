from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# ============================================================
# 1. 配置模型 (feeds.yaml / taxonomy.yaml)
# ============================================================


class FeedConfig(BaseModel):
    name: str
    category: str
    url: str
    language: str = "en"
    enabled: bool = True
    timeout_seconds: int = Field(default=10, ge=1, le=60)
    lookback_hours: int | None = Field(default=None, ge=1, le=720)


class FeedsFile(BaseModel):
    feeds: list[FeedConfig]


class PublicationConfig(BaseModel):
    brand_en: str = "MORNING CHALE"
    brand_display: str = "Morning Chale"
    tagline: str = "每日五分钟 · 与世界校准坐标"


class CategoryConfig(BaseModel):
    key: str
    name: str
    subtitle_en: str = ""
    accent_color: str
    accent_bg: str = "#F3F4F6"
    quota: int = Field(ge=1, le=10)
    style: Literal["feature", "brief"] = "feature"
    description: str = ""


class TaxonomyConfig(BaseModel):
    publication: PublicationConfig = Field(default_factory=PublicationConfig)
    categories: list[CategoryConfig]
    blocked_keywords: list[str] = Field(default_factory=list)


# ============================================================
# 2. 抓取层模型
# ============================================================


class RawArticle(BaseModel):
    article_id: str = ""
    title: str
    url: str
    summary: str = ""
    source_name: str
    category: str
    language: str = "en"
    published_at: datetime | None = None
    image_url: str = ""


class FeedFetchResult(BaseModel):
    name: str
    category: str
    url: str
    ok: bool
    raw_count: int = 0
    recent_count: int = 0
    error: str | None = None


class FetchReport(BaseModel):
    fetched_at: datetime
    lookback_hours: int
    total_feeds: int
    succeeded_feeds: int
    failed_feeds: int
    total_raw_items: int
    filtered_blocked_count: int
    filtered_history_count: int = 0
    deduped_count: int
    feed_results: list[FeedFetchResult]
    articles: list[RawArticle]


# ============================================================
# 3. Gemini Structured Outputs 强约束模型
# ============================================================


class CuratedItemLLM(BaseModel):
    title: str = Field(
        description="精炼、有新闻张力的全中文标题，外文专有名词首次出现可括号附英文。"
    )
    tag: str = Field(
        default="",
        description="2~8 个汉字的报刊线框眉标，例如「AI 芯片」「分子育种」「地缘动态」「大湾区产业」。",
    )
    metric: str = Field(
        default="",
        description="可选的 2~8 字量化数据锚点（如「算力基建 +146%」「亩产 +12%」），严禁股票指数或股价涨跌幅。",
    )
    summary: str = Field(
        description=(
            "《经济学人》早报风格自然段。写 2~3 句流畅紧凑的话并仅用一次 **...** "
            "加粗最核心的一句判断（严格不超过 25 个汉字，禁止加粗整段）。严禁机械标签和空洞过渡词。"
        )
    )
    source_ids: list[str] = Field(
        min_length=1,
        description="严格从输入候选列表选取的 article_id（如 N001、N005），同事件多源合并填入多个 ID，严禁编造。",
    )


class CuratedSectionLLM(BaseModel):
    category_key: str = Field(
        description="必须与分类配置 key 严格一致：world / china / tech / agritech。"
    )
    items: list[CuratedItemLLM] = Field(
        description="该分类下严格按配额筛选与合并后的新闻条目。"
    )


class BriefingPointLLM(BaseModel):
    text: str = Field(
        description="1 句精炼导读摘要（20~45 个汉字），分别概括国际/中国、科技商业或农业技术关键主线。"
    )
    section_key: Literal["world", "china", "tech", "agritech"] = Field(
        description="该条导读对应跳转的正文板块 key：world / china / tech / agritech。"
    )


class DayAheadItemLLM(BaseModel):
    time: str = Field(
        description="CST 时间窗口与地点，例如「09:30 CST · 广州天河」「15:00 CST · 欧洲议会」「21:30 CST · 全球窗口」。"
    )
    title: str = Field(
        description="8~22 个汉字的前瞻议题或日程标题。"
    )
    desc: str = Field(
        description="1 句紧凑说明（18~45 个汉字），交代核心关注点。"
    )
    is_agri: bool = Field(
        default=False,
        description="是否属于农业技术/生态议题（True 时页面渲染为松柏绿点缀）。",
    )


class ClosingSliceLLM(BaseModel):
    label: str = Field(
        description="固定简短中文小标题，例如「今日数据切片」或「今日一句话」。"
    )
    text: str = Field(
        description="1~2 句轻量化、耐人寻味的反常识数据或金句，须与当日候选新闻或时代语境真实呼应。"
    )
    attribution: str = Field(
        default="",
        description="可选出处或来源注记，无明确出处可留空字符串。",
    )


class CuratedDigestLLM(BaseModel):
    daily_pulse: str = Field(
        description="一句话今日核心脉搏（25~55 个汉字），高屋建瓴概括今日世界最重要的一条主线。"
    )
    estimated_read_minutes: int = Field(
        ge=3,
        le=8,
        description="预计阅读时长（分钟），通常在 4 到 6 之间。",
    )
    briefing_points: list[BriefingPointLLM] = Field(
        default_factory=list,
        description="固定 3 条「01 今日导读」提炼：第 1 条对应国际/中国，第 2 条对应科技商业，第 3 条对应农业技术。",
    )
    sections: list[CuratedSectionLLM] = Field(
        description="按 world、china、tech、agritech 顺序输出的 4 个分类栏目。"
    )
    day_ahead: list[DayAheadItemLLM] = Field(
        default_factory=list,
        description="固定 3 条「05 今日前瞻」CST 时间窗关注日程，与当日世界、中国及农业议题真实呼应。",
    )
    closing_slice: ClosingSliceLLM = Field(
        description="邮件底部的轻量化今日切片。"
    )


# ============================================================
# 4. 最终渲染与归档模型（链接已查表回填验证）
# ============================================================


class SourceLink(BaseModel):
    source_name: str
    url: str
    image_url: str = ""


class SectionMedia(BaseModel):
    url: str
    caption: str
    accent: str = "#8C2318"
    is_live_photo: bool = False
    source_name: str = ""


class DigestItem(BaseModel):
    title: str
    tag: str = ""
    metric: str = ""
    summary: str
    sources: list[SourceLink]


class DigestSection(BaseModel):
    key: str
    name: str
    subtitle_en: str = ""
    accent_color: str
    accent_bg: str
    style: Literal["feature", "brief"]
    items: list[DigestItem]


class FinalDigest(BaseModel):
    brand_en: str
    brand_display: str
    tagline: str
    issue_date_zh: str
    weekday_zh: str
    lunar_date_zh: str = ""
    weather_text: str = "15°–22°C · 湿度 68% · 晴转多云"
    web_url: str = ""
    generated_at_iso: str
    estimated_read_minutes: int
    daily_pulse: str
    briefing_points: list[BriefingPointLLM] = Field(default_factory=list)
    sections: list[DigestSection]
    day_ahead: list[DayAheadItemLLM] = Field(default_factory=list)
    closing_slice: ClosingSliceLLM
    total_feeds: int
    succeeded_feeds: int
    failed_feed_names: list[str] = Field(default_factory=list)
    section_media: dict[str, SectionMedia] = Field(default_factory=dict)
    is_mock: bool = False
