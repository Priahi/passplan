# passplan

`passplan` reports when an optical, SAR, or RF satellite can image a place, and ranks those passes.

Give it a GeoJSON area, a half-open UTC window, and orbital elements. It propagates the elements with SGP4, drops passes outside each sensor's published access limits, and scores what remains from off-nadir angle or incidence, Sun elevation, and cloud cover when you supply a forecast. The score is the mean of those terms. `explain` prints each term.

The tool does not task a satellite or submit a request to a vendor. Export bodies are JSON on your machine.

Author: Parsa Riahi, Toronto.

## Install

Python 3.11, 3.12, or 3.13.

```bash
pip install passplan
```

From a checkout of this repository:

```bash
pip install -e ".[dev]"
```

## Toronto, 18 to 25 December 2026

`examples/toronto.geojson` is a polygon over downtown Toronto. The centroid used for weather is 43.65000 N, 79.38500 W. The element file and the cloud file were downloaded on 2026-12-17: GP data from CelesTrak for Sentinel-2A/B/C, Landsat 8 and 9, and Sentinel-1A/C/D, and the Open-Meteo hourly cloud forecast for that centroid. This command reprints the table below.

```bash
passplan find \
  --aoi examples/toronto.geojson \
  --from 2026-12-18 \
  --to 2026-12-25 \
  --elements examples/toronto-gp.json \
  --sensors optical,sar \
  --weather-file examples/toronto-clouds.json
```

```text
satellite              sensor   tca                     off    inc    sun  cloud  score
SENTINEL-1A            sar      2026-12-21T23:04:01Z   26.4   29.6  -13.9   0.22   0.89
SENTINEL-2C            optical  2026-12-21T16:21:15Z    1.0    1.1   21.8   0.71   0.54
SENTINEL-1C            sar      2026-12-18T11:29:12Z   29.0   32.6  -13.3   1.00   0.50
SENTINEL-1D            sar      2026-12-24T11:29:25Z   29.0   32.6  -13.8   1.00   0.50
SENTINEL-1D            sar      2026-12-20T23:07:55Z   30.7   34.5  -14.7   1.00   0.50
SENTINEL-1A            sar      2026-12-20T11:22:10Z   36.9   41.7  -14.7   1.00   0.50
SENTINEL-1D            sar      2026-12-19T11:21:16Z   37.6   42.6  -14.8   1.00   0.50
SENTINEL-1C            sar      2026-12-19T23:15:52Z   38.9   44.1  -16.1   1.00   0.50
SENTINEL-2A            optical  2026-12-23T16:21:13Z    1.1    1.2   21.7   1.00   0.44
LANDSAT 9              optical  2026-12-18T16:03:51Z    3.8    4.2   21.0   1.00   0.30
LANDSAT 8              optical  2026-12-19T15:57:41Z    6.1    6.8   20.6   1.00   0.19
```

`tca` is the best instant inside the pass. `off` and `inc` are off-nadir and incidence in degrees. `sun` is solar elevation in degrees. `cloud` is the forecast cloud fraction. Rows are sorted by score, then range.

SENTINEL-1A on 21 December scores 0.89 because 29.6 degrees incidence is inside the Interferometric Wide preferred band and the cloud fraction is 0.22. SAR does not use the Sun term, so a night pass can outrank a daylight optical pass. SENTINEL-2C the same day is about 1 degree off nadir with the Sun at 21.8 degrees, but cloud cover of 0.71 cuts the score to 0.54. Passes with cloud 1.00 have a clear-fraction term of 0, so their score is pulled down. On stderr the run also says that this element file matched no ICEYE, SkySat, or Umbra names, and it prints the Open-Meteo attribution.

`passplan explain --input plan.json --id 39634-20261221T230401Z` prints the two terms for that Sentinel-1A pass (incidence 1.000 and cloud 0.778, mean 0.889) and the limits copied at the bottom of every explanation. Write the plan with `find -o plan.json`.

