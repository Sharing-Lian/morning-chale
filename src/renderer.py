from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from src.media_resolver import build_fallback_section_media
from src.models import FinalDigest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_BOLD_PATTERN = re.compile(r"\*\*(.+?)\*\*")

_WORLD_MEDIA = {
    "url": "https://images.unsplash.com/photo-1514214246283-d427a95c5d2f?auto=format&fit=crop&w=1080&h=540&q=80",
    "caption": "全球城市与国际会议天际线 · 纪实资料图 / Unsplash",
    "accent": "#8C2318",
}
_CHINA_MEDIA = {
    "url": "https://images.unsplash.com/photo-1583417319070-4a69db38a482?auto=format&fit=crop&w=1080&h=540&q=80",
    "caption": "广州珠江新城与城市天际线 · 纪实资料图 / Unsplash",
    "accent": "#8C2318",
}
_TECH_MEDIA = {
    "url": "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=1080&h=540&q=80",
    "caption": "精密算力芯片与现代数据基础设施 · 纪实资料图 / Unsplash",
    "accent": "#8C2318",
}
_AGRI_MEDIA = {
    "url": "https://images.unsplash.com/photo-1500382017468-9049fed747ef?auto=format&fit=crop&w=1080&h=540&q=80",
    "caption": "现代稻田生态与智慧农作景观 · 纪实资料图 / Unsplash",
    "accent": "#2D5A3D",
}

EMAIL_SECTION_MEDIA: dict[str, dict[str, str]] = {
    "world": _WORLD_MEDIA,
    "china": _CHINA_MEDIA,
    "tech": _TECH_MEDIA,
    "agritech": _AGRI_MEDIA,
    # 兼容旧分类 key
    "global": _WORLD_MEDIA,
    "ai_tech": {**_TECH_MEDIA, "accent": "#2B5947"},
    "business": _CHINA_MEDIA,
    "horizon": _AGRI_MEDIA,
}


def format_inline_emphasis(text: str) -> Markup:
    """先做 HTML 转义防止注入，再仅将 **...** 转为克制的纸媒加粗排版。"""
    escaped = html.escape(text or "", quote=True)
    rendered = _BOLD_PATTERN.sub(
        r'<strong style="color:#1C1B19;font-weight:700;">\1</strong>',
        escaped,
    )
    return Markup(rendered)


def build_email_subject(digest: FinalDigest) -> str:
    """生成精炼的邮件主题。"""
    prefix = "[预览] " if digest.is_mock else ""
    return f"{prefix}{digest.brand_display}｜{digest.issue_date_zh} · {digest.daily_pulse[:28]}"


def _build_template_section_media(digest: FinalDigest) -> dict[str, dict[str, str]]:
    """优先使用当期已解析的动态配图（新闻原图优先），缺失时按生成日期轮换精选图池。"""
    source_map = digest.section_media
    if not source_map:
        try:
            ref_dt = datetime.fromisoformat(digest.generated_at_iso)
        except Exception:
            ref_dt = datetime.now(timezone.utc)
        source_map = build_fallback_section_media(ref_dt)

    rendered: dict[str, dict[str, str]] = {}
    for key, media in source_map.items():
        rendered[key] = {
            "url": media.url,
            "caption": media.caption,
            "accent": media.accent,
        }

    # 兼容旧分类 key
    if "world" in rendered and "global" not in rendered:
        rendered["global"] = rendered["world"]
    if "tech" in rendered and "ai_tech" not in rendered:
        rendered["ai_tech"] = {**rendered["tech"], "accent": "#2B5947"}
    if "china" in rendered and "business" not in rendered:
        rendered["business"] = rendered["china"]
    if "agritech" in rendered and "horizon" not in rendered:
        rendered["horizon"] = rendered["agritech"]
    return rendered


def render_html(
    digest: FinalDigest,
    template_dir: Path | str | None = None,
) -> str:
    """使用 Jinja2 渲染全内联样式的移动端优先 HTML 邮件。"""
    tpl_root = Path(template_dir) if template_dir else PROJECT_ROOT / "templates"
    env = Environment(
        loader=FileSystemLoader(str(tpl_root)),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["emphasis"] = format_inline_emphasis
    template = env.get_template("email_digest.html")
    return template.render(
        digest=digest,
        section_media=_build_template_section_media(digest),
    )


def render_plain_text(digest: FinalDigest) -> str:
    """生成纯文本回退版本，提升邮件送达率与无障碍兼容性。"""
    date_line = f"{digest.issue_date_zh} {digest.weekday_zh}"
    if digest.lunar_date_zh:
        date_line += f" · {digest.lunar_date_zh}"

    lines: list[str] = [
        f"{digest.brand_en} · {digest.brand_display}（广州天河版）",
        f"中国 · 广州天河 · {digest.weather_text}",
        f"06:00 CST · {date_line} | 约 {digest.estimated_read_minutes} 分钟阅读",
        *(
            [f"浏览器交互版：{digest.web_url}"]
            if digest.web_url
            else []
        ),
        "",
        f"今日脉搏：{digest.daily_pulse}",
    ]

    if digest.briefing_points:
        lines.extend(["", "【01 · 今日导读】"])
        for idx, bp in enumerate(digest.briefing_points, 1):
            lines.append(f"0{idx}. {bp.text}")

    lines.append("=" * 40)

    for section in digest.sections:
        if not section.items:
            continue
        lines.extend(["", f"【{section.name}】"])
        for idx, item in enumerate(section.items, start=1):
            clean_summary = item.summary.replace("**", "")
            sources = " · ".join(f"{s.source_name} ({s.url})" for s in item.sources)
            meta_parts = [p for p in (item.tag, item.metric) if p]
            meta_suffix = f" [{' | '.join(meta_parts)}]" if meta_parts else ""
            lines.append(f"{idx}. {item.title}{meta_suffix}")
            lines.append(f"   {clean_summary}")
            lines.append(f"   来源：{sources}")
            lines.append("")

    if digest.day_ahead:
        lines.extend(["【05 · 今日前瞻】"])
        for ahead in digest.day_ahead:
            lines.append(f"- {ahead.time} | {ahead.title}：{ahead.desc}")
        lines.append("")

    lines.extend(
        [
            "-" * 40,
            f"{digest.closing_slice.label}：{digest.closing_slice.text}",
            *(
                [f"—— {digest.closing_slice.attribution}"]
                if digest.closing_slice.attribution
                else []
            ),
            "",
            f"本次成功抓取 {digest.succeeded_feeds} / {digest.total_feeds} 个原生信源",
            digest.tagline,
        ]
    )
    return "\n".join(lines)
