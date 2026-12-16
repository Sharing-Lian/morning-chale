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
_AGRI_PATTERN = re.compile(r"农|稻|育种|种植|作物|耕|粮食|基因|农业|无人机|生态")
_CHINA_PATTERN = re.compile(r"中国|广州|天河|大湾区|粤港澳|华南")
_ROMAN_NUMERALS = ["I.", "II.", "III.", "IV.", "V."]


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
    tag: str,
    *,
    is_lead: bool = False,
    roman: str | None = None,
    metric: str | None = None,
) -> dict[str, Any]:
    """将单条 `DigestItem` 转换为 Web 页面条目格式，保留真实信源链接。"""
    source_names = " · ".join(s.source_name for s in item.sources if s.source_name)
    primary_url = next((s.url for s in item.sources if s.url), "")
    article: dict[str, Any] = {
        "id": "",
        "section": section,
        "tag": tag,
        "title": item.title.strip(),
        "summary": _strip_markdown_emphasis(item.summary),
        "source": source_names or "综合信源",
        "url": primary_url,
    }
    if section == "world":
        article["isLead"] = is_lead
    if roman:
        article["roman"] = roman
    if metric:
        article["metric"] = metric
    return article


def _is_agri_item(item: DigestItem) -> bool:
    return bool(_AGRI_PATTERN.search(f"{item.title} {item.summary}"))


def _is_china_item(item: DigestItem) -> bool:
    return bool(_CHINA_PATTERN.search(f"{item.title} {item.summary}"))


def build_web_issue_from_digest(
    digest: FinalDigest,
    base_issue: dict[str, Any],
) -> dict[str, Any]:
    """将 `FinalDigest` 无损映射为广州天河版 6 模块 `DEFAULT_ISSUE` 结构。"""
    issue_id = (
        digest.generated_at_iso[:10]
        if len(digest.generated_at_iso) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}$", digest.generated_at_iso[:10])
        else str(base_issue["id"])
    )
    date_label = (
        f"06:00 CST · 公历 {digest.issue_date_zh} {digest.weekday_zh} · 约 {digest.estimated_read_minutes} 分钟阅读"
        if digest.issue_date_zh
        else str(base_issue["dateLabel"])
    )

    sections_by_key = {sec.key: sec for sec in digest.sections}
    base_articles: list[dict[str, Any]] = copy.deepcopy(base_issue.get("articles", []))

    world_articles: list[dict[str, Any]] = []
    china_articles: list[dict[str, Any]] = []
    tech_articles: list[dict[str, Any]] = []
    agri_articles: list[dict[str, Any]] = []

    global_sec = sections_by_key.get("global")
    if global_sec and global_sec.items:
        for idx, item in enumerate(global_sec.items):
            tag = "HEADLINE · 全球与宏观" if idx == 0 else "国际与地缘"
            world_articles.append(
                _to_web_article(item, "world", tag, is_lead=(idx == 0))
            )

    ai_sec = sections_by_key.get("ai_tech")
    if ai_sec and ai_sec.items:
        for item in ai_sec.items:
            tech_articles.append(
                _to_web_article(item, "tech", "AI 与前沿科技", metric="前沿追踪")
            )

    biz_sec = sections_by_key.get("business")
    if biz_sec and biz_sec.items:
        for item in biz_sec.items:
            if _is_china_item(item) and len(china_articles) < 3:
                roman = _ROMAN_NUMERALS[len(china_articles)]
                china_articles.append(
                    _to_web_article(item, "china", "中国与产业观察", roman=roman)
                )
            else:
                tech_articles.append(
                    _to_web_article(item, "tech", "商业与产业", metric="产业动态")
                )

    horizon_sec = sections_by_key.get("horizon")
    if horizon_sec and horizon_sec.items:
        for item in horizon_sec.items:
            if _is_agri_item(item):
                agri_articles.append(
                    _to_web_article(item, "agritech", "农科与生态", metric="新视野")
                )
            elif _is_china_item(item) and len(china_articles) < 3:
                roman = _ROMAN_NUMERALS[len(china_articles)]
                china_articles.append(
                    _to_web_article(item, "china", "中国与本地视野", roman=roman)
                )
            else:
                tech_articles.append(
                    _to_web_article(item, "tech", "跨界与新视野", metric="科学前沿")
                )

    # 若 RSS 暂未覆盖特定本土/农科版块，使用基准示范条目补齐，确保 6 大模块与 4 张配图完整呈现
    if not world_articles:
        world_articles = [a for a in base_articles if a.get("section") == "world"]
    if not china_articles:
        china_articles = [a for a in base_articles if a.get("section") == "china"]
    if not tech_articles:
        tech_articles = [a for a in base_articles if a.get("section") == "tech"]
    if len(agri_articles) < 2:
        existing_titles = {a["title"] for a in agri_articles}
        for base_a in base_articles:
            if base_a.get("section") == "agritech" and base_a.get("title") not in existing_titles:
                agri_articles.append(base_a)
            if len(agri_articles) >= 3:
                break

    combined_articles = world_articles + china_articles + tech_articles + agri_articles
    for idx, art in enumerate(combined_articles, 1):
        art["id"] = f"news-{idx}"

    briefing: list[dict[str, Any]] = []
    if world_articles:
        pulse_text = _strip_markdown_emphasis(digest.daily_pulse) or world_articles[0]["title"]
        briefing.append(
            {
                "index": "01",
                "text": pulse_text,
                "targetId": world_articles[0]["id"],
                "isAgri": False,
            }
        )
    if tech_articles:
        briefing.append(
            {
                "index": "02",
                "text": tech_articles[0]["title"],
                "targetId": tech_articles[0]["id"],
                "isAgri": False,
            }
        )
    if agri_articles:
        briefing.append(
            {
                "index": "03",
                "text": agri_articles[0]["title"],
                "targetId": agri_articles[0]["id"],
                "isAgri": True,
            }
        )

    ahead = copy.deepcopy(base_issue.get("ahead", []))
    if digest.closing_slice and digest.closing_slice.text:
        slice_desc = digest.closing_slice.text.strip()
        if digest.closing_slice.attribution:
            slice_desc = f"{slice_desc} —— {digest.closing_slice.attribution.strip()}"
        slice_card = {
            "time": f"{issue_id} · {digest.closing_slice.label}",
            "title": digest.closing_slice.label,
            "desc": slice_desc,
            "isAgri": False,
        }
        if len(ahead) >= 3:
            ahead[2] = slice_card
        else:
            ahead.append(slice_card)

    return {
        "id": issue_id,
        "dateLabel": date_label,
        "briefing": briefing,
        "articles": combined_articles,
        "ahead": ahead[:3],
    }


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
