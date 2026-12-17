"""Vendor-neutral imaging-opportunity planner for Earth observation."""

from importlib.metadata import PackageNotFoundError, version

from passplan.catalog.load import load_catalog
from passplan.models import PassplanError, PlanResult
from passplan.orbit.elements import parse_elements
from passplan.planner import find_opportunities
from passplan.weather.clouds import load_cloud_file

try:
    __version__ = version("passplan")
except PackageNotFoundError:
    __version__ = "0.1.0"

__all__ = [
    "PassplanError",
    "PlanResult",
    "__version__",
    "find_opportunities",
    "load_catalog",
    "load_cloud_file",
    "parse_elements",
]