A fresh download will not match the table. CelesTrak's GP endpoint accepts one catalog number per request, so `fetch-elements` issues one request per id and waits one second between requests. `--weather open-meteo` sends the area centroid and the dates to Open-Meteo.

```bash
passplan fetch-elements \
  --norad 40697,42063,60989,39084,49260,39634,62261,66315 \
  -o gp.json
passplan find \
  --aoi toronto.geojson \
  --from 2026-12-18 \
  --to 2026-12-25 \
  --elements gp.json \
  --sensors optical,sar \
  --weather open-meteo
```

`toronto.geojson` can be the polygon below. `--from` and `--to` are UTC. A bare date is 00:00 UTC. The end instant is not included.

```json
{
  "type": "Polygon",
  "coordinates": [[
    [-79.40, 43.64],
    [-79.37, 43.64],
    [-79.37, 43.66],
    [-79.40, 43.66],
    [-79.40, 43.64]
  ]]
}
```

## Offline example

The files under `examples/` other than the Toronto snapshot are synthetic. This command needs no network and no key.

```bash
passplan find \
  --aoi examples/field.geojson \
  --from 2026-06-01T00:00:00Z \
  --to 2026-06-01T06:00:00Z \
  --elements examples/elements.json \
  --catalog examples/catalog \
  --weather-file examples/clouds.json
```

The field is a small polygon near 14.73 N, 116.06 E. On 2026-06-01 the synthetic optical satellite flies over it with the Sun at about 41 degrees and a cloud probability of 0.23. The RF satellite is on the same orbit, so it has a line of sight at the same minute. The SAR satellite is on a track about 3 degrees of node away and sees the field at 26 degrees off nadir, inside its preferred incidence band.

```text
satellite              sensor   tca                     off    inc    sun  cloud  score
EXAMPLE-OPTICAL        optical  2026-06-01T00:50:00Z    0.0    0.0   41.4   0.23   0.89
EXAMPLE-SAR            sar      2026-06-01T00:49:51Z   26.4   29.2   41.3   0.23   0.89
EXAMPLE-RF             rf       2026-06-01T00:50:00Z    0.0    0.0   41.4   0.23   0.89
```

The optical score is the mean of three equal terms: nearly 1 for a nadir look (the swath edge is about 13 degrees off nadir), about 0.91 for the Sun between the 5 degree cutoff and 45 degrees, and about 0.77 for the clear fraction. The SAR score does not reward nadir. It is 1 on incidence because 29 degrees sits in the 20 to 40 degree preferred band, then the same cloud term.

## Python

`find_opportunities` takes GeoJSON text or a dict, timezone-aware datetimes, and TLE or OMM text. `load_catalog` reads a directory of constellation YAML files, or the packaged catalogue when the directory is omitted. The window is half-open.

```python
from datetime import datetime, timezone
from pathlib import Path

from passplan import find_opportunities, load_catalog, load_cloud_file

root = Path("examples")
plan = find_opportunities(
    (root / "field.geojson").read_text(encoding="utf-8"),
    datetime(2026, 6, 1, tzinfo=timezone.utc),
    datetime(2026, 6, 1, 6, tzinfo=timezone.utc),
    (root / "elements.json").read_text(encoding="utf-8"),
    load_catalog(root / "catalog"),
    weather=load_cloud_file(root / "clouds.json"),
)
for item in plan.opportunities:
    print(item.satellite, item.tca.strftime("%Y-%m-%dT%H:%M:%SZ"), f"{item.score:.2f}")
```

```text
EXAMPLE-OPTICAL 2026-06-01T00:50:00Z 0.89
EXAMPLE-SAR 2026-06-01T00:49:51Z 0.89
EXAMPLE-RF 2026-06-01T00:50:00Z 0.89
```

Each opportunity has the angles, `score`, and `score_terms`. `plan.to_dict()` is the same document `find -o` writes. A bad window, an empty element file, or an unknown sensor raises `PassplanError`.

