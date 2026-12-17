# Security

## Supported versions

0.1.0 is the first public release. Fixes for a vulnerability ship in a later release.

## Reporting a vulnerability

Use GitHub private vulnerability reporting:

https://github.com/Priahi/passplan/security

Do not open a public issue for a problem that is not yet disclosed.

## What leaves the machine

`fetch-elements` and `find --fetch` send catalog numbers, or one CelesTrak group name, to `https://celestrak.org/`. They do not send the area of interest.

`find --weather open-meteo` sends the area centroid's latitude and longitude, and the search dates, to `https://api.open-meteo.com/`. `--weather-file` stays on disk.

A plan written with `-o` contains the area geometry, the element epoch, the angles, and the score. Treat that file as location data.

passplan does not read API keys. Do not put credentials in a catalogue file or an elements file you commit.

## Dependencies

Runtime dependencies are `sgp4` and `PyYAML`, installed from PyPI. The publish workflow uses PyPI Trusted Publishing for the `v*` tag. It does not store a PyPI token in the repository.
