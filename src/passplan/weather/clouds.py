"""Cloud probability at an acquisition time.

The live source is the Open-Meteo forecast API (`hourly=cloud_cover`).
API data are offered under CC BY 4.0 and must be attributed. The public
endpoint is published for open-source and non-commercial use; other use
goes through Open-Meteo's customer API. See https://open-meteo.com/en/licence.

A file of the same JSON shape, or a small `{samples: [...]}` series, keeps
tests and demos offline. Missing hours stay unknown. The score then drops
the cloud term instead of assuming clear sky.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from passplan.earth import UTC
from passplan.models import PassplanError
from passplan.util import parse_time

OPEN_METEO_ATTRIBUTION = (
    "Weather data by Open-Meteo.com (https://open-meteo.com/), licence CC BY 4.0"
)
OPEN_METEO_FORECAST = "https://api.open-meteo.com/v1/forecast"


@dataclass(frozen=True)
class SeriesCloudProvider:
    samples: tuple[tuple[datetime, float], ...]
    source_attribution: str | None = None

    def probability(self, moment: datetime, lat: float, lon: float) -> float | None:
        del lat, lon
        return interpolate(self.samples, moment)

    def attribution(self) -> str | None:
        return self.source_attribution


def load_cloud_file(path: Path) -> SeriesCloudProvider:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PassplanError(f"could not read cloud file {path}: {exc}") from exc
    samples, attribution = parse_cloud_document(payload)
    return SeriesCloudProvider(samples, attribution)


def parse_cloud_document(payload: object) -> tuple[tuple[tuple[datetime, float], ...], str | None]:
    if not isinstance(payload, dict):
        raise PassplanError("cloud document must be a JSON object")
    attribution = payload.get("attribution")
    credit = str(attribution) if isinstance(attribution, str) and attribution else None
    if "hourly" in payload:
        return _parse_open_meteo(payload), credit or OPEN_METEO_ATTRIBUTION
    rows = payload.get("samples")
    if not isinstance(rows, list) or not rows:
        raise PassplanError("cloud document needs samples or an Open-Meteo hourly object")
    parsed: list[tuple[datetime, float]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise PassplanError("each cloud sample must be an object")
        percent = row.get("cloud_cover_percent", row.get("cloud_cover"))
        parsed.append((parse_time(str(row["time"])), _fraction(percent)))
    parsed.sort(key=lambda item: item[0])
    return tuple(parsed), credit


def _parse_open_meteo(payload: dict[str, object]) -> tuple[tuple[datetime, float], ...]:
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict):
        raise PassplanError("Open-Meteo document has no hourly object")
    times = hourly.get("time")
    covers = hourly.get("cloud_cover")
    if not isinstance(times, list) or not isinstance(covers, list) or len(times) != len(covers):
        raise PassplanError("Open-Meteo hourly.time and hourly.cloud_cover must be the same length")
    parsed: list[tuple[datetime, float]] = []
    for stamp, cover in zip(times, covers, strict=True):
        parsed.append((_open_meteo_time(str(stamp)), _fraction(cover)))
    parsed.sort(key=lambda item: item[0])
    return tuple(parsed)


def _open_meteo_time(text: str) -> datetime:
    """Open-Meteo hourly stamps are UTC when timezone=UTC, often without a suffix."""
    if text.endswith("Z") or "+" in text[10:]:
        return parse_time(text)
    if "T" not in text:
        return parse_time(text)
    if len(text) == 16:
        text = text + ":00"
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def _fraction(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise PassplanError(f"cloud cover is not a number: {value!r}")
    try:
        number = float(value)
    except ValueError as exc:
        raise PassplanError(f"cloud cover is not a number: {value!r}") from exc
    if number > 1.0:
        number = number / 100.0
    if number < 0.0 or number > 1.0:
        raise PassplanError(f"cloud cover must be 0–1 or 0–100, got {value!r}")
    return number


def interpolate(samples: tuple[tuple[datetime, float], ...], moment: datetime) -> float | None:
    if not samples:
        return None
    moment = moment.astimezone(UTC)
    if moment < samples[0][0] or moment > samples[-1][0]:
        return None
    for index, (stamp, probability) in enumerate(samples):
        if stamp == moment:
            return probability
        if stamp > moment:
            previous_stamp, previous = samples[index - 1]
            span = (stamp - previous_stamp).total_seconds()
            if span <= 0.0:
                return previous
            weight = (moment - previous_stamp).total_seconds() / span
            return previous + (probability - previous) * weight
    return samples[-1][1]


def open_meteo_provider(
    lat: float,
    lon: float,
    start: datetime,
    end: datetime,
    *,
    timeout: float = 30.0,
) -> SeriesCloudProvider:
    """Fetch hourly cloud cover. This performs a network request."""
    start_date = start.astimezone(UTC).date()
    end_date = max(start_date, (end.astimezone(UTC) - timedelta(seconds=1)).date())
    query = (
        f"{OPEN_METEO_FORECAST}?latitude={lat:.5f}&longitude={lon:.5f}"
        f"&hourly=cloud_cover&start_date={start_date.isoformat()}"
        f"&end_date={end_date.isoformat()}&timezone=UTC"
    )
    request = urllib.request.Request(query, headers={"User-Agent": "passplan", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as exc:
        raise PassplanError(f"Open-Meteo request failed: {exc}") from exc
    samples, attribution = parse_cloud_document(payload)
    return SeriesCloudProvider(samples, attribution)