The same function plans the Toronto snapshot if you pass `examples/toronto.geojson`, `examples/toronto-gp.json`, `load_catalog()`, `sensors=["optical", "sar"]`, and `load_cloud_file` on `examples/toronto-clouds.json`, with the window from 2026-12-18 to 2026-12-25 UTC.

## Commands

```text
passplan find              rank imaging opportunities
passplan fetch-elements    download public GP elements from CelesTrak
passplan export            write a plan as GeoJSON, CSV, ICS, or a request body
passplan explain           print the score terms for one opportunity
passplan catalog list      list constellations in the catalogue
passplan mcp serve         MCP server on stdio
```

`passplan find --help` lists every flag. The ones that change the search:

| Flag | Default | Effect |
| --- | --- | --- |
| `--aoi` | required | GeoJSON point, polygon, feature, or collection. The target is the centroid. |
| `--from`, `--to` | required | UTC window. `--to` is excluded. A date alone is 00:00 UTC. Maximum 31 days. |
| `--elements` |  | TLE text or CelesTrak GP JSON. |
| `--fetch` | off | Download GP data. Uses `--norad`, or `--group`, or the catalogue's NORAD ids. |
| `--norad` |  | Comma-separated catalog numbers to fetch or to keep. |
| `--group` |  | One CelesTrak group, for example `resource`. |
| `--catalog` | packaged catalogue | Directory of constellation YAML files. |
| `--sensors` | all | `optical`, `sar`, `rf`, comma-separated. |
| `--max-offnadir` | catalogue limit | Extra off-nadir cap, degrees. |
| `--min-sun` | 5 | Minimum Sun elevation for optical, degrees. |
| `--step` | 15 | Coarse sample step, seconds. The best second inside that step is then refined. |
| `--weather-file` |  | Open-Meteo hourly JSON, or `{"samples": [{"time", "cloud_cover"}]}`. |
| `--weather open-meteo` |  | Fetch hourly cloud cover. Do not combine with `--weather-file`. |
| `--include-retired` | off | Keep satellites marked `retired`. |
| `--format` | `table` | `table` or `json` on stdout. |
| `-o` |  | Also write the JSON plan. |

`fetch-elements` takes `--norad` or `--group`, `--format json` (default) or `tle`, `--dry-run` to print the URLs, and `-o` to write the file. Several catalog numbers become several URLs.

`export --format` is `geojson`, `csv`, `ics`, `iceye-feasibility`, `umbra-feasibility`, or `stapi`.

`explain` reads a plan. Pass `--id` when the plan has more than one opportunity.

`catalog list` prints id, sensor, access model, and name. `--catalog` points it at another directory.

## Catalogue

Each constellation is one YAML file under `src/passplan/catalog/data/`. A row records NORAD ids when the mission is a short public list, or a name prefix when the fleet changes. Access numbers are copied from a public spec sheet. `source_url` points at that sheet.

| Constellation | Sensor | Access | What limits a pass |
| --- | --- | --- | --- |
| Sentinel-1 | SAR | right-looking swath | IW incidence 29.1 to 46.0 degrees, azimuth steering plus or minus 0.6 degrees |
| Sentinel-2 | optical | nadir swath | 290 km swath |
| Landsat 8 and 9 | optical | nadir swath | 185 km swath |
| ICEYE | SAR | steered spotlight | incidence 5 to 45 degrees (score prefers 20 to 40), squint plus or minus 45 degrees, 5 km scene |
| Umbra | SAR | steered spotlight | grazing 37 to 80 degrees (incidence 10 to 53), 5 km scene |
| SkySat | optical | steered | off-nadir up to 45 degrees, 5.5 km scene |
| HawkEye 360 | RF | line of sight | elevation above the horizon |

`--fetch` without `--norad` downloads the explicit NORAD ids. ICEYE, Umbra, SkySat, and HawkEye 360 are matched by name prefix (`ICEYE`, `UMBRA-`, `SKYSAT`, `HAWK-`) once those elements are in the file. `HAWK-` does not match `SEAHAWK`.

