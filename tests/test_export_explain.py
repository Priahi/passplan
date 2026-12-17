"""Exporters and the explanation text."""

import json
from datetime import timedelta

from tests.support import EPOCH, catalog, omm, optical_constellation

from passplan.explain import explain_from_plan, explain_opportunity
from passplan.export.formats import export_document
from passplan.orbit.elements import parse_elements
from passplan.orbit.propagate import propagate
from passplan.planner import find_opportunities


def _plan():
    elements = parse_elements(json.dumps([omm()]))
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    result = find_opportunities(
        {"type": "Point", "coordinates": [state.lon_deg, state.lat_deg]},
        moment - timedelta(minutes=15),
        moment + timedelta(minutes=15),
        elements,
        catalog(optical_constellation()),
        min_sun_elevation_deg=-90,
        step_seconds=20,
    )
    return result.to_dict()


def test_geojson_csv_ics_and_request_bodies():
    document = _plan()
    geojson = json.loads(export_document(document, "geojson"))
    assert geojson["type"] == "FeatureCollection"
    assert geojson["features"]
    assert geojson["features"][0]["geometry"]["type"] == "Polygon"
    csv_text = export_document(document, "csv")
    assert "off_nadir_deg" in csv_text.splitlines()[0]
    assert len(csv_text.splitlines()) >= 2
    ics = export_document(document, "ics")
    assert "BEGIN:VEVENT" in ics
    assert "DTSTART:" in ics
    iceye = json.loads(export_document(document, "iceye-feasibility"))
    assert isinstance(iceye, list)
    assert iceye[0]["imagingMode"] == "SPOTLIGHT"
    assert iceye[0]["contractID"] == "REPLACE_ME"
    assert "pointOfInterest" in iceye[0]
    umbra = json.loads(export_document(document, "umbra-feasibility"))
    assert umbra["imagingMode"] == "SPOTLIGHT"
    assert umbra["spotlightConstraints"]["grazingAngleMinDegrees"] == 37
    stapi = json.loads(export_document(document, "stapi"))
    assert stapi["geometry"]["type"] == "Point"
    assert "/" in stapi["datetime"]
    assert stapi["filter"] is None


def test_explain_names_the_score_and_the_limits():
    document = _plan()
    text = explain_opportunity(document["opportunities"][0])
    assert "Score" in text
    assert "EXAMPLE-OPTICAL" in text
    assert "Tasking priority" in text
    again = explain_from_plan(document, document["opportunities"][0]["id"])
    assert again == text
