"""广州天河实时天气获取与公历转农历工具（零第三方依赖）。"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIANHE_WEATHER = "15°–22°C · 湿度 68% · 晴转多云"
OPEN_METEO_TIANHE_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=23.13&longitude=113.36"
    "&current=temperature_2m,relative_humidity_2m,weather_code"
    "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&timezone=Asia%2FShanghai&forecast_days=1"
)

# 1900–2100 年农历编年编码表（每项高 4 位闰月月份，中间 12 位大小月掩码，低 4 位闰月天数）
_LUNAR_INFO = [
    0x04BD8, 0x04AE0, 0x0A570, 0x054D5, 0x0D260, 0x0D950, 0x16554, 0x056A0, 0x09AD0, 0x055D2,
    0x04AE0, 0x0A5B6, 0x0A4D0, 0x0D250, 0x1D255, 0x0B540, 0x0D6A0, 0x0ADA2, 0x095B0, 0x14977,
    0x04970, 0x0A4B0, 0x0B4B5, 0x06A50, 0x06D40, 0x1AB54, 0x02B60, 0x09570, 0x052F2, 0x04970,
    0x06566, 0x0D4A0, 0x0EA50, 0x06E95, 0x05AD0, 0x02B60, 0x186E3, 0x092E0, 0x1C8D7, 0x0C950,
    0x0D4A0, 0x1D8A6, 0x0B550, 0x056A0, 0x1A5B4, 0x025D0, 0x092D0, 0x0D2B2, 0x0A950, 0x0B557,
    0x06CA0, 0x0B550, 0x15355, 0x04DA0, 0x0A5B0, 0x14573, 0x052B0, 0x0A9A8, 0x0E950, 0x06AA0,
    0x0AEA6, 0x0AB50, 0x04B60, 0x0AAE4, 0x0A570, 0x05260, 0x0F263, 0x0D950, 0x05B57, 0x056A0,
    0x096D0, 0x04DD5, 0x04AD0, 0x0A4D0, 0x0D4D4, 0x0D250, 0x0D558, 0x0B540, 0x0B6A0, 0x195A6,
    0x095B0, 0x049B0, 0x0A974, 0x0A4B0, 0x0B27A, 0x06A50, 0x06D40, 0x0AF46, 0x0AB60, 0x09570,
    0x04AF5, 0x04970, 0x064B0, 0x074A3, 0x0EA50, 0x06B58, 0x055C0, 0x0AB60, 0x096D5, 0x092E0,
    0x0C960, 0x0D954, 0x0D4A0, 0x0DA50, 0x07552, 0x056A0, 0x0ABB7, 0x025D0, 0x092D0, 0x0CAB5,
    0x0A950, 0x0B4A0, 0x0BAA4, 0x0AD50, 0x055D9, 0x04BA0, 0x0A5B0, 0x15176, 0x052B0, 0x0A930,
    0x07954, 0x06AA0, 0x0AD50, 0x05B52, 0x04B60, 0x0A6E6, 0x0A4E0, 0x0D260, 0x0EA65, 0x0D530,
    0x05AA0, 0x076A3, 0x096D0, 0x04AFB, 0x04AD0, 0x0A4D0, 0x1D0B6, 0x0D250, 0x0D520, 0x0DD45,
    0x0B5A0, 0x056D0, 0x055B2, 0x049B0, 0x0A577, 0x0A4B0, 0x0AA50, 0x1B255, 0x06D20, 0x0ADA0,
    0x14B63, 0x09370, 0x049F8, 0x04970, 0x064B0, 0x168A6, 0x0EA50, 0x06B20, 0x1A6C4, 0x0AAE0,
    0x0A2E0, 0x0D2E3, 0x0C960, 0x0D557, 0x0D4A0, 0x0DA50, 0x05D55, 0x056A0, 0x0A6D0, 0x055D4,
    0x052D0, 0x0A9B8, 0x0A950, 0x0B4A0, 0x0B6A6, 0x0AD50, 0x055A0, 0x0ABA4, 0x0A5B0, 0x052B0,
    0x0B273, 0x06930, 0x07337, 0x06AA0, 0x0AD50, 0x14B55, 0x04B60, 0x0A570, 0x054E4, 0x0D160,
    0x0E968, 0x0D520, 0x0DAA0, 0x16AA6, 0x056D0, 0x04AE0, 0x0A9D4, 0x0A2D0, 0x0D150, 0x0F252,
    0x0D520,
]

_LUNAR_BASE_DATE = date(1900, 1, 31)
_LUNAR_MONTH_NAMES = ("正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "冬", "腊")
_LUNAR_DAY_TENS = ("初", "十", "廿", "三")
_LUNAR_DAY_ONES = ("日", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十")


def _lunar_year_days(year_idx: int) -> int:
    info = _LUNAR_INFO[year_idx]
    total = 348
    mask = 0x8000
    while mask > 0x8:
        if info & mask:
            total += 1
        mask >>= 1
    leap_month = info & 0xF
    if leap_month:
        total += 30 if (info & 0x10000) else 29
    return total


def _lunar_month_days(year_idx: int, month: int) -> int:
    return 30 if (_LUNAR_INFO[year_idx] & (0x10000 >> month)) else 29


def _format_lunar_day(day: int) -> str:
    if day == 10:
        return "初十"
    if day == 20:
        return "二十"
    if day == 30:
        return "三十"
    return _LUNAR_DAY_TENS[day // 10] + _LUNAR_DAY_ONES[day % 10]


def format_lunar_date_zh(dt: datetime | date) -> str:
    """将公历日期换算为中文农历（如 `农历冬月初八`），超出编年范围安全返回空串。"""
    target = dt.date() if isinstance(dt, datetime) else dt
    offset = (target - _LUNAR_BASE_DATE).days
    if offset < 0:
        return ""

    year_idx = 0
    while year_idx < len(_LUNAR_INFO):
        days_in_year = _lunar_year_days(year_idx)
        if offset < days_in_year:
            break
        offset -= days_in_year
        year_idx += 1

    if year_idx >= len(_LUNAR_INFO):
        return ""

    info = _LUNAR_INFO[year_idx]
    leap_month = info & 0xF
    is_leap = False
    month = 1

    while month <= 12:
        if leap_month > 0 and month == leap_month + 1 and not is_leap:
            month -= 1
            is_leap = True
            days_in_month = 30 if (info & 0x10000) else 29
        else:
            days_in_month = _lunar_month_days(year_idx, month)

        if offset < days_in_month:
            break
        offset -= days_in_month
        if is_leap and month == leap_month:
            is_leap = False
        month += 1

    lunar_day = offset + 1
    prefix = "闰" if is_leap else ""
    return f"农历{prefix}{_LUNAR_MONTH_NAMES[month - 1]}月{_format_lunar_day(lunar_day)}"


def map_weather_code_zh(code: int | float | None) -> str:
    """将 Open-Meteo WMO 天气码映射为简洁中文天气文案。"""
    if code is None:
        return "多云"
    c = int(code)
    if c == 0:
        return "晴朗"
    if c in (1, 2):
        return "晴转多云"
    if c == 3:
        return "多云转阴"
    if c in (45, 48):
        return "轻雾"
    if 51 <= c <= 57 or 61 <= c <= 63:
        return "小雨"
    if 65 <= c <= 67:
        return "中到大雨"
    if 80 <= c <= 82:
        return "阵雨"
    if c >= 95:
        return "雷阵雨"
    return "多云"


def format_open_meteo_payload(data: dict) -> str:
    """从 Open-Meteo 响应 JSON 提取广州天河天气摘要。"""
    daily = data.get("daily") or {}
    current = data.get("current") or {}
    mins = daily.get("temperature_2m_min") or []
    maxs = daily.get("temperature_2m_max") or []
    if not mins or not maxs:
        return DEFAULT_TIANHE_WEATHER

    t_min = round(float(mins[0]))
    t_max = round(float(maxs[0]))
    humidity_raw = current.get("relative_humidity_2m")
    humidity_str = str(round(float(humidity_raw))) if humidity_raw is not None else "--"
    desc = map_weather_code_zh(current.get("weather_code"))
    rain_probs = daily.get("precipitation_probability_max") or []
    rain_prob = round(float(rain_probs[0])) if rain_probs and rain_probs[0] is not None else 0
    rain_hint = f" · 降水 {rain_prob}% 建议带伞" if rain_prob >= 50 else ""
    return f"{t_min}°–{t_max}°C · 湿度 {humidity_str}% · {desc}{rain_hint}"


def fetch_tianhe_weather(timeout: float = 8.0) -> str:
    """请求 Open-Meteo 广州天河天气；网络异常时优雅回退默认气象文案。"""
    try:
        resp = httpx.get(OPEN_METEO_TIANHE_URL, timeout=timeout)
        resp.raise_for_status()
        return format_open_meteo_payload(resp.json())
    except Exception as exc:
        logger.warning("获取广州天河实时天气失败，已使用默认气象文案：%s", exc)
        return DEFAULT_TIANHE_WEATHER
