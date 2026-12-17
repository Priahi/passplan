"""TLE and OMM (CelesTrak GP JSON) readers.

Both forms feed the same SGP4 record. OMM is the one that can carry catalogue
numbers above 99999, which no longer fit in a two-line element set.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from sgp4.api import Satrec
from sgp4.conveniences import sat_epoch_datetime
from sgp4.io import verify_checksum
from sgp4.omm import initialize as initialize_omm

from passplan.earth import UTC
from passplan.models import PassplanError


@dataclass(frozen=True)
class ElementSet:
    name: str
    norad_id: int
    cospar_id: str | None
    epoch: datetime
    satrec: Satrec
    source: str


def parse_elements(text: str) -> list[ElementSet]:
    """Parse a TLE text block or a CelesTrak GP / OMM JSON document."""
    stripped = text.strip()
    if not stripped:
        raise PassplanError("orbital element text is empty")
    if stripped[0] in "[{":
        return _parse_omm_json(stripped)
    return _parse_tle(text)


def _parse_tle(text: str) -> list[ElementSet]:
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    found: list[ElementSet] = []
    pending_name: str | None = None
    index = 0
    while index < len(lines):
        line = lines[index]
        next_is_pair = (
            line.startswith("1 ")
            and index + 1 < len(lines)
            and lines[index + 1].startswith("2 ")
        )
        if next_is_pair:
            line1 = _pad_checksum_line(line)
            line2 = _pad_checksum_line(lines[index + 1])
            try:
                verify_checksum(line1, line2)
                satrec = Satrec.twoline2rv(line1, line2)
            except ValueError as exc:
                raise PassplanError(f"could not read TLE: {exc}") from exc
            norad = int(satrec.satnum)
            name = pending_name or f"NORAD-{norad}"
            pending_name = None
            epoch = sat_epoch_datetime(satrec)
            if epoch.tzinfo is None:
                epoch = epoch.replace(tzinfo=UTC)
            found.append(
                ElementSet(
                    name=name,
                    norad_id=norad,
                    cospar_id=_cospar_from_designator(getattr(satrec, "intldesg", "") or ""),
                    epoch=epoch.astimezone(UTC),
                    satrec=satrec,
                    source="tle",
                )
            )
            index += 2
            continue
        if line.startswith("2 "):
            raise PassplanError("TLE line 2 has no matching line 1")
        pending_name = line
        index += 1
    if not found:
        raise PassplanError("no TLE sets found")
    return found


def _pad_checksum_line(line: str) -> str:
    if len(line) < 69:
        raise PassplanError(f"TLE line is {len(line)} characters; expected 69:\n{line}")
    return line[:69]


def _parse_omm_json(text: str) -> list[ElementSet]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PassplanError(f"orbital element JSON is not valid: {exc}") from exc
    records = _omm_records(payload)
    if not records:
        raise PassplanError("orbital element JSON did not contain any element sets")
    found: list[ElementSet] = []
    for record in records:
        found.append(_omm_record(record))
    return found


def _omm_records(payload: object) -> list[dict[str, object]]:
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict):
        if "NORAD_CAT_ID" in payload or "norad_cat_id" in payload:
            records = [payload]
        elif isinstance(payload.get("member"), list):
            records = payload["member"]
        else:
            raise PassplanError("orbital element JSON must be an OMM object or a list of them")
    else:
        raise PassplanError("orbital element JSON must be an object or a list")
    collected: list[dict[str, object]] = []
    for record in records:
        if not isinstance(record, dict):
            raise PassplanError("each OMM record must be an object")
        collected.append(record)
    return collected


def _omm_record(raw: dict[str, object]) -> ElementSet:
    fields = {str(key).upper(): value for key, value in raw.items()}
    required = ("NORAD_CAT_ID", "EPOCH", "MEAN_MOTION", "ECCENTRICITY", "INCLINATION",
                "RA_OF_ASC_NODE", "ARG_OF_PERICENTER", "MEAN_ANOMALY")
    missing = [key for key in required if key not in fields]
    if missing:
        raise PassplanError(f"OMM record is missing {', '.join(missing)}")
    fields.setdefault("OBJECT_NAME", f"NORAD-{fields['NORAD_CAT_ID']}")
    fields.setdefault("OBJECT_ID", "2026-001A")
    fields.setdefault("CLASSIFICATION_TYPE", "U")
    fields.setdefault("EPHEMERIS_TYPE", 0)
    fields.setdefault("ELEMENT_SET_NO", 1)
    fields.setdefault("REV_AT_EPOCH", 0)
    fields.setdefault("BSTAR", 0.0)
    fields.setdefault("MEAN_MOTION_DOT", 0.0)
    fields.setdefault("MEAN_MOTION_DDOT", 0.0)
    fields["EPOCH"] = _normalize_epoch(str(fields["EPOCH"]))
    raw_norad = fields["NORAD_CAT_ID"]
    if isinstance(raw_norad, bool) or not isinstance(raw_norad, (int, str)):
        raise PassplanError(f"NORAD_CAT_ID is not an integer: {raw_norad!r}")
    try:
        norad = int(raw_norad)
    except ValueError as exc:
        raise PassplanError(f"NORAD_CAT_ID is not an integer: {raw_norad!r}") from exc
    satrec = Satrec()
    try:
        initialize_omm(satrec, fields)
    except (KeyError, TypeError, ValueError) as exc:
        raise PassplanError(f"could not initialise SGP4 from OMM for NORAD {norad}: {exc}") from exc
    epoch = datetime.strptime(str(fields["EPOCH"]), "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=UTC)
    name = str(fields["OBJECT_NAME"]).strip() or f"NORAD-{norad}"
    return ElementSet(
        name=name,
        norad_id=norad,
        cospar_id=str(fields["OBJECT_ID"]),
        epoch=epoch,
        satrec=satrec,
        source="omm",
    )


def _normalize_epoch(value: str) -> str:
    text = value.strip().replace("Z", "")
    if "T" not in text:
        raise PassplanError(f"OMM EPOCH must be an ISO timestamp: {value!r}")
    if "." not in text:
        text = text + ".000000"
    head, fraction = text.split(".", 1)
    digits = "".join(character for character in fraction if character.isdigit())
    digits = (digits + "000000")[:6]
    return f"{head}.{digits}"


def _cospar_from_designator(designator: str) -> str | None:
    text = designator.strip()
    if len(text) < 6:
        return None
    year_token = text[:2]
    if not year_token.isdigit():
        return None
    year = int(year_token)
    year += 2000 if year < 57 else 1900
    return f"{year}-{text[2:5]}{text[5:]}".rstrip()
