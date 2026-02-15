from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from ..db import load_run


def _find_previous_run(db_path: Path, current_run_at: str) -> str | None:
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT run_at
            FROM trend_snapshots
            WHERE run_at < ?
            GROUP BY run_at
            ORDER BY run_at DESC
            LIMIT 1
            """,
            (current_run_at,),
        ).fetchone()
    finally:
        conn.close()

    return row[0] if row else None


def build_markdown_report(db_path: Path, run_at: str | None = None, top_n: int = 20) -> str:
    current_rows = load_run(db_path, run_at)
    if not current_rows:
        return "# Book Trend Report\n\nNo data available yet. Run the pipeline first.\n"

    resolved_run = current_rows[0]["run_at"]
    prev_run = _find_previous_run(db_path, resolved_run)
    previous_rows = load_run(db_path, prev_run) if prev_run else []

    previous_by_key = {row["book_key"]: row for row in previous_rows}

    lines: list[str] = []
    lines.append(f"# YA / New Adult Trend Radar ({date.today().isoformat()})")
    lines.append("")
    lines.append(f"Run timestamp: `{resolved_run}`")
    if prev_run:
        lines.append(f"Compared to previous run: `{prev_run}`")
    lines.append("")
    lines.append("## Top Rising Books")
    lines.append("")

    for idx, row in enumerate(current_rows[:top_n], start=1):
        prev = previous_by_key.get(row["book_key"])
        prev_mentions = int(prev["mention_count"]) if prev else 0
        delta_mentions = int(row["mention_count"]) - prev_mentions
        delta_prefix = "+" if delta_mentions >= 0 else ""

        author = row["author"] or "Unknown"
        genre = row["genre"] or "Unknown"

        lines.append(
            (
                f"{idx}. **{row['title']}** by {author}  "
                f"(score: `{row['score']:.2f}`, mentions: `{row['mention_count']}` "
                f"{delta_prefix}{delta_mentions}, platforms: `{row['platform_count']}`, genre: `{genre}`)"
            )
        )

    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append("- This report is signal-based and should be reviewed before purchase or campaign decisions.")
    lines.append("- TikTok scraping must follow platform terms and approved data-access paths.")
    return "\n".join(lines) + "\n"
