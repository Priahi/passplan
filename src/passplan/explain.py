"""Plain-language account of one scored opportunity."""

from __future__ import annotations

from typing import Any

from passplan.models import PassplanError

LIMITS = (
    "Limits: SGP4 is propagated in TEME and rotated to ECEF with Greenwich mean "
    "sidereal time only, so a window can be off by kilometres once a TLE is more "
    "than a few days old. Tasking priority, conflicts and downlink are invisible. "
    "Terrain is ignored. Catalogue angle limits are copied from public spec sheets "
    "and can lag the operator. A cloud figure is a forecast area fraction, not a mask."
)


def explain_opportunity(opportunity: dict[str, Any]) -> str:
    required = ("satellite", "norad_id", "sensor", "start", "end", "tca", "score", "score_terms")
    missing = [key for key in required if key not in opportunity]
    if missing:
        raise PassplanError(f"opportunity is missing {', '.join(missing)}")
    terms = opportunity["score_terms"]
    if not isinstance(terms, list):
        raise PassplanError("score_terms must be a list")
    lines = [
        (
            f"{opportunity['satellite']} ({opportunity['norad_id']}) "
            f"{opportunity['sensor']} / {opportunity.get('constellation', '')}"
        ).rstrip(),
        f"Window {opportunity['start']} to {opportunity['end']} (end exclusive).",
        f"Best time {opportunity['tca']}.",
        (
            f"Off-nadir {float(opportunity['off_nadir_deg']):.2f}°, "
            f"incidence {float(opportunity['incidence_deg']):.2f}°, "
            f"roll {float(opportunity['roll_deg']):.2f}°, "
            f"squint {float(opportunity['squint_deg']):.2f}°, "
            f"Sun elevation {float(opportunity['sun_elevation_deg']):.2f}°."
        ),
    ]
    cloud = opportunity.get("cloud_probability")
    if cloud is None:
        lines.append("Cloud probability was not available, so it was left out of the score.")
    else:
        lines.append(f"Cloud probability {float(cloud):.2f}.")
    lines.append("Score terms, averaged with equal weight:")
    for term in terms:
        if not isinstance(term, dict):
            raise PassplanError("each score term must be an object")
        lines.append(f"- {term['name']}: {float(term['value']):.3f}. {term['detail']}")
    lines.append(f"Score {float(opportunity['score']):.3f}.")
    age = opportunity.get("elements_age_days")
    if isinstance(age, (int, float)):
        lines.append(f"Element set age at the best time: {float(age):.2f} days.")
    role = opportunity.get("footprint_role")
    if role == "marker":
        lines.append("The footprint is a line-of-sight marker, not an antenna pattern.")
    elif role == "swath":
        lines.append("The footprint is a planning swath segment around closest approach.")
    elif role == "scene":
        lines.append("The footprint is the steered scene size centred on the target.")
    lines.append(LIMITS)
    return "\n".join(lines) + "\n"


def explain_from_plan(document: dict[str, Any], opportunity_id: str) -> str:
    rows = document.get("opportunities")
    if not isinstance(rows, list):
        raise PassplanError("plan is missing opportunities")
    for row in rows:
        if isinstance(row, dict) and row.get("id") == opportunity_id:
            return explain_opportunity(row)
    raise PassplanError(f"no opportunity with id {opportunity_id}")
