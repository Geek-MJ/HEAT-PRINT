# Demo data: what it is and who to credit

This folder is a stored copy of real data, so the app runs without an account or a key. It is not live. The observation date is 24 December 2026 (UTC), retrieved on 25 December 2026. `files.json` lists every file with its SHA-256.

| Data here | Source | Terms | What was changed |
|---|---|---|---|
| Heat readings inside each case file, and the next-day check in `outcomes.json` | NASA FIRMS, VIIRS 375 m near real time (NOAA-20, NOAA-21, Suomi NPP) | Open. NASA asks users to acknowledge it | Grouped into 1 km cells, then daily medians |
| `*/s2_*.webp` | Copernicus Sentinel-2 L2A | Free reuse with notice | Cropped, contrast stretched, compressed |
| `*/s5p_*.png` | Copernicus Sentinel-5P L2 | Free reuse with notice | Cropped, quality filtered, coloured |
| `processed/app_cache/cams.json` | Copernicus Atmosphere Monitoring Service forecast | Free reuse with notice | Regional subset |
| `processed/map_industrial_fields.geojson` and nearest fields | Global Energy Monitor, Global Oil and Gas Extraction Tracker, March 2026 release | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Seven columns kept, rows without coordinates removed |
| Nearest flare record in each case file | World Bank Global Flaring and Methane Reduction Partnership | No explicit licence on the page. Single records quoted with credit | Nearest record per place only, with distances computed from it |
| `processed/app_cache/ink.zip` | AWS Terrain Tiles (SRTM, GMTED2010, ETOPO1 and others, see the [full list](https://github.com/tilezen/joerd/blob/master/docs/attribution.md)) | Attribution | Redrawn as ink shading |

Required notices:

- We acknowledge the use of data from NASA's Fire Information for Resource Management System (FIRMS), part of NASA's Earth Science Data and Information System (ESDIS).
- Contains modified Copernicus Sentinel data 2026.
- Contains modified Copernicus Atmosphere Monitoring Service information 2026. Neither the European Commission nor ECMWF is responsible for any use that may be made of the Copernicus information or data it contains.
- Global Oil and Gas Extraction Tracker, Global Energy Monitor, March 2026 release.

**Not included.** The World Bank's full per-flare file has no explicit licence on its download page. `scripts/fetch_flare_layer.py` downloads it from the World Bank instead. Raw NASA files, raw Copernicus arrays and model weights are also left out.
