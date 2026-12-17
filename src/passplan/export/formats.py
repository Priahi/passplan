"""Export shapes.

Vendor bodies follow the public request examples. They are not submitted
anywhere. ICEYE's live call also requires the caller's own contractID, so the
field is left as REPLACE_ME. Umbra grazing defaults are the published 5×5 km,
1 m, 2-look spotlight suggestion (37–80°). STAPI follows the geometry /
datetime / filter opportunity request.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from passplan.geometry.aoi import load_aois
from passplan.models import PassplanError
from passplan.util import assert_never

EXPORT_FORMATS = (
    "geojson",
    "csv",
    "ics",
    "iceye-feasibility",
    "umbra-feasibility",
    "stapi",
)


def export_document(document: dict[str, Any], fmt: str) -> str:
    if fmt == "geojson":
        return _geojson(document)
    if fmt == "csv":
        return _csv(document)
    if fmt == "ics":
        return _ics(document)
    if fmt == "iceye-feasibility":
        return _json(_iceye(document))
    if fmt == "umbra-feasibility":
        return _json(_one_or_many(_umbra_bodies(document)))
    if fmt == "stapi":
        return _json(_one_or_many(_stapi_bodies(document)))
    if fmt not in EXPORT_FORMATS:
        raise PassplanError(f"unknown export format {fmt!r}")
    assert_never(fmt)


def _geojson(document: dict[str, Any]) -> str:
    features = []
    for opportunity in _opportunities(document):
        properties = {key: value for key, value in opportunity.items() if key != "footprint"}
        features.append(
            {
                "type": "Feature",
                "id": opportunity["id"],
                "geometry": opportunity["footprint"],
                "properties": properties,
            }
        )
    return _json({"type": "FeatureCollection", "features": features})


def _csv(document: dict[str, Any]) -> str:
    fieldnames = [
        "id",
        "satellite",
        "norad_id",
        "constellation",
        "sensor",
        "aoi_index",
        "target_lat",
        "target_lon",
        "start",
        "end",
        "tca",
        "off_nadir_deg",
        "incidence_deg",
        "elevation_deg",
        "azimuth_deg",
        "roll_deg",
        "squint_deg",
        "sun_elevation_deg",
        "range_km",
        "cross_track_km",
        "along_track_km",
        "look_side",
        "cloud_probability",
        "score",
        "footprint_role",
        "elements_age_days",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for opportunity in _opportunities(document):
        row = {key: opportunity.get(key) for key in fieldnames}
        if row["cloud_probability"] is None:
            row["cloud_probability"] = ""
        writer.writerow(row)
    return buffer.getvalue()


def _ics(document: dict[str, Any]) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//passplan//imaging opportunities//EN",
        "CALSCALE:GREGORIAN",
    ]
    for opportunity in _opportunities(document):
        summary = f"{opportunity['satellite']} {opportunity['sensor']} imaging window"
        description = (
            f"off-nadir {float(opportunity['off_nadir_deg']):.2f} deg; "
            f"incidence {float(opportunity['incidence_deg']):.2f} deg; "
            f"sun {float(opportunity['sun_elevation_deg']):.2f} deg; "
            f"score {float(opportunity['score']):.3f}"
        )
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{opportunity['id']}@passplan",
                f"DTSTAMP:{_ics_stamp(opportunity['tca'])}",
                f"DTSTART:{_ics_stamp(opportunity['start'])}",
                f"DTEND:{_ics_stamp(opportunity['end'])}",
                _fold(f"SUMMARY:{_ics_text(summary)}"),
                _fold(f"DESCRIPTION:{_ics_text(description)}"),
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _iceye(document: dict[str, Any]) -> list[dict[str, Any]]:
    start, end = _window(document)
    bodies = []
    for lat, lon, _geometry in _targets(document):
        bodies.append(
            {
                "contractID": "REPLACE_ME",
                "imagingMode": "SPOTLIGHT",
                "pointOfInterest": {"lat": round(lat, 6), "lon": round(lon, 6)},
                "acquisitionWindow": {"start": start, "end": end},
                "incidenceAngle": {"min": 20, "max": 40},
            }
        )
    return bodies


def _umbra_bodies(document: dict[str, Any]) -> list[dict[str, Any]]:
    start, end = _window(document)
    bodies = []
    for lat, lon, _geometry in _targets(document):
        bodies.append(
            {
                "imagingMode": "SPOTLIGHT",
                "spotlightConstraints": {
                    "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
                    "polarization": "VV",
                    "rangeResolutionMinMeters": 1,
                    "multilookFactor": 2,
                    "grazingAngleMinDegrees": 37,
                    "grazingAngleMaxDegrees": 80,
                    "targetAzimuthAngleStartDegrees": 0,
                    "targetAzimuthAngleEndDegrees": 360,
                },
                "windowStartAt": start,
                "windowEndAt": end,
            }
        )
    return bodies


def _stapi_bodies(document: dict[str, Any]) -> list[dict[str, Any]]:
    start, end = _window(document)
    bodies = []
    for _lat, _lon, geometry in _targets(document):
        bodies.append(
            {
                "geometry": geometry,
                "datetime": f"{start}/{end}",
                "filter": None,
            }
        )
    return bodies


def _targets(document: dict[str, Any]) -> list[tuple[float, float, dict[str, Any]]]:
    query = document.get("query")
    if not isinstance(query, dict) or not isinstance(query.get("aois"), list) or not query["aois"]:
        raise PassplanError("plan is missing query.aois")
    found: list[tuple[float, float, dict[str, Any]]] = []
    for geometry in query["aois"]:
        if not isinstance(geometry, dict):
            raise PassplanError("query.aois entries must be GeoJSON geometries")
        loaded = load_aois(geometry)
        target = loaded[0]
        found.append((target.lat, target.lon, target.geometry))
    return found


def _window(document: dict[str, Any]) -> tuple[str, str]:
    query = document.get("query")
    if not isinstance(query, dict):
        raise PassplanError("plan is missing query")
    start = query.get("start")
    end = query.get("end")
    if not isinstance(start, str) or not isinstance(end, str):
        raise PassplanError("plan query is missing start and end")
    return start, end


def _opportunities(document: dict[str, Any]) -> list[dict[str, Any]]:
    rows = document.get("opportunities")
    if not isinstance(rows, list):
        raise PassplanError("plan is missing opportunities")
    cleaned: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise PassplanError("each opportunity must be an object")
        cleaned.append(row)
    return cleaned


def _one_or_many(bodies: list[dict[str, Any]]) -> dict[str, Any] | list[dict[str, Any]]:
    if len(bodies) == 1:
        return bodies[0]
    return bodies


def _json(payload: object) -> str:
    return json.dumps(payload, indent=2) + "\n"


def _ics_stamp(value: str) -> str:
    text = value.replace("-", "").replace(":", "")
    if text.endswith("Z"):
        return text
    return text + "Z"


def _ics_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    chunks: list[str] = []
    while len(line) > 75:
        chunks.append(line[:75])
        line = " " + line[75:]
    chunks.append(line)
    return "\r\n".join(chunks)
