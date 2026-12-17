"""Transparent, equal-weight scores.

Optical quality falls as the look leaves nadir and as the Sun gets low.
SAR quality follows the published incidence window and, when the source
separates them, the performant band inside it. SAR does not reward nadir:
a broadside mid-incidence look is the one the sensor is built for.
RF quality follows elevation above the horizon. Cloud, when it is known,
is one more equal term. Unknown cloud is left out rather than invented.
"""

from __future__ import annotations

from passplan.earth import clamp
from passplan.geometry.look import off_nadir_for_ground_range
from passplan.models import AccessModel, AccessSpec, Sample, ScoreTerm, Sensor
from passplan.util import assert_never

# Illumination term saturates here. Higher Sun still helps a scene, but the
# planner stops increasing the score so a 70° noon does not drown geometry.
SUN_SATURATION_DEG = 45.0


def score_sample(
    sample: Sample,
    sensor: Sensor,
    access: AccessSpec,
    *,
    user_max_off_nadir_deg: float | None,
    min_sun_elevation_deg: float,
    cloud_probability: float | None,
) -> tuple[float, tuple[ScoreTerm, ...]]:
    terms: list[ScoreTerm] = []
    if sensor is Sensor.OPTICAL:
        limit = _off_nadir_limit(access, user_max_off_nadir_deg)
        value = clamp(1.0 - sample.off_nadir_deg / limit, 0.0, 1.0)
        terms.append(
            ScoreTerm(
                "off_nadir",
                value,
                f"{sample.off_nadir_deg:.2f}° off nadir against a {limit:.2f}° planning limit",
            )
        )
        span = max(SUN_SATURATION_DEG - min_sun_elevation_deg, 1e-6)
        sun_value = clamp((sample.sun_elevation_deg - min_sun_elevation_deg) / span, 0.0, 1.0)
        terms.append(
            ScoreTerm(
                "sun",
                sun_value,
                (
                    f"Sun elevation {sample.sun_elevation_deg:.2f}°; "
                    f"the term is 0 at {min_sun_elevation_deg:.1f}° and 1 at {SUN_SATURATION_DEG:.0f}°"
                ),
            )
        )
    elif sensor is Sensor.SAR:
        incidence_value = incidence_quality(sample.incidence_deg, access)
        prefer_min, prefer_max = _prefer_bounds(access)
        terms.append(
            ScoreTerm(
                "incidence",
                incidence_value,
                (
                    f"incidence {sample.incidence_deg:.2f}°; preferred band "
                    f"{prefer_min:.1f}–{prefer_max:.1f}° inside "
                    f"{access.incidence_min_deg:.1f}–{access.incidence_max_deg:.1f}°"
                ),
            )
        )
    elif sensor is Sensor.RF:
        elevation_value = clamp(sample.elevation_deg / 90.0, 0.0, 1.0)
        terms.append(
            ScoreTerm(
                "elevation",
                elevation_value,
                f"elevation {sample.elevation_deg:.2f}° on a line-of-sight check",
            )
        )
    else:
        assert_never(sensor)
    if cloud_probability is not None:
        clear = clamp(1.0 - cloud_probability, 0.0, 1.0)
        terms.append(
            ScoreTerm(
                "cloud",
                clear,
                f"cloud probability {cloud_probability:.2f}; the term is the clear fraction",
            )
        )
    if not terms:
        return 0.0, ()
    score = sum(term.value for term in terms) / len(terms)
    return score, tuple(terms)


def _off_nadir_limit(access: AccessSpec, user_max_off_nadir_deg: float | None) -> float:
    caps: list[float] = []
    if access.max_off_nadir_deg is not None and access.max_off_nadir_deg > 0:
        caps.append(access.max_off_nadir_deg)
    if user_max_off_nadir_deg is not None and user_max_off_nadir_deg > 0:
        caps.append(user_max_off_nadir_deg)
    if (
        access.model is AccessModel.NADIR_SWATH
        and access.swath_km is not None
        and access.reference_altitude_km is not None
        and access.reference_altitude_km > 0
    ):
        caps.append(off_nadir_for_ground_range(access.swath_km / 2.0, access.reference_altitude_km))
    if not caps:
        caps.append(45.0)
    return max(min(caps), 1e-3)


def _prefer_bounds(access: AccessSpec) -> tuple[float, float]:
    access_min = access.incidence_min_deg if access.incidence_min_deg is not None else 0.0
    access_max = access.incidence_max_deg if access.incidence_max_deg is not None else 90.0
    if access.incidence_prefer_min_deg is None or access.incidence_prefer_max_deg is None:
        return access_min, access_max
    return access.incidence_prefer_min_deg, access.incidence_prefer_max_deg


def incidence_quality(incidence_deg: float, access: AccessSpec) -> float:
    access_min = access.incidence_min_deg if access.incidence_min_deg is not None else 0.0
    access_max = access.incidence_max_deg if access.incidence_max_deg is not None else 90.0
    prefer_min, prefer_max = _prefer_bounds(access)
    if prefer_min <= incidence_deg <= prefer_max:
        return 1.0
    if incidence_deg < prefer_min:
        width = prefer_min - access_min
        if width <= 0.0:
            return 0.0
        return clamp((incidence_deg - access_min) / width, 0.0, 1.0)
    width = access_max - prefer_max
    if width <= 0.0:
        return 0.0
    return clamp((access_max - incidence_deg) / width, 0.0, 1.0)
