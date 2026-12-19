"""将 Morning Chale 每日简报数据无损注入广州天河版 Web 交互页面模板。"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from src.models import DigestItem, FinalDigest

DEFAULT_WEB_TEMPLATE_PATH = (
    Path(__file__).resolve().parent.parent / "templates" / "web_editorial.html"
)

_DEFAULT_ISSUE_PATTERN = re.compile(r"const\s+DEFAULT_ISSUE\s*=\s*\{")
_ROMAN_NUMERALS = ("I.", "II.", "III.", "IV.", "V.")


def _find_default_issue_span(template_html: str) -> tuple[int, int]:
    """定位模板中 `const DEFAULT_ISSUE = { ... }` 的对象字面量起止偏移。"""
    match = _DEFAULT_ISSUE_PATTERN.search(template_html)
    if not match:
        raise ValueError("模板中未找到 `const DEFAULT_ISSUE = {` 定义。")

    start = match.end() - 1
    n = len(template_html)
    depth = 0
    in_string: str | None = None
    in_line_comment = False
    in_block_comment = False
    escaped = False

    for i in range(start, n):
        ch = template_html[i]
        nxt = template_html[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
            continue
        if in_string is not None:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            continue
        if ch in ("'", '"', "`"):
            in_string = ch
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return start, i + 1

    raise ValueError("模板中的 `DEFAULT_ISSUE` 对象花括号未正确闭合。")


def _js_object_to_json(js_obj: str) -> str:
    """将模板中的标准 JS 对象字面量（含单引号、未加引号键、行注释）转换为严格 JSON。"""
    out: list[str] = []
    n = len(js_obj)
    i = 0

    def _skip_ws_and_comments(pos: int) -> int:
        while pos < n:
            if js_obj[pos].isspace():
                pos += 1
            elif js_obj[pos : pos + 2] == "//":
                nl = js_obj.find("\n", pos)
                pos = n if nl == -1 else nl + 1
            elif js_obj[pos : pos + 2] == "/*":
                end = js_obj.find("*/", pos + 2)
                pos = n if end == -1 else end + 2
            else:
                break
        return pos

    while i < n:
        ch = js_obj[i]
        nxt = js_obj[i + 1] if i + 1 < n else ""

        if ch == "/" and nxt == "/":
            nl = js_obj.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and nxt == "*":
            end = js_obj.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue

        if ch in ("'", '"'):
            quote = ch
            i += 1
            chars: list[str] = ['"']
            while i < n:
                c = js_obj[i]
                if c == "\\":
                    if i + 1 < n:
                        esc = js_obj[i + 1]
                        if esc == "'" and quote == "'":
                            chars.append("'")
                        elif esc == '"':
                            chars.append('\\"')
                        else:
                            chars.append("\\" + esc)
                        i += 2
                        continue
                if c == quote:
                    i += 1
                    break
                if c == '"' and quote == "'":
                    chars.append('\\"')
                elif c == "\n":
                    chars.append("\\n")
                elif c == "\r":
                    chars.append("\\r")
                elif c == "\t":
                    chars.append("\\t")
                else:
                    chars.append(c)
                i += 1
            chars.append('"')
            out.append("".join(chars))
            continue

        if ch == ",":
            look = _skip_ws_and_comments(i + 1)
            if look < n and js_obj[look] in ("}", "]"):
                i += 1
                continue
            out.append(ch)
            i += 1
            continue

        if ch.isalpha() or ch in ("_", "$"):
            start_ident = i
            while i < n and (js_obj[i].isalnum() or js_obj[i] in ("_", "$")):
                i += 1
            ident = js_obj[start_ident:i]
            look = _skip_ws_and_comments(i)
            if look < n and js_obj[look] == ":":
                out.append(json.dumps(ident))
            else:
                out.append(ident)
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def extract_default_issue(template_html: str) -> dict[str, Any]:
    """从 Web 模板中解析并返回 `DEFAULT_ISSUE` 字典。"""
    start, end = _find_default_issue_span(template_html)
    raw_obj = template_html[start:end]
    json_str = _js_object_to_json(raw_obj)
    data = json.loads(json_str)
    if not isinstance(data, dict):
        raise ValueError("解析得到的 `DEFAULT_ISSUE` 不是合法字典结构。")
    for key in ("id", "dateLabel", "briefing", "articles", "ahead"):
        if key not in data:
            raise ValueError(f"`DEFAULT_ISSUE` 缺少必需字段：{key}")
    return data


def _strip_markdown_emphasis(text: str) -> str:
    """移除正文中的 Markdown 粗体标记以适配纸媒纯文本段落渲染。"""
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def _to_web_article(
    item: DigestItem,
    section: str,
    default_tag: str,
    *,
    is_lead: bool = False,
    roman: str | None = None,
) -> dict[str, Any]:
    """将单条 `DigestItem` 转换为 Web 页面条目格式，保留真实信源链接与标签。"""
    source_names = " · ".join(s.source_name for s in item.sources if s.source_name)
    primary_url = next((s.url for s in item.sources if s.url), "")
    article: dict[str, Any] = {
        "id": "",
        "section": section,
        "tag": item.tag.strip() or default_tag,
        "title": item.title.strip(),
        "summary": _strip_markdown_emphasis(item.summary),
        "source": source_names or "综合信源",
        "url": primary_url,
    }
    if section == "world":
        article["isLead"] = is_lead
    if roman:
        article["roman"] = roman
    if item.metric.strip():
        article["metric"] = item.metric.strip()
    return article


def build_web_issue_from_digest(
    digest: FinalDigest,
    base_issue: dict[str, Any],
) -> dict[str, Any]:
    """将天河版 `FinalDigest` 与 4 板块 1:1 映射为页面 `DEFAULT_ISSUE` 结构。"""
    issue_id = (
        digest.generated_at_iso[:10]
        if len(digest.generated_at_iso) >= 10
        and re.match(r"^\d{4}-\d{2}-\d{2}$", digest.generated_at_iso[:10])
        else str(base_issue["id"])
    )

    date_parts = [f"06:00 CST · 公历 {digest.issue_date_zh} {digest.weekday_zh}"] if digest.issue_date_zh else []
    if digest.lunar_date_zh:
        date_parts.append(digest.lunar_date_zh)
    date_label = " · ".join(date_parts) if date_parts else str(base_issue["dateLabel"])

    sections_by_key = {sec.key: sec for sec in digest.sections}
    base_articles: list[dict[str, Any]] = copy.deepcopy(base_issue.get("articles", []))

    def _collect_section(
        primary_key: str,
        legacy_key: str | None,
        web_section: str,
        default_tag: str,
    ) -> list[dict[str, Any]]:
        sec = sections_by_key.get(primary_key) or (
            sections_by_key.get(legacy_key) if legacy_key else None
        )
        if not sec or not sec.items:
            return [a for a in base_articles if a.get("section") == web_section]

        items_out: list[dict[str, Any]] = []
        for idx, item in enumerate(sec.items):
            roman = _ROMAN_NUMERALS[idx] if web_section == "china" and idx < len(_ROMAN_NUMERALS) else None
            tag = ("HEADLINE · " + (item.tag or "全球与宏观")) if (web_section == "world" and idx == 0) else default_tag
            items_out.append(
                _to_web_article(
                    item,
                    web_section,
                    tag,
                    is_lead=(web_section == "world" and idx == 0),
                    roman=roman,
                )
            )
        return items_out

    world_articles = _collect_section("world", "global", "world", "国际动态")
    china_articles = _collect_section("china", None, "china", "中国与本地")
    tech_articles = _collect_section("tech", "ai_tech", "tech", "科技商业")
    agri_articles = _collect_section("agritech", "horizon", "agritech", "农业技术")

    # 兼容旧版 4 分类（含 business）传入
    biz_sec = sections_by_key.get("business")
    if biz_sec and biz_sec.items and "tech" not in sections_by_key:
        for item in biz_sec.items:
            tech_articles.append(_to_web_article(item, "tech", "商业与产业"))

    combined_articles = world_articles + china_articles + tech_articles + agri_articles
    for idx, art in enumerate(combined_articles, 1):
        art["id"] = f"news-{idx}"

    first_by_section: dict[str, str] = {}
    for art in combined_articles:
        first_by_section.setdefault(art["section"], art["id"])

    briefing: list[dict[str, Any]] = []
    if digest.briefing_points:
        for idx, bp in enumerate(digest.briefing_points[:3], 1):
            sec_key = bp.section_key
            target_id = first_by_section.get(sec_key) or combined_articles[0]["id"]
            briefing.append(
                {
                    "index": f"0{idx}",
                    "text": bp.text.strip(),
                    "targetId": target_id,
                    "isAgri": sec_key == "agritech",
                }
            )
    else:
        for idx, sec_key in enumerate(("world", "tech", "agritech"), 1):
            arts = [a for a in combined_articles if a["section"] == sec_key]
            if arts:
                text = (
                    _strip_markdown_emphasis(digest.daily_pulse)
                    if idx == 1 and digest.daily_pulse
                    else arts[0]["title"]
                )
                briefing.append(
                    {
                        "index": f"0{idx}",
                        "text": text,
                        "targetId": arts[0]["id"],
                        "isAgri": sec_key == "agritech",
                    }
                )

    if digest.day_ahead:
        ahead = [
            {
                "time": item.time.strip(),
                "title": item.title.strip(),
                "desc": item.desc.strip(),
                "isAgri": bool(item.is_agri),
            }
            for item in digest.day_ahead[:3]
        ]
    else:
        ahead = copy.deepcopy(base_issue.get("ahead", []))[:3]

    web_issue: dict[str, Any] = {
        "id": issue_id,
        "dateLabel": date_label,
        "briefing": briefing,
        "articles": combined_articles,
        "ahead": ahead,
    }

    if digest.section_media:
        web_key_map = {
            "world": "world",
            "china": "china",
            "tech": "tech",
            "agritech": "agri",
        }
        media_payload: dict[str, dict[str, str]] = {}
        for py_key, web_key in web_key_map.items():
            sec_media = digest.section_media.get(py_key)
            if sec_media is not None and sec_media.url:
                media_payload[web_key] = {
                    "photoUrl": sec_media.url,
                    "caption": sec_media.caption,
                    "badge": "NEWS PHOTO" if sec_media.is_live_photo else "PRESS PHOTO",
                }
        if media_payload:
            web_issue["media"] = media_payload

    return web_issue


def render_web_editorial(
    template_path: Path,
    output_path: Path,
    digest: FinalDigest | None = None,
) -> Path:
    """渲染天河版 Web 交互页面；若传入 `digest`，将替换页面内置 `DEFAULT_ISSUE`。"""
    html = template_path.read_text(encoding="utf-8")
    if digest is not None:
        base_issue = extract_default_issue(html)
        web_issue = build_web_issue_from_digest(digest, base_issue)
        payload = json.dumps(web_issue, ensure_ascii=False, indent=6).replace("</", "<\\/")
        start, end = _find_default_issue_span(html)
        html = html[:start] + payload + html[end:]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path
