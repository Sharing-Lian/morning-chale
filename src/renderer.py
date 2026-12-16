from __future__ import annotations

import html
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from src.models import FinalDigest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_BOLD_PATTERN = re.compile(r"\*\*(.+?)\*\*")

EMAIL_SECTION_MEDIA: dict[str, dict[str, str]] = {
    "global": {
        "url": "https://images.unsplash.com/photo-1514214246283-d427a95c5d2f?auto=format&fit=crop&w=1080&h=540&q=80",
        "caption": "全球城市与国际会议天际线 · 纪实资料图",
        "accent": "#8C2318",
    },
    "ai_tech": {
        "url": "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=1080&h=540&q=80",
        "caption": "精密算力芯片与现代数据基础设施 · 纪实资料图",
        "accent": "#2D5A3D",
    },
    "business": {
        "url": "https://images.unsplash.com/photo-1583417319070-4a69db38a482?auto=format&fit=crop&w=1080&h=540&q=80",
        "caption": "广州珠江新城与现代商业天际线 · 纪实资料图",
        "accent": "#8C2318",
    },
    "horizon": {
        "url": "https://images.unsplash.com/photo-1500382017468-9049fed747ef?auto=format&fit=crop&w=1080&h=540&q=80",
        "caption": "生态田野与自然前沿景观 · 纪实资料图",
        "accent": "#2D5A3D",
    },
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
    return template.render(digest=digest, section_media=EMAIL_SECTION_MEDIA)


def render_plain_text(digest: FinalDigest) -> str:
    """生成纯文本回退版本，提升邮件送达率与无障碍兼容性。"""
    lines: list[str] = [
        f"{digest.brand_en} · {digest.brand_display}",
        f"{digest.issue_date_zh} {digest.weekday_zh} | 约 {digest.estimated_read_minutes} 分钟阅读",
        "",
        f"今日脉搏：{digest.daily_pulse}",
        "=" * 40,
    ]
    for section in digest.sections:
        if not section.items:
            continue
        lines.extend(["", f"【{section.name}】"])
        for idx, item in enumerate(section.items, start=1):
            clean_summary = item.summary.replace("**", "")
            sources = " · ".join(f"{s.source_name} ({s.url})" for s in item.sources)
            lines.append(f"{idx}. {item.title}")
            lines.append(f"   {clean_summary}")
            lines.append(f"   来源：{sources}")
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
