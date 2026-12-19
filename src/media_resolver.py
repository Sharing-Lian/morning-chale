"""板块动态配图解析器：真实新闻原图优先（RSS + og:image）+ 精选纪实图池每日轮换兜底。"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from src.fetcher import is_candidate_image_url
from src.models import FinalDigest, SectionMedia

logger = logging.getLogger(__name__)

_MIN_IMAGE_BYTES = 8_000
_MAX_IMAGE_BYTES = 8_000_000
_MAX_PROBE_READ_BYTES = 65_536
_SECTION_ORDER = ("world", "china", "tech", "agritech")
_SECTION_OFFSETS = {"world": 0, "china": 1, "tech": 2, "agritech": 3}
_SECTION_ACCENTS = {
    "world": "#8C2318",
    "china": "#8C2318",
    "tech": "#8C2318",
    "agritech": "#2D5A3D",
}
_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; MorningChaleBot/1.0; +https://github.com/Sharing-Lian/morning-chale)"
    ),
    "Accept": "image/jpeg,image/png,image/webp,text/html;q=0.9,*/*;q=0.5",
}
_ALLOWED_MIME_PREFIXES = ("image/jpeg", "image/jpg", "image/png", "image/webp")
_CONTENT_RANGE_TOTAL_RE = re.compile(r"/(\d+)\s*$")

# 24 张均已实测返回 HTTP 200 image/jpeg 的精选纪实资料图（每板块 6 张，按日轮换兜底）
CURATED_PHOTO_POOLS: dict[str, list[dict[str, str]]] = {
    "world": [
        {
            "url": "https://images.unsplash.com/photo-1514214246283-d427a95c5d2f?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "迈阿密海滨与国际城市天际线 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1513635269975-59663e0ac1ad?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "伦敦泰晤士河与议会大厦晨景 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1496442226666-8d4d0e62e6e9?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "纽约曼哈顿都会街区与国际金融轴线 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1526778548025-fa2f459cd5c1?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "全球经纬航线与国际地缘坐标 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1502602898657-3e91760cbb34?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "巴黎塞纳河畔与欧洲城市风貌 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1477959858617-67f85cf4f1df?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "国际大都市晨曦建筑群 · 纪实资料图 / Unsplash",
        },
    ],
    "china": [
        {
            "url": "https://images.unsplash.com/photo-1583417319070-4a69db38a482?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "广州珠江新城与城市天际线 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1536599018102-9f803c140fc1?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "粤港澳大湾区海港与都会夜色 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1508804185872-d7badad00f7d?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "中国北方山脉与历史长卷 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1547981609-4b6bfe67ca0b?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "中国现代都市金融与产业天际线 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1518684079-3c830dcef090?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "华南都市交通与现代基建走廊 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1474181487882-5abf3f0ba6c2?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "东方现代港口与城市滨水景观 · 纪实资料图 / Unsplash",
        },
    ],
    "tech": [
        {
            "url": "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "精密算力芯片与现代数据基础设施 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1558494949-ef010cbdcc31?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "超大规模数据中心与算力机柜阵列 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1531297484001-80022131f5a1?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "现代计算终端与工程研发桌面 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1581091226825-a6a2a5aee158?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "先进制造实验室与自动化检测产线 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1485827404703-89b55fcc595e?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "智能机器人与具身工程前沿 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1526374965328-7f61d4dc18c5?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "信息安全与数字底层代码流 · 纪实资料图 / Unsplash",
        },
    ],
    "agritech": [
        {
            "url": "https://images.unsplash.com/photo-1500382017468-9049fed747ef?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "现代稻田生态与智慧农作景观 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1625246333195-78d9c38ad449?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "规模化现代农田与精准耕作条带 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1574943320219-553eb213f72d?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "现代农机田间作业与丰收季 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1530836369250-ef72a3f5cda8?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "设施农业温室与育苗水肥管理 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1464226184884-fa280b87c399?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "优质农作物采收与冷链初加工 · 纪实资料图 / Unsplash",
        },
        {
            "url": "https://images.unsplash.com/photo-1523348837708-15d4a09cfac2?auto=format&fit=crop&w=1080&h=540&q=80",
            "caption": "种质幼苗培育与植物生理研究 · 纪实资料图 / Unsplash",
        },
    ],
}


def build_fallback_section_media(issue_dt: date | datetime) -> dict[str, SectionMedia]:
    """按日期确定性轮换 4 板块精选纪实图池，确保每天换图且零破图。"""
    target_date = issue_dt.date() if isinstance(issue_dt, datetime) else issue_dt
    ordinal = target_date.toordinal()
    result: dict[str, SectionMedia] = {}
    for sec_key in _SECTION_ORDER:
        pool = CURATED_PHOTO_POOLS[sec_key]
        offset = _SECTION_OFFSETS.get(sec_key, 0)
        picked = pool[(ordinal + offset) % len(pool)]
        result[sec_key] = SectionMedia(
            url=picked["url"],
            caption=picked["caption"],
            accent=_SECTION_ACCENTS[sec_key],
            is_live_photo=False,
            source_name="Unsplash",
        )
    return result


def format_live_caption(title: str, source_name: str) -> str:
    """生成克制的真实新闻现场图注。"""
    clean_title = re.sub(r"\s+", " ", (title or "").strip()).strip("《》")
    short_title = clean_title if len(clean_title) <= 28 else clean_title[:27].rstrip() + "…"
    clean_source = (source_name or "").strip()
    if clean_source:
        return f"新闻现场 · 《{short_title}》 / {clean_source}"
    return f"新闻现场 · 《{short_title}》"


def extract_og_image_from_html(html_text: str, base_url: str = "") -> str:
    """从文章 HTML 头部提取合规的 og:image / twitter:image 绝对 HTTPS 地址。"""
    if not html_text:
        return ""
    soup = BeautifulSoup(html_text, "html.parser")
    selectors = (
        ("property", "og:image"),
        ("name", "og:image"),
        ("name", "twitter:image"),
        ("property", "twitter:image"),
    )
    for attr_name, attr_val in selectors:
        meta = soup.find("meta", attrs={attr_name: re.compile(f"^{re.escape(attr_val)}$", re.I)})
        if meta is None:
            continue
        raw_content = str(meta.get("content") or "").strip()
        if not raw_content:
            continue
        resolved = urljoin(base_url, raw_content) if base_url else raw_content
        if is_candidate_image_url(resolved):
            return resolved
    return ""


def is_supported_image_magic(head: bytes, content_type: str = "") -> bool:
    """校验文件头魔数，仅放行 JPEG / PNG / WebP 位图。"""
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if mime and mime not in _ALLOWED_MIME_PREFIXES:
        return False
    if len(head) < 12:
        return False
    if head.startswith(b"\xff\xd8\xff"):
        return True
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True
    return False


async def validate_image_url(client: httpx.AsyncClient, url: str) -> bool:
    """无 Referer 探测图片 URL 可用性、MIME、字节大小范围与文件头魔数。"""
    if not is_candidate_image_url(url):
        return False
    try:
        async with client.stream(
            "GET",
            url,
            headers={
                "Range": f"bytes=0-{_MAX_PROBE_READ_BYTES - 1}",
                "Referer": "",
                "Accept": "image/jpeg,image/png,image/webp,*/*;q=0.5",
            },
            timeout=6.0,
            follow_redirects=True,
        ) as resp:
            if resp.status_code not in (200, 206):
                return False
            content_type = resp.headers.get("content-type", "")
            mime = content_type.split(";", 1)[0].strip().lower()
            if mime not in _ALLOWED_MIME_PREFIXES:
                return False

            # 读取最多 64KB 进行魔数与体积下限校验
            chunks = bytearray()
            async for chunk in resp.aiter_bytes(chunk_size=8192):
                chunks.extend(chunk)
                if len(chunks) >= _MAX_PROBE_READ_BYTES:
                    break
            head = bytes(chunks[:_MAX_PROBE_READ_BYTES])
            if not is_supported_image_magic(head, mime):
                return False

            total_size: int | None = None
            content_range = resp.headers.get("content-range", "")
            if resp.status_code == 206 and content_range:
                m = _CONTENT_RANGE_TOTAL_RE.search(content_range)
                if m:
                    total_size = int(m.group(1))
            if total_size is None:
                cl = resp.headers.get("content-length")
                if cl and cl.isdigit():
                    total_size = int(cl)

            if total_size is not None:
                if total_size < _MIN_IMAGE_BYTES or total_size > _MAX_IMAGE_BYTES:
                    return False
            elif len(head) < _MIN_IMAGE_BYTES:
                return False

            return True
    except Exception as exc:
        logger.debug("候选新闻配图校验失败 [%s]: %s", url, exc)
        return False


async def fetch_og_image(client: httpx.AsyncClient, page_url: str) -> str:
    """轻量级读取文章页面前 64KB HTML 并提取 og:image / twitter:image。"""
    if not page_url or not page_url.lower().startswith("https://"):
        return ""
    try:
        async with client.stream(
            "GET",
            page_url,
            headers={"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"},
            timeout=5.0,
            follow_redirects=True,
        ) as resp:
            if resp.status_code != 200:
                return ""
            content_type = resp.headers.get("content-type", "").lower()
            if "html" not in content_type:
                return ""
            chunks = bytearray()
            async for chunk in resp.aiter_bytes(chunk_size=8192):
                chunks.extend(chunk)
                if len(chunks) >= _MAX_PROBE_READ_BYTES:
                    break
            encoding = resp.encoding or "utf-8"
            html_text = bytes(chunks[:_MAX_PROBE_READ_BYTES]).decode(encoding, errors="ignore")
            return extract_og_image_from_html(html_text, base_url=str(resp.url))
    except Exception as exc:
        logger.debug("文章页 og:image 抓取跳过 [%s]: %s", page_url, exc)
        return ""


async def resolve_section_media(
    digest: FinalDigest,
    issue_dt: datetime,
    *,
    enable_og_fallback: bool = True,
    client: httpx.AsyncClient | None = None,
) -> dict[str, SectionMedia]:
    """为 4 个新闻板块解析每日动态配图：真实新闻原图优先，精选图池按日轮换兜底。"""
    fallback = build_fallback_section_media(issue_dt)
    resolved: dict[str, SectionMedia] = {}
    used_urls: set[str] = set()
    sections_by_key = {sec.key: sec for sec in digest.sections}

    async def _run(http_client: httpx.AsyncClient) -> None:
        for sec_key in _SECTION_ORDER:
            accent = _SECTION_ACCENTS[sec_key]
            sec = sections_by_key.get(sec_key)
            chosen: SectionMedia | None = None

            if sec and sec.items:
                # 1. 优先尝试 RSS 自带的候选原图
                for item in sec.items:
                    for src in item.sources:
                        cand_url = (src.image_url or "").strip()
                        if not cand_url or cand_url in used_urls:
                            continue
                        if await validate_image_url(http_client, cand_url):
                            chosen = SectionMedia(
                                url=cand_url,
                                caption=format_live_caption(item.title, src.source_name),
                                accent=accent,
                                is_live_photo=True,
                                source_name=src.source_name,
                            )
                            break
                    if chosen is not None:
                        break

                # 2. RSS 无可用图时，对前 2 条头条文章页做轻量级 og:image 兜底
                if chosen is None and enable_og_fallback:
                    for item in sec.items[:2]:
                        if not item.sources:
                            continue
                        lead_src = item.sources[0]
                        og_url = await fetch_og_image(http_client, lead_src.url)
                        if not og_url or og_url in used_urls:
                            continue
                        if await validate_image_url(http_client, og_url):
                            chosen = SectionMedia(
                                url=og_url,
                                caption=format_live_caption(item.title, lead_src.source_name),
                                accent=accent,
                                is_live_photo=True,
                                source_name=lead_src.source_name,
                            )
                            break

            if chosen is not None:
                used_urls.add(chosen.url)
                resolved[sec_key] = chosen
                logger.info("板块 [%s] 选用真实新闻原图：%s (%s)", sec_key, chosen.source_name, chosen.url)
            else:
                fb = fallback[sec_key]
                used_urls.add(fb.url)
                resolved[sec_key] = fb
                logger.info("板块 [%s] 使用精选轮换图池：%s", sec_key, fb.url)

    if client is not None:
        await _run(client)
    else:
        async with httpx.AsyncClient(headers=_DEFAULT_HEADERS) as own_client:
            await _run(own_client)

    return resolved
