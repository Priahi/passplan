"""TLE and OMM parsing, including one public Sentinel-1C element set."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from passplan.models import PassplanError
from passplan.orbit.elements import parse_elements
from passplan.orbit.fetch import (
    celestrak_gp_urls,
    fetch_element_sets,
    fetch_elements_text,
)
from passplan.orbit.propagate import propagate

FIXTURES = Path(__file__).parent / "fixtures"


def test_public_sentinel_1c_tle_propagates_near_the_published_altitude():
    elements = parse_elements((FIXTURES / "sentinel-1c.tle").read_text(encoding="utf-8"))
    assert len(elements) == 1
    sentinel = elements[0]
    assert sentinel.name == "SENTINEL-1C"
    assert sentinel.norad_id == 62261
    assert sentinel.cospar_id == "2024-235A"
    state = propagate(sentinel, sentinel.epoch)
    assert state is not None
    assert 660.0 < state.alt_km < 740.0


def test_public_omm_matches_tle_at_epoch():
    tle = parse_elements((FIXTURES / "sentinel-1c.tle").read_text(encoding="utf-8"))[0]
    omm = parse_elements((FIXTURES / "sentinel-1c.omm.json").read_text(encoding="utf-8"))[0]
    assert omm.norad_id == 62261
    tle_state = propagate(tle, tle.epoch)
    omm_state = propagate(omm, tle.epoch)
    assert tle_state is not None and omm_state is not None
    difference = sum((a - b) ** 2 for a, b in zip(tle_state.r_ecef_km, omm_state.r_ecef_km, strict=True)) ** 0.5
    assert difference < 5.0


def test_bad_checksum_is_rejected():
    line1 = "1 62261U 24235A   26351.01260514 -.00000082  00000+0 -76767-5 0  9990"
    line2 = "2 62261  98.1822 355.7049 0001193  90.2649 269.8688 14.59199064108077"
    with pytest.raises(PassplanError):
        parse_elements(f"{line1}\n{line2}\n")


def test_omm_without_mean_motion_is_rejected():
    payload = json.loads((FIXTURES / "sentinel-1c.omm.json").read_text(encoding="utf-8"))
    record = payload[0]
    del record["MEAN_MOTION"]
    with pytest.raises(PassplanError):
        parse_elements(json.dumps(record))


def test_propagation_is_deterministic():
    elements = parse_elements((FIXTURES / "sentinel-1c.tle").read_text(encoding="utf-8"))[0]
    moment = datetime(2026, 12, 17, 3, tzinfo=UTC)
    first = propagate(elements, moment)
    second = propagate(elements, moment)
    assert first == second


def test_celestrak_url_builder():
    assert celestrak_gp_urls(norad_ids=[62261, 66315]) == [
        "https://celestrak.org/NORAD/elements/gp.php?CATNR=62261&FORMAT=json",
        "https://celestrak.org/NORAD/elements/gp.php?CATNR=66315&FORMAT=json",
    ]
    assert celestrak_gp_urls(norad_ids=[62261, 62261]) == [
        "https://celestrak.org/NORAD/elements/gp.php?CATNR=62261&FORMAT=json",
    ]
    group_url = celestrak_gp_urls(group="resource", fmt="tle")
    assert group_url == ["https://celestrak.org/NORAD/elements/gp.php?GROUP=resource&FORMAT=tle"]


def test_multi_norad_fetch_requests_each_catalog_number():
    calls: list[str] = []

    class Response:
        def __init__(self, norad: str) -> None:
            self._body = json.dumps([{"NORAD_CAT_ID": int(norad)}]).encode()

        def read(self) -> bytes:
            return self._body

        def close(self) -> None:
            return None

    def opener(request, timeout):
        calls.append(request.full_url)
        norad = request.full_url.split("CATNR=")[1].split("&")[0]
        assert timeout == 60.0
        return Response(norad)

    text = fetch_element_sets(
        celestrak_gp_urls(norad_ids=[62261, 40697]),
        fmt="json",
        opener=opener,
        pause_seconds=0,
    )
    payload = json.loads(text)
    assert [row["NORAD_CAT_ID"] for row in payload] == [62261, 40697]
    assert calls == celestrak_gp_urls(norad_ids=[62261, 40697])


def test_fetch_uses_the_opener_and_rejects_html():
    captured = {}

    class Response:
        def read(self):
            return b"SENTINEL-1C\n1 00000U 00000A   26001.00000000  .00000000  00000-0  00000-0 0  0000\n"

        def close(self):
            captured["closed"] = True

    def opener(request, timeout):
        captured["url"] = request.full_url
        captured["agent"] = request.get_header("User-agent")
        captured["timeout"] = timeout
        return Response()

    text = fetch_elements_text("https://celestrak.org/example", opener=opener)
    assert "SENTINEL-1C" in text
    assert captured["closed"] is True
    assert "passplan" in captured["agent"]
    with pytest.raises(PassplanError):
        fetch_elements_text(
            "https://celestrak.org/example",
            opener=lambda request, timeout: ResponseHTML(),
        )


class ResponseHTML:
    def read(self):
        return b"<html>nope</html>"

    def close(self):
        return None
