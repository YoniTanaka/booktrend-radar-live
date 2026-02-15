from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def http_get_text(url: str, params: dict[str, Any] | None = None, timeout: int = 15) -> str:
    query = f"?{urlencode(params)}" if params else ""
    req = Request(f"{url}{query}", headers={"User-Agent": "booktrend-agent/0.1"})
    with urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def http_get_json(url: str, params: dict[str, Any] | None = None, timeout: int = 15) -> Any:
    return json.loads(http_get_text(url, params=params, timeout=timeout))


def http_post_json(url: str, payload: dict[str, Any], params: dict[str, Any] | None = None, timeout: int = 60) -> Any:
    query = f"?{urlencode(params)}" if params else ""
    body = json.dumps(payload).encode("utf-8")
    req = Request(
        f"{url}{query}",
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "booktrend-agent/0.1",
        },
        method="POST",
    )
    with urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))