To add a satellite, copy a YAML file and fill `id`, `sensor`, `licence`, `licence_url`, `source_url`, `source_note`, `revisit_note`, `modality_note`, and `access`. Use `nadir_swath` with `swath_km` for a pushbroom, `side_looking` with `look_side` and an incidence range for a fixed SAR swath, `steered` for a satellite that can roll to the target, or `above_horizon` for a radio line of sight. Point `--catalog` at the directory before you put the file in the package.

Optical swaths are judged at closest approach. Side-looking SAR is judged broadside, inside the published incidence range. Steered satellites are kept for the whole interval their published off-nadir, incidence, and squint limits hold. RF passes are a line of sight above the horizon. The score does not invent a tasking priority.

## Exports

`passplan find -o plan.json` writes the plan. `passplan export` reads it.

| `--format` | What you get |
| --- | --- |
| `geojson` | footprint polygons and the score fields |
| `csv` | one row per opportunity |
| `ics` | one calendar event per opportunity |
| `iceye-feasibility` | a body shaped like `POST /tasking/v2/feasibility` |
| `umbra-feasibility` | a body shaped like Umbra's spotlight feasibility request |
| `stapi` | a Sensor Tasking API opportunity request (`geometry`, `datetime`, `filter`) |

The ICEYE shape includes `contractID: REPLACE_ME` because the live API requires the caller's contract and this tool does not have one. Umbra defaults are the published 5 by 5 km, 1 m, 2-look grazing range of 37 to 80 degrees. Nothing is submitted to a vendor.

## MCP

```bash
passplan mcp serve
```

The server speaks MCP on stdio and exposes two tools.

- `opportunities` runs the same search as `find`. Pass TLE or OMM text in the arguments. It does not download anything.
- `explain` returns the score terms and the limits for one opportunity.

## Limits

- Propagation is SGP4. States are rotated from TEME to ECEF with Greenwich mean sidereal time. Polar motion, nutation, and DUT1 are not applied.
- A fresh TLE is good enough to pick a window. After a couple of weeks the same window can be kilometres off. `find` says so when the elements are more than 14 days from the search start.
- Fixed swaths are accepted at closest approach. The reported window is only as long as the target stays inside the published limits, which can be about a second when the squint cap is a fraction of a degree. Steered access uses the published cone. Neither model sees mountains, buildings, or a local horizon mask.
- Tasking priority, exclusive windows, and downlink are invisible. A high score is geometry and, when present, cloud cover. It is not a reservation.
- Catalogue numbers are copied from public spec sheets and can lag the operator. Payload health is not tracked. `status: retired` is skipped unless you pass `--include-retired`.
- The default optical Sun cutoff is 5 degrees elevation. It is a planner default, not a mission requirement. SkySat's published product notes say publication is not guaranteed below about 20 degrees solar elevation or past 45 degrees off nadir. Those passes are still listed, and the Sun term ranks a low Sun down.
- Cloud cover is an Open-Meteo hourly area fraction when you pass `--weather open-meteo`, or whatever series you put in `--weather-file`. Unknown cloud is left out of the score. Open-Meteo data are CC BY 4.0, and the public API is offered for open-source and non-commercial use.
- Search windows are capped at 31 days. The default step is 15 seconds, then the best second is refined.

## Data and licence

The code is Apache-2.0. Orbital elements are public GP data from [CelesTrak](https://celestrak.org/). The Sentinel-1C element set under `tests/fixtures/` was fetched from CelesTrak on 2026-12-17 so the parser can be checked offline. `examples/toronto-gp.json` is the eight-satellite download from the same day used in the table above. Sentinel data are free and open Copernicus data. Landsat data are public domain. Commercial rows store published specifications only, not imagery. Weather data, when requested live, are from [Open-Meteo](https://open-meteo.com/) under CC BY 4.0. `examples/toronto-clouds.json` is the forecast retrieved for the Toronto table.

## Development

```bash
ruff check .
mypy
python -m pytest
passplan --help
python -m build
twine check dist/*
```
