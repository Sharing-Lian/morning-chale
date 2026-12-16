from __future__ import annotations

import html
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from src.models import FinalDigest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_BOLD_PATTERN = re.compile(r"\*\*(.+?)\*\*")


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
    return template.render(digest=digest)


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
