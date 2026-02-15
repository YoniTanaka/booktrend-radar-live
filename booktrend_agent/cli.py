from __future__ import annotations

import argparse
import os
from datetime import date
from pathlib import Path

from .config import load_settings
from .db import latest_run_at
from .notifications import dispatch_alerts_for_run
from .pipeline import TrendPipeline
from .reporting import build_markdown_report


def _cmd_serve(args: argparse.Namespace) -> int:
    from .webapp import run_server

    run_server(host=args.host, port=args.port)
    return 0


def _cmd_run_once(args: argparse.Namespace) -> int:
    settings = load_settings()
    pipeline = TrendPipeline(settings)
    result = pipeline.run_once(lookback_hours=args.lookback_hours, limit_per_source=args.limit_per_source)

    print(f"Run complete at {result['run_at']}")
    print(f"Mentions collected: {result['mentions']}")
    print(f"Book candidates extracted: {result['candidates']}")
    print(f"Books scored: {result['trends']}")
    if args.notify:
        notification_result = dispatch_alerts_for_run(settings, run_at=str(result["run_at"]))
        print(
            "Alerts:",
            f"sent={notification_result['sent']}",
            f"failed={notification_result['failed']}",
            f"skipped={notification_result['skipped']}",
            f"watchlists_hit={notification_result['watchlists_hit']}",
        )
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    settings = load_settings()
    report = build_markdown_report(settings.db_path, run_at=args.run_at, top_n=args.top)

    if args.out:
        out_path = Path(args.out)
    else:
        out_path = Path("reports") / f"booktrend-report-{date.today().isoformat()}.md"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(f"Report written: {out_path}")
    return 0


def _cmd_notify(args: argparse.Namespace) -> int:
    settings = load_settings()
    run_at = args.run_at or latest_run_at(settings.db_path)
    if not run_at:
        print("No trend run found. Run `run-once` first.")
        return 1

    result = dispatch_alerts_for_run(settings, run_at=run_at)
    print(
        f"Notifications processed for {run_at}:",
        f"sent={result['sent']}",
        f"failed={result['failed']}",
        f"skipped={result['skipped']}",
        f"watchlists_hit={result['watchlists_hit']}",
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="BookTok YA/New Adult trend radar")
    sub = parser.add_subparsers(dest="command", required=True)

    run_once = sub.add_parser("run-once", help="Collect mentions and score trending books")
    run_once.add_argument("--lookback-hours", type=int, default=24)
    run_once.add_argument("--limit-per-source", type=int, default=80)
    run_once.add_argument("--notify", action="store_true", help="Dispatch watchlist alerts after scan")
    run_once.set_defaults(func=_cmd_run_once)

    report = sub.add_parser("report", help="Generate a markdown trend report from latest snapshot")
    report.add_argument("--run-at", default=None, help="Optional run timestamp to report on")
    report.add_argument("--top", type=int, default=20)
    report.add_argument("--out", default=None)
    report.set_defaults(func=_cmd_report)

    notify = sub.add_parser("notify", help="Dispatch alerts for the latest (or provided) run")
    notify.add_argument("--run-at", default=None, help="Optional run timestamp to notify on")
    notify.set_defaults(func=_cmd_notify)

    serve = sub.add_parser("serve", help="Start the local BookTrend dashboard")
    serve.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    serve.set_defaults(func=_cmd_serve)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
