"""Download public GP element sets from CelesTrak.

The core planner never calls this. Tests use a stand-in opener so they stay
offline. The GP endpoint accepts one catalog number per request, so a list of
NORAD ids becomes one URL each. CelesTrak's conditions of use are at
https://celestrak.org/.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from typing import Protocol

from passplan import __version__
from passplan.models import PassplanError

CELESTRAK_GP = "https://celestrak.org/NORAD/elements/gp.php"
USER_AGENT = f"passplan/{__version__} (+https://github.com/Priahi/passplan)"
# One request per second keeps a multi-id fetch inside CelesTrak's published pace.
REQUEST_PAUSE_SECONDS = 1.0


class _Response(Protocol):
    def read(self) -> bytes | str: ...

    def close(self) -> None: ...


def celestrak_gp_urls(
    *,
    norad_ids: Sequence[int] | None = None,
    group: str | None = None,
    fmt: str = "json",
) -> list[str]:
    """Return one GP URL per catalog number, or one URL for a named group."""
    if fmt not in {"json", "tle"}:
        raise PassplanError("element format must be json or tle")
    if norad_ids and group:
        raise PassplanError("pass norad ids or a CelesTrak group name, not both")
    if norad_ids:
        ordered = _dedupe(norad_ids)
        if not ordered:
            raise PassplanError("pass norad ids or a CelesTrak group name to fetch elements")
        return [f"{CELESTRAK_GP}?CATNR={norad}&FORMAT={fmt}" for norad in ordered]
    if group:
        query = urllib.parse.urlencode({"GROUP": group, "FORMAT": fmt})
        return [f"{CELESTRAK_GP}?{query}"]
    raise PassplanError("pass norad ids or a CelesTrak group name to fetch elements")


def fetch_elements_text(
    url: str,
    *,
    timeout: float = 60.0,
    opener: Callable[..., _Response] | None = None,
) -> str:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/plain"},
    )
    open_url = opener or urllib.request.urlopen
    try:
        response = open_url(request, timeout=timeout)
    except urllib.error.URLError as exc:
        raise PassplanError(f"could not download elements from CelesTrak: {exc}") from exc
    try:
        payload = response.read()
    finally:
        response.close()
    if isinstance(payload, str):
        text = payload
    else:
        text = payload.decode("utf-8", errors="replace")
    stripped = text.lstrip()
    if not stripped or stripped.startswith("<") or stripped.lower().startswith("invalid"):
        raise PassplanError("CelesTrak did not return element sets")
    return text


def fetch_element_sets(
    urls: Sequence[str],
    *,
    fmt: str,
    timeout: float = 60.0,
    opener: Callable[..., _Response] | None = None,
    pause_seconds: float = REQUEST_PAUSE_SECONDS,
) -> str:
    """Download each URL and join the bodies into one JSON array or TLE block."""
    if fmt not in {"json", "tle"}:
        raise PassplanError("element format must be json or tle")
    if not urls:
        raise PassplanError("no CelesTrak URLs to fetch")
    parts: list[str] = []
    for index, url in enumerate(urls):
        if index and pause_seconds > 0:
            time.sleep(pause_seconds)
        parts.append(fetch_elements_text(url, timeout=timeout, opener=opener))
    if fmt == "tle":
        return "".join(part if part.endswith("\n") else part + "\n" for part in parts)
    records: list[object] = []
    for part in parts:
        try:
            payload = json.loads(part)
        except json.JSONDecodeError as exc:
            raise PassplanError(f"CelesTrak did not return JSON: {exc}") from exc
        if isinstance(payload, list):
            records.extend(payload)
        elif isinstance(payload, dict):
            records.append(payload)
        else:
            raise PassplanError("CelesTrak JSON must be an element set or a list of them")
    return json.dumps(records)


def _dedupe(norad_ids: Sequence[int]) -> list[int]:
    seen: set[int] = set()
    ordered: list[int] = []
    for norad in norad_ids:
        catalog_number = int(norad)
        if catalog_number in seen:
            continue
        seen.add(catalog_number)
        ordered.append(catalog_number)
    return ordered
