from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Callable


class AutoScanWorker:
    def __init__(
        self,
        task: Callable[[], dict[str, object]],
        interval_seconds: int,
        run_on_start: bool,
    ) -> None:
        self._task = task
        self._interval_seconds = max(60, interval_seconds)
        self._run_on_start = run_on_start

        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()

        now = datetime.now(timezone.utc)
        self._next_run_at = now if run_on_start else now + timedelta(seconds=self._interval_seconds)
        self._last_run_at: str | None = None
        self._last_status = "idle"
        self._last_error: str | None = None
        self._last_result: dict[str, object] | None = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                next_run = self._next_run_at

            wait_seconds = max(0.0, (next_run - datetime.now(timezone.utc)).total_seconds())
            woke = self._wake_event.wait(timeout=wait_seconds)
            self._wake_event.clear()

            if self._stop_event.is_set():
                break

            run_started = datetime.now(timezone.utc)
            with self._lock:
                self._last_status = "running"
                self._last_error = None

            try:
                result = self._task()
                with self._lock:
                    self._last_status = "ok"
                    self._last_result = result
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._last_status = "error"
                    self._last_error = str(exc)
                    self._last_result = None
            finally:
                with self._lock:
                    self._last_run_at = run_started.replace(microsecond=0).isoformat()
                    self._next_run_at = datetime.now(timezone.utc) + timedelta(seconds=self._interval_seconds)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="booktrend-autoscan", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def trigger_now(self) -> None:
        with self._lock:
            self._next_run_at = datetime.now(timezone.utc)
        self._wake_event.set()

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "enabled": True,
                "interval_seconds": self._interval_seconds,
                "run_on_start": self._run_on_start,
                "last_run_at": self._last_run_at,
                "next_run_at": self._next_run_at.replace(microsecond=0).isoformat(),
                "last_status": self._last_status,
                "last_error": self._last_error,
                "last_result": self._last_result,
            }
