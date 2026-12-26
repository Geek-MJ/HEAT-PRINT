# Data sources and usage terms

The first table records early access checks. See [snapshot credits](../demo/ATTRIBUTION.md) for the data included in the running demo.

| Source | Purpose | Status |
|---|---|---|
| [World Bank](https://www.worldbank.org/en/programs/gasflaringreduction/global-flaring-data) | Annual individual flare estimates 2012–2025 | Full XLSX downloaded and ZIP integrity verified |
| [Copernicus STAC](https://stac.dataspace.copernicus.eu/v1/) | Sentinel-2 L2A scene discovery | Recent and historical catalog JSON retrieved; imagery bytes not downloaded |
| [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/api/area/) | Current and historical thermal detections | MAP_KEY verified locally; 138 recent records, 1,107 December 2024 archive rows excluding overlapping sample; 39 date-specific sample rows overlap archive |
| [GEM GOGET](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker) | Oil/gas fields, operators, locations | Download pending |
| [Copernicus Sentinel-5P](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S5PL2.html) | Atmospheric CH4, NO2 and other gases | CH4 and NO2 OData catalog tested; product metadata only, gas rasters pending |
| [CAMS](https://ads.atmosphere.copernicus.eu/datasets/cams-global-atmospheric-composition-forecasts) | Regional atmospheric forecast | Access test pending |

Pilot bounding box west,south,east,north = -104,31,-102,33 (limited Permian region). No global or facility-level coverage claim. Historical imagery catalog search 2024-12-17 through 2024-12-24; recent search 2026-12-17 through 2026-12-24.

## Remaining credentials and acquisition
- GEM GOGET: use the official download form, preserve the original Excel file in data/raw/gem/ and review terms before redistribution. Field centroids are not exact facility coordinates.
- Copernicus: create Sentinel Hub OAuth client and store CDSE_CLIENT_ID and CDSE_CLIENT_SECRET locally. Request actual Sentinel-2 visible/SWIR and Sentinel-5P CH4/NO2 outputs, with acquisition dates and product quality filters. Catalog metadata is not imagery or gas concentration data.
- CAMS: create ADS token and accept forecast dataset terms; store CAMS_ADS_TOKEN locally. Request recent regional forecast, small set of variables and lead times, preserve model initialization and forecast validity time.
- Run python3 scripts/configure_data_access.py to enter secrets without echoing or replacing the existing NASA key.
- Resume historical NASA batches with python3 scripts/fetch_firms_archive.py --start 2025-01-01 --end 2025-12-31. Each query is bounded to the pilot region; lack of detections does not imply absence of flaring.
- Refresh checksums and row counts with python3 scripts/refresh_data_manifest.py.

2025 pilot archive validation: all 73 five-day-or-shorter batches completed for NOAA-20 and NOAA-21, 146 files, 19052 raw detection rows, 19052 unique detection keys, detections on 350 distinct dates; absence of detections does not prove absence of activity.

Copernicus OAuth and Process API verified; 10 rasters downloaded and opened with Rasterio, including 2 Sentinel-2 crops and 8 Sentinel-5P rasters (CH4/NO2/CO/SO2, recent and historical). Masks validated; recent CH4 has only 141/2304 valid output pixels. GEM March 2026 workbook imported and validated: 7673 field records, 7055 records with in-range coordinates. CAMS token/forecast still pending.

CAMS ADS confirmed: API successfully retrieved a bounded five-day forecast for 2026-12-24 00Z, with 4 total-column gas variables and 10 m wind components. NetCDF validated via scripts/validate_cams.py; see reports/cams-forecast-validation.json. Forecast data are model outputs, not direct observations or facility emissions.

## Licences and redistribution (checked 25 December 2026)

This is the team's reading of the public terms, not legal advice.

| Source | Terms | In `demo/`? |
|---|---|---|
| NASA FIRMS | Open data, acknowledgement requested | Yes, as cell values inside case files |
| Copernicus Sentinel-2 and 5P | Free reuse, "Contains modified Copernicus Sentinel data 2026" | Yes, cropped previews |
| CAMS | Free reuse with the Copernicus Atmosphere notice and disclaimer | Yes, a small regional subset |
| GEM extraction tracker, March 2026 | CC BY 4.0 | Yes, seven columns |
| World Bank per-flare workbook | No explicit licence on its page | The workbook: **no**, `scripts/fetch_flare_layer.py` downloads it. Each case does quote its nearest record and the distance to it |
| EOxCloudless 2025 | Non-commercial use with attribution, remote tiles | No, loaded only when Satellite is switched on |
| Natural Earth, including the country outlines that give each location its country | Public domain | Yes |
| AWS Terrain Tiles | Attribution | Yes, as redrawn shading |

A commercial version would need a different satellite background.
