from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .autoscan import AutoScanWorker
from .config import load_settings
from .db import (
    create_alert_channel,
    create_session,
    create_user,
    create_watchlist,
    delete_alert_channel,
    delete_session,
    delete_watchlist,
    ensure_system_user,
    get_session_user,
    get_user_by_email,
    init_db,
    latest_run_at,
    list_alert_channels,
    list_alert_events,
    list_watchlists,
    load_run,
)
from .notifications import dispatch_alerts_for_run, send_channel_alert
from .pipeline import TrendPipeline
from .reporting import build_markdown_report
from .security import create_session_token, hash_password, hash_session_token, verify_password


SESSION_COOKIE = "booktrend_session"


def _query_distinct_runs(db_path: Path, limit: int = 30) -> list[str]:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT run_at
            FROM trend_snapshots
            GROUP BY run_at
            ORDER BY run_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    return [str(row[0]) for row in rows]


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

    return str(row[0]) if row else None


def _row_to_dict(row) -> dict[str, object]:
    return {
        "run_at": row["run_at"],
        "book_key": row["book_key"],
        "title": row["title"],
        "author": row["author"] or "Unknown",
        "genre": row["genre"] or "Unknown",
        "score": float(row["score"]),
        "mention_count": int(row["mention_count"]),
        "engagement_total": float(row["engagement_total"]),
        "platform_count": int(row["platform_count"]),
        "velocity": float(row["velocity"]),
    }


def _matches_segment(row: dict[str, object], segment: str) -> bool:
    if segment == "all":
        return True

    text = f"{row.get('genre', '')} {row.get('title', '')}".lower()
    if segment == "ya":
        return ("ya" in text) or ("young adult" in text)
    if segment == "new-adult":
        return "new adult" in text
    if segment == "romantasy":
        return "romantasy" in text
    return True


def _load_trends(db_path: Path, run_at: str | None, limit: int, segment: str) -> dict[str, object]:
    rows = load_run(db_path, run_at)
    if not rows:
        return {
            "run_at": None,
            "previous_run_at": None,
            "trends": [],
            "summary": {"total_books": 0, "total_mentions": 0, "avg_score": 0.0},
        }

    resolved_run = str(rows[0]["run_at"])
    previous_run_at = _find_previous_run(db_path, resolved_run)
    previous_rows = load_run(db_path, previous_run_at) if previous_run_at else []
    previous_by_key = {str(row["book_key"]): int(row["mention_count"]) for row in previous_rows}

    trends: list[dict[str, object]] = []
    for row in rows:
        item = _row_to_dict(row)
        if not _matches_segment(item, segment):
            continue
        previous_mentions = previous_by_key.get(str(row["book_key"]), 0)
        item["delta_mentions"] = int(item["mention_count"] - previous_mentions)
        trends.append(item)

    trends = trends[:limit]
    total_mentions = sum(int(item["mention_count"]) for item in trends)
    avg_score = (sum(float(item["score"]) for item in trends) / len(trends)) if trends else 0.0

    return {
        "run_at": resolved_run,
        "previous_run_at": previous_run_at,
        "trends": trends,
        "summary": {
            "total_books": len(trends),
            "total_mentions": total_mentions,
            "avg_score": round(avg_score, 2),
        },
    }


def _query_available_months(db_path: Path, limit: int = 24) -> list[str]:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT substr(run_at, 1, 7) AS month
            FROM trend_snapshots
            GROUP BY month
            ORDER BY month DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    return [str(row[0]) for row in rows]


