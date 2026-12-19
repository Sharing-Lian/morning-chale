from __future__ import annotations

import argparse
import asyncio
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from src.config_loader import load_feeds, load_taxonomy
from src.curator import curate_mock, curate_with_gemini
from src.fetcher import fetch_all_feeds
from src.history import load_history, record_sent_digest
from src.mailer import send_email
from src.media_resolver import resolve_section_media
from src.renderer import build_email_subject, render_html, render_plain_text
from src.web_publisher import DEFAULT_WEB_TEMPLATE_PATH, render_web_editorial

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _setup_logging(log_file: Path | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def _resolve_issue_datetime(tz_name: str) -> datetime:
    try:
        return datetime.now(ZoneInfo(tz_name))
    except Exception:
        return datetime.now(timezone.utc)


def run_pipeline(
    dry_run: bool = False,
    use_mock: bool = False,
    lookback_hours: int | None = None,
    output_dir: Path | None = None,
    history_file: Path | None = None,
    use_history: bool = True,
    web_output: Path | None = None,
) -> tuple[Path, Path]:
    """执行完整简报流水线：配置加载 -> 抓取（或模拟） -> 策展 -> 渲染 -> 保存/发信。"""
    load_dotenv(PROJECT_ROOT / ".env")
    out_dir = output_dir or (PROJECT_ROOT / "output")
    out_dir.mkdir(parents=True, exist_ok=True)
    hist_path = history_file or (PROJECT_ROOT / "data" / "sent_history.json")

    tz_name = os.getenv("DIGEST_TIMEZONE", "Asia/Shanghai").strip() or "Asia/Shanghai"
    hours = lookback_hours or int(os.getenv("DIGEST_LOOKBACK_HOURS", "36") or "36")
    issue_dt = _resolve_issue_datetime(tz_name)

    feeds = load_feeds()
    taxonomy = load_taxonomy()

    if use_mock:
        logging.info("运行模式：--mock（使用内置模拟新闻数据，跳过外部网络与大模型调用）")
        digest = curate_mock(taxonomy=taxonomy, issue_dt=issue_dt)
    else:
        history_entries = load_history(hist_path) if use_history else []
        logging.info("开始并发抓取 %d 个原生 RSS 信源（默认时间窗 %d 小时）...", len(feeds), hours)
        fetch_report = asyncio.run(
            fetch_all_feeds(
                feeds=feeds,
                taxonomy=taxonomy,
                lookback_hours=hours,
                history_entries=history_entries,
            )
        )
        logging.info(
            "抓取完成：成功 %d / %d 个源，保留候选条目 %d 条（屏蔽 %d 条，跨天去重 %d 条，同天去重 %d 条）",
            fetch_report.succeeded_feeds,
            fetch_report.total_feeds,
            len(fetch_report.articles),
            fetch_report.filtered_blocked_count,
            fetch_report.filtered_history_count,
            fetch_report.deduped_count,
        )
        digest = curate_with_gemini(
            fetch_report=fetch_report,
            taxonomy=taxonomy,
            issue_dt=issue_dt,
        )
        resolved_media = asyncio.run(
            resolve_section_media(digest=digest, issue_dt=issue_dt)
        )
        digest = digest.model_copy(update={"section_media": resolved_media})

    html_content = render_html(digest)
    plain_content = render_plain_text(digest)

    preview_path = out_dir / "preview.html"
    json_path = out_dir / "today.json"
    preview_path.write_text(html_content, encoding="utf-8")
    json_path.write_text(digest.model_dump_json(indent=2), encoding="utf-8")
    logging.info("已生成预览产物：%s 与 %s", preview_path, json_path)

    target_web_path = web_output or (out_dir / "web_preview.html" if dry_run else None)
    if target_web_path is not None:
        if DEFAULT_WEB_TEMPLATE_PATH.exists():
            render_web_editorial(DEFAULT_WEB_TEMPLATE_PATH, target_web_path, digest=digest)
            logging.info("已生成交互版 Web 页面：%s", target_web_path)
        else:
            logging.warning("未找到 Web 模板 %s，跳过 Web 页面生成。", DEFAULT_WEB_TEMPLATE_PATH)

    if dry_run:
        logging.info("--dry-run 已启用，跳过真实邮件发送与历史记录写入。")
    else:
        subject = build_email_subject(digest)
        send_email(subject=subject, html_body=html_content, plain_body=plain_content)
        if not use_mock and use_history:
            record_sent_digest(hist_path, digest)
            logging.info("已更新 3 天跨天去重记录：%s", hist_path)

    return preview_path, json_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="morning-chale",
        description="Morning Chale 每日分类新闻简报生成与推送工具",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只生成 output/preview.html 和 output/today.json，不发送真实邮件",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="使用内置模拟数据生成预览，无需 GEMINI_API_KEY",
    )
    parser.add_argument(
        "--hours",
        type=int,
        default=None,
        help="覆盖 RSS 抓取回溯小时数（默认读取 DIGEST_LOOKBACK_HOURS 或 36）",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="自定义输出目录（默认 output/）",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=None,
        help="将运行日志同时写入指定文件",
    )
    parser.add_argument(
        "--history-file",
        type=Path,
        default=None,
        help="自定义跨天去重记录路径（默认 data/sent_history.json）",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="禁用跨天历史去重",
    )
    parser.add_argument(
        "--web-output",
        type=Path,
        default=None,
        help="输出广州天河版 Web 交互页面路径（例如 docs/index.html）",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    default_log = (args.output_dir or (PROJECT_ROOT / "output")) / "run.log"
    _setup_logging(args.log_file or default_log)
    run_pipeline(
        dry_run=args.dry_run,
        use_mock=args.mock,
        lookback_hours=args.hours,
        output_dir=args.output_dir,
        history_file=args.history_file,
        use_history=not args.no_history,
        web_output=args.web_output,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
