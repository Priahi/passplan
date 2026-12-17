"""The committed Toronto snapshot keeps producing the README table."""

from pathlib import Path

from passplan.cli import main

ROOT = Path(__file__).resolve().parents[1]

TABLE = """\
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
"""


def test_toronto_snapshot_matches_the_readme(capsys):
    code = main(
        [
            "find",
            "--aoi",
            str(ROOT / "examples" / "toronto.geojson"),
            "--from",
            "2026-12-18",
            "--to",
            "2026-12-25",
            "--elements",
            str(ROOT / "examples" / "toronto-gp.json"),
            "--sensors",
            "optical,sar",
            "--weather-file",
            str(ROOT / "examples" / "toronto-clouds.json"),
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert captured.out == TABLE
    assert "Open-Meteo.com" in captured.err
    assert "iceye" in captured.err