def _load_monthly_history(db_path: Path, month: str | None, limit: int, segment: str) -> dict[str, object]:
    months = _query_available_months(db_path, limit=60)
    if not months:
        return {
            "month": None,
            "months": [],
            "trends": [],
            "summary": {"total_books": 0},
        }

    target_month = month if (month and month in months) else months[0]
    query_limit = max(limit * 8, 80)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT
                book_key,
                title,
                author,
                genre,
                MAX(score) AS peak_score,
                AVG(score) AS avg_score,
                MAX(mention_count) AS peak_mentions,
                COUNT(*) AS appearances,
                MIN(run_at) AS first_seen,
                MAX(run_at) AS last_seen
            FROM trend_snapshots
            WHERE substr(run_at, 1, 7) = ?
            GROUP BY book_key, title, author, genre
            ORDER BY peak_score DESC, peak_mentions DESC, appearances DESC
            LIMIT ?
            """,
            (target_month, query_limit),
        ).fetchall()
    finally:
        conn.close()

    trends: list[dict[str, object]] = []
    for row in rows:
        item = {
            "book_key": str(row["book_key"]),
            "title": str(row["title"]),
            "author": str(row["author"] or "Unknown"),
            "genre": str(row["genre"] or "Unknown"),
            "peak_score": round(float(row["peak_score"]), 3),
            "avg_score": round(float(row["avg_score"]), 3),
            "peak_mentions": int(row["peak_mentions"]),
            "appearances": int(row["appearances"]),
            "first_seen": str(row["first_seen"]),
            "last_seen": str(row["last_seen"]),
        }
        if not _matches_segment(item, segment):
            continue
        trends.append(item)

    trends = trends[:limit]

    return {
        "month": target_month,
        "months": months,
        "trends": trends,
        "summary": {"total_books": len(trends)},
    }


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, object]:
    content_length = int(handler.headers.get("Content-Length", "0") or 0)
    if content_length <= 0:
        return {}
    body = handler.rfile.read(content_length)
    if not body:
        return {}
    try:
        parsed = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _safe_int(value: object, default: int, min_value: int, max_value: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(min_value, min(max_value, parsed))


def _safe_float(value: object, default: float, min_value: float, max_value: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(min_value, min(max_value, parsed))


def _cookie_session_token(handler: BaseHTTPRequestHandler) -> str | None:
    raw_cookie = handler.headers.get("Cookie", "")
    if not raw_cookie:
        return None

    cookie = SimpleCookie()
    cookie.load(raw_cookie)
    morsel = cookie.get(SESSION_COOKIE)
    if not morsel:
        return None

    token = morsel.value.strip()
    return token or None


def create_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    settings = load_settings()
    init_db(settings.db_path)
    shared_user = ensure_system_user(settings.db_path) if not settings.auth_enabled else None
    pipeline = TrendPipeline(settings)
    run_lock = threading.Lock()
    web_dir = Path(__file__).resolve().parent / "web"
    auto_scan_worker: AutoScanWorker | None = None

    def execute_scan(lookback_hours: int, limit_per_source: int, allow_skip_if_busy: bool) -> dict[str, object]:
        if not run_lock.acquire(blocking=False):
            if allow_skip_if_busy:
                return {
                    "ok": False,
                    "skipped": True,
                    "reason": "scan_in_progress",
                    "at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                }
            raise RuntimeError("A scan is already running.")

        try:
            result = pipeline.run_once(lookback_hours=lookback_hours, limit_per_source=limit_per_source)
            notifications = dispatch_alerts_for_run(settings, run_at=str(result["run_at"]))
            return {
                "ok": True,
                "skipped": False,
                "result": result,
                "notifications": notifications,
            }
        finally:
            run_lock.release()

    if settings.auto_scan_enabled:
        auto_scan_worker = AutoScanWorker(
            task=lambda: execute_scan(
                lookback_hours=settings.auto_scan_lookback_hours,
                limit_per_source=settings.auto_scan_limit_per_source,
                allow_skip_if_busy=True,
            ),
            interval_seconds=max(60, settings.auto_scan_interval_minutes * 60),
            run_on_start=settings.auto_scan_run_on_start,
        )
        auto_scan_worker.start()

    class Handler(BaseHTTPRequestHandler):
        server_version = "BookTrendAgent/0.2"

        def _send_json(self, status: int, payload: dict[str, object], headers: list[tuple[str, str]] | None = None) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if headers:
                for key, value in headers:
                    self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _send_text(
            self,
            status: int,
            text: str,
            content_type: str = "text/plain; charset=utf-8",
            headers: list[tuple[str, str]] | None = None,
        ) -> None:
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if headers:
                for key, value in headers:
                    self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _serve_web_file(self, filename: str, content_type: str) -> None:
            path = web_dir / filename
            if not path.exists():
                self._send_text(HTTPStatus.NOT_FOUND, "Not found")
                return
            self._send_text(HTTPStatus.OK, path.read_text(encoding="utf-8"), content_type=content_type)

        def _session_cookie_header(self, token: str) -> str:
            max_age = max(86400, settings.session_days * 86400)
            return f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}"

        def _clear_cookie_header(self) -> str:
            return f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"

        def _auth_user(self):
            if not settings.auth_enabled:
                return shared_user, None
            token = _cookie_session_token(self)
            if not token:
                return None, None
            token_hash = hash_session_token(token, settings.app_secret)
            user = get_session_user(settings.db_path, token_hash)
            return user, token_hash

        def _require_auth(self):
            user, token_hash = self._auth_user()
            if not user:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Authentication required"})
                return None, None
            return user, token_hash

        def _user_payload(self, user) -> dict[str, object]:
            return {
                "id": int(user["id"]),
                "email": str(user["email"]),
                "display_name": str(user["display_name"]),
                "created_at": str(user["created_at"]),
            }

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)

            if parsed.path in {"/", "/index.html"}:
                return self._serve_web_file("index.html", "text/html; charset=utf-8")
            if parsed.path == "/styles.css":
                return self._serve_web_file("styles.css", "text/css; charset=utf-8")
            if parsed.path == "/app.js":
                return self._serve_web_file("app.js", "application/javascript; charset=utf-8")

            if parsed.path == "/api/auth/me":
                user, _ = self._auth_user()
                if not user:
                    return self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Not signed in"})
                return self._send_json(HTTPStatus.OK, {"user": self._user_payload(user)})

            if parsed.path == "/api/runs":
                user, _ = self._require_auth()
                if not user:
                    return
                runs = _query_distinct_runs(settings.db_path)
                return self._send_json(HTTPStatus.OK, {"runs": runs, "latest": latest_run_at(settings.db_path)})

            if parsed.path == "/api/autoscan/status":
                user, _ = self._require_auth()
                if not user:
                    return
                if not auto_scan_worker:
                    return self._send_json(
                        HTTPStatus.OK,
                        {
                            "enabled": False,
                            "interval_seconds": 0,
                            "last_run_at": None,
                            "next_run_at": None,
                            "last_status": "disabled",
                            "last_error": None,
                            "last_result": None,
                        },
                    )
                return self._send_json(HTTPStatus.OK, auto_scan_worker.status())

            if parsed.path == "/api/history/monthly":
                user, _ = self._require_auth()
                if not user:
                    return
                month = query.get("month", [None])[0]
                segment = str(query.get("segment", ["all"])[0] or "all").strip().lower()
                limit = _safe_int(query.get("limit", [30])[0], default=30, min_value=1, max_value=200)
                payload = _load_monthly_history(
                    settings.db_path,
                    month=month,
                    limit=limit,
                    segment=segment,
                )
                return self._send_json(HTTPStatus.OK, payload)

            if parsed.path == "/api/trends":
                user, _ = self._require_auth()
                if not user:
                    return
                run_at = query.get("run_at", [None])[0]
                if run_at == "latest":
                    run_at = None
                limit = _safe_int(query.get("limit", [50])[0], default=50, min_value=1, max_value=200)
                segment = str(query.get("segment", ["all"])[0] or "all").strip().lower()
                payload = _load_trends(settings.db_path, run_at=run_at, limit=limit, segment=segment)
                return self._send_json(HTTPStatus.OK, payload)

            if parsed.path == "/api/report.md":
                user, _ = self._require_auth()
                if not user:
                    return
                run_at = query.get("run_at", [None])[0]
                if run_at == "latest":
                    run_at = None
                top_n = _safe_int(query.get("top", [20])[0], default=20, min_value=1, max_value=200)
                report = build_markdown_report(settings.db_path, run_at=run_at, top_n=top_n)
                return self._send_text(
                    HTTPStatus.OK,
                    report,
                    content_type="text/markdown; charset=utf-8",
                    headers=[("Content-Disposition", 'attachment; filename="booktrend-report.md"')],
                )

            if parsed.path == "/api/watchlists":
                user, _ = self._require_auth()
                if not user:
                    return
                rows = list_watchlists(settings.db_path, user_id=int(user["id"]))
                items = [
                    {
                        "id": int(row["id"]),
                        "name": str(row["name"]),
                        "segment": str(row["segment"]),
                        "keyword": str(row["keyword"]),
                        "min_score": float(row["min_score"]),
                        "is_active": bool(int(row["is_active"])),
                    }
                    for row in rows
                ]
                return self._send_json(HTTPStatus.OK, {"watchlists": items})

            if parsed.path == "/api/alerts/channels":
                user, _ = self._require_auth()
                if not user:
                    return
                rows = list_alert_channels(settings.db_path, user_id=int(user["id"]))
                items = [
                    {
                        "id": int(row["id"]),
                        "channel_type": str(row["channel_type"]),
                        "target": str(row["target"]),
                        "is_active": bool(int(row["is_active"])),
                    }
                    for row in rows
                ]
                return self._send_json(HTTPStatus.OK, {"channels": items})

            if parsed.path == "/api/alerts/events":
                user, _ = self._require_auth()
                if not user:
                    return
                limit = _safe_int(query.get("limit", [30])[0], default=30, min_value=1, max_value=200)
                rows = list_alert_events(settings.db_path, user_id=int(user["id"]), limit=limit)
                events = [
                    {
                        "id": int(row["id"]),
                        "run_at": str(row["run_at"]),
                        "status": str(row["status"]),
                        "message": str(row["message"]),
                        "created_at": str(row["created_at"]),
                        "watchlist_name": str(row["watchlist_name"] or "Unknown"),
                        "channel_type": str(row["channel_type"] or "unknown"),
                        "target": str(row["target"] or ""),
                    }
                    for row in rows
                ]
                return self._send_json(HTTPStatus.OK, {"events": events})

            self._send_text(HTTPStatus.NOT_FOUND, "Not found")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)

            if not settings.auth_enabled and parsed.path.startswith("/api/auth/"):
                if parsed.path == "/api/auth/logout":
                    return self._send_json(HTTPStatus.OK, {"ok": True})
                return self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "user": self._user_payload(shared_user)},
                )

            if settings.auth_enabled and parsed.path == "/api/auth/register":
                payload = _read_json_body(self)
                email = str(payload.get("email", "")).strip().lower()
                password = str(payload.get("password", ""))
                display_name = str(payload.get("display_name", "")).strip() or "Reader"

                if "@" not in email or len(password) < 8:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Use a valid email and 8+ character password."})

                user = create_user(settings.db_path, email=email, password_hash=hash_password(password), display_name=display_name)
                if not user:
                    return self._send_json(HTTPStatus.CONFLICT, {"error": "Email already exists."})

                token = create_session_token()
                token_hash = hash_session_token(token, settings.app_secret)
                expires_at = (datetime.now(timezone.utc) + timedelta(days=settings.session_days)).replace(microsecond=0).isoformat()
                create_session(settings.db_path, user_id=int(user["id"]), token_hash=token_hash, expires_at=expires_at)
                return self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "user": self._user_payload(user)},
                    headers=[("Set-Cookie", self._session_cookie_header(token))],
                )

            if settings.auth_enabled and parsed.path == "/api/auth/login":
                payload = _read_json_body(self)
                email = str(payload.get("email", "")).strip().lower()
                password = str(payload.get("password", ""))

                user = get_user_by_email(settings.db_path, email=email)
                if not user or not verify_password(password, str(user["password_hash"])):
                    return self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid credentials."})

                token = create_session_token()
                token_hash = hash_session_token(token, settings.app_secret)
                expires_at = (datetime.now(timezone.utc) + timedelta(days=settings.session_days)).replace(microsecond=0).isoformat()
                create_session(settings.db_path, user_id=int(user["id"]), token_hash=token_hash, expires_at=expires_at)
                return self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "user": self._user_payload(user)},
                    headers=[("Set-Cookie", self._session_cookie_header(token))],
                )

            if settings.auth_enabled and parsed.path == "/api/auth/logout":
                user, token_hash = self._require_auth()
                if not user:
                    return
                if token_hash:
                    delete_session(settings.db_path, token_hash)
                return self._send_json(
                    HTTPStatus.OK,
                    {"ok": True},
                    headers=[("Set-Cookie", self._clear_cookie_header())],
                )

            if parsed.path == "/api/run":
                user, _ = self._require_auth()
                if not user:
                    return

                try:
                    payload = _read_json_body(self)
                    lookback_hours = _safe_int(payload.get("lookback_hours"), default=24, min_value=1, max_value=720)
                    limit_per_source = _safe_int(payload.get("limit_per_source"), default=80, min_value=10, max_value=500)
                    scan_payload = execute_scan(
                        lookback_hours=lookback_hours,
                        limit_per_source=limit_per_source,
                        allow_skip_if_busy=False,
                    )
                except RuntimeError as exc:
                    return self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
                except Exception as exc:
                    return self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

                return self._send_json(HTTPStatus.OK, scan_payload)

            if parsed.path == "/api/autoscan/trigger":
                user, _ = self._require_auth()
                if not user:
                    return
                if not auto_scan_worker:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Auto-scan is disabled."})
                auto_scan_worker.trigger_now()
                return self._send_json(HTTPStatus.OK, {"ok": True, "status": auto_scan_worker.status()})

            if parsed.path == "/api/watchlists":
                user, _ = self._require_auth()
                if not user:
                    return
                payload = _read_json_body(self)
                name = str(payload.get("name", "")).strip()
                segment = str(payload.get("segment", "all")).strip().lower()
                keyword = str(payload.get("keyword", "")).strip()
                min_score = _safe_float(payload.get("min_score"), default=0.0, min_value=0.0, max_value=1000.0)

                if not name:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Watchlist name is required."})
                if segment not in {"all", "ya", "new-adult", "romantasy"}:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid segment."})

                row = create_watchlist(
                    settings.db_path,
                    user_id=int(user["id"]),
                    name=name,
                    segment=segment,
                    keyword=keyword,
                    min_score=min_score,
                )

                return self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "watchlist": {
                            "id": int(row["id"]),
                            "name": str(row["name"]),
                            "segment": str(row["segment"]),
                            "keyword": str(row["keyword"]),
                            "min_score": float(row["min_score"]),
                            "is_active": bool(int(row["is_active"])),
                        },
                    },
                )

            if parsed.path == "/api/alerts/channels":
                user, _ = self._require_auth()
                if not user:
                    return
                payload = _read_json_body(self)
                channel_type = str(payload.get("channel_type", "")).strip().lower()
                target = str(payload.get("target", "")).strip()

                if channel_type not in {"slack", "email"}:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Channel type must be slack or email."})
                if not target:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Channel target is required."})

                row = create_alert_channel(settings.db_path, user_id=int(user["id"]), channel_type=channel_type, target=target)
                return self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "channel": {
                            "id": int(row["id"]),
                            "channel_type": str(row["channel_type"]),
                            "target": str(row["target"]),
                            "is_active": bool(int(row["is_active"])),
                        },
                    },
                )

            if parsed.path == "/api/alerts/test":
                user, _ = self._require_auth()
                if not user:
                    return
                payload = _read_json_body(self)
                channel_id = _safe_int(payload.get("channel_id"), default=0, min_value=0, max_value=10**9)
                if channel_id <= 0:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "channel_id is required."})

                channels = list_alert_channels(settings.db_path, user_id=int(user["id"]))
                selected = None
                for channel in channels:
                    if int(channel["id"]) == channel_id:
                        selected = channel
                        break

                if not selected:
                    return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Channel not found."})

                msg = "BookTrend test alert: your channel is connected."
                ok, detail = send_channel_alert(settings, selected, msg)
                if not ok:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": detail})
                return self._send_json(HTTPStatus.OK, {"ok": True, "message": "Test alert sent."})

            self._send_text(HTTPStatus.NOT_FOUND, "Not found")

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)

            if parsed.path == "/api/watchlists":
                user, _ = self._require_auth()
                if not user:
                    return
                watchlist_id = _safe_int(query.get("id", [0])[0], default=0, min_value=0, max_value=10**9)
                if watchlist_id <= 0:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "watchlist id is required"})
                ok = delete_watchlist(settings.db_path, user_id=int(user["id"]), watchlist_id=watchlist_id)
                if not ok:
                    return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Watchlist not found"})
                return self._send_json(HTTPStatus.OK, {"ok": True})

            if parsed.path == "/api/alerts/channels":
                user, _ = self._require_auth()
                if not user:
                    return
                channel_id = _safe_int(query.get("id", [0])[0], default=0, min_value=0, max_value=10**9)
                if channel_id <= 0:
                    return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "channel id is required"})
                ok = delete_alert_channel(settings.db_path, user_id=int(user["id"]), channel_id=channel_id)
                if not ok:
                    return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Channel not found"})
                return self._send_json(HTTPStatus.OK, {"ok": True})

            self._send_text(HTTPStatus.NOT_FOUND, "Not found")

        def log_message(self, format: str, *args) -> None:
            return

    server = ThreadingHTTPServer((host, port), Handler)
    setattr(server, "_booktrend_autoscan_worker", auto_scan_worker)
    return server


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = create_server(host=host, port=port)
    print(f"BookTrend dashboard running on http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        worker = getattr(server, "_booktrend_autoscan_worker", None)
        if worker:
            worker.stop()
        server.server_close()
