# Technical Documentation

## System Architecture

The application under `rdc/` separates HTTP routing, persistence, and browser rendering from the computer-vision and 3D reconstruction modules in `rdc/cube_reconstruction/`:

```
Browser UI (rdc/templates/index.html, rdc/static/app.js, rdc/static/style.css)
  |-- 1) POST /extract_metadata (original File bytes -> EXIF GPS, timestamp, focal length)
  |-- 2) Client-side resize (<= 1600px JPEG) -> POST /process_uploaded_images
  |-- 3) Instant <10 ms recalibration -> POST /recalibrate
  |-- 4) On-demand 3D plot -> POST /render_3d_png
  |-- 5) Bay presets & history -> /api/bay_presets, /api/history, /api/history/export
  v
Flask + Waitress WSGI (rdc/app.py, GET /healthz)
  |-- cube_reconstruction/surface_pipeline.py   (6-stage reconstruction, homography, cache)
  |-- cube_reconstruction/vlm_analyzer.py       (VLM / semantic_cv class segmentation + LRU cache)
  |-- cube_reconstruction/geospatial_solar.py   (EXIF extraction, solar ephemeris, SfS cue)
  |-- cube_reconstruction/image_processor.py    (OpenCV-first processor; torch-free by default)
  |-- cube_reconstruction/db_store.py           (SQLite db.sqlite3 or DynamoDB APP_DYNAMODB_TABLE)
```

## Core Modules (`rdc/cube_reconstruction/`)

### 1. `surface_pipeline.py` (6-Stage Wave-Surface Reconstruction)
Main entry points:
- `process_pile_with_layers(top_img, front_img, scale_factor=0.01, calibration=None, geospatial=None, vlm_config=None, homography_corners_top=None, wall_ref_points_front=None, render_3d_png=False)`
- `recalibrate_cached_surface(cache_key, calibration=None, scale_factor=0.01)`
- `render_surface_3d_png(cache_key=None, surface_mesh=None, calibration_metrics=None, volume=None)`

The 6 pipeline preview stages (returned as resized `<= 520px` WebP/JPEG data URIs for compact payloads):
1. **Stage 1: Original** — Input Top and Front views.
2. **Stage 2: VLM / Semantic Class Map** — Classifies `sand_aggregate`, `cast_shadow`, `concrete_wall_floor`, and `shed_roof_truss`.
3. **Stage 3: Solar-Aware Shadow & Shed Compensation** — Suppresses sky, yellow trusses, corrugated walls, and beam shadows via bilateral Retinex normalization and CLAHE.
4. **Stage 4: Wave-Ridge & Sun-Slope Gradient** — Extracts multi-scale sand wave ridges and sun-directional shape-from-shading elevation deltas.
5. **Stage 5: Calibrated Bay & Crest Overlay** — Displays the fitted rectangular bay footprint, Top View homography warp (if set), Front View crest curve `z(x)`, and wall height reference.
6. **Stage 6: 2D Wave Elevation Heatmap** — Top-down calibrated elevation map in meters.

Reconstruction outputs an `80x80` internal height grid `Z(X, Y)` (enforcing `Z = 0` outside the bay walls), integrated metric volume (`m^3`), a `40x40` downsampled `surface_mesh` (`{x, y, z}`), and `calibration_metrics`. Intermediate normalized surface states are held in a bounded 16-entry LRU cache (`_SURFACE_CACHE`) keyed by image hashes, geospatial/VLM config, and calibration geometry so `recalibrate_cached_surface` runs in `< 10 ms` without re-running CV or VLM calls.

### 2. `vlm_analyzer.py` (Semantic Scene Understanding)
- `analyze_scene_with_vlm(top_img, front_img, solar_ctx=None, provider="auto", model=None, api_key=None)`
- Supports `ollama` (local vision model), `gemini`, `openai`, and deterministic `semantic_cv` fallback using HSV/LAB chromaticity, granular texture variance, and solar shadow geometry.
- Uses a bounded 32-entry in-memory LRU cache (`OrderedDict`) to avoid redundant VLM requests. API keys are never persisted or echoed back in API responses.

### 3. `geospatial_solar.py` (EXIF & Solar Ephemeris)
- `extract_image_metadata(image_bytes)` reads EXIF GPS lat/lon, altitude, `DateTimeOriginal`, orientation, camera model, and focal length using `PIL.ExifTags`.
- `compute_solar_context(latitude, longitude, timestamp_iso, bay_azimuth_deg=0.0)` calculates solar declination, hour angle, elevation, compass azimuth, 2D sun/shadow vectors relative to the bay, and lighting classification (`harsh_direct_sun`, `moderate_angled_sun`, `low_angle_long_shadows`, `diffuse_or_night`).
- `estimate_shading_height_delta(l_chan, pile_mask, solar_ctx)` produces a zero-mean directional Fourier shape-from-shading height cue along the sun-to-shadow vector.

### 4. `image_processor.py` (Lean OpenCV-First Processor)
- `ImageProcessor(enable_dl=False)` uses OpenCV CLAHE, Canny edge detection, and Shi-Tomasi corner tracking without importing `torch` or calling `torch.hub.load` at startup.
- PyTorch is imported lazily inside `initialize_dl_model()` only if `enable_dl=True` is explicitly requested.

### 5. `db_store.py` (Dual-Backend Persistence)
- Automatically selects **Amazon DynamoDB** when `APP_DYNAMODB_TABLE` is set, or **local SQLite** (`rdc/db.sqlite3`) otherwise.
- Skips SQLite initialization when `APP_DYNAMODB_TABLE` is active (essential for read-only `/var/task` in AWS Lambda containers).
- Single-table DynamoDB schema (`PK` string, `SK` string):
  - Bay Presets: `PK = "PRESET"`, `SK = "NAME#<name>"`
  - Measurement History: `PK = "HISTORY"`, `SK = "TS#<timestamp_iso>#<id>"`

## HTTP API Reference (`rdc/app.py`)

| Method & Path | Purpose |
| --- | --- |
| `GET /healthz` | Readiness probe returning `{"status": "ok", "storage": "sqlite" \| "dynamodb"}` |
| `GET /` | Main web UI (`templates/index.html`) |
| `POST /extract_metadata` | Extract EXIF GPS, timestamp, focal length, and image dimensions |
| `POST /process_uploaded_images` | Run 6-stage pipeline on uploaded `topImageFile` & `frontImageFile` |
| `POST /recalibrate` | Recompute volume, mesh, and metrics in `< 10 ms` from `cache_key` |
| `POST /render_3d_png` | Lazily render Matplotlib 3D hillshaded surface PNG (`cache_key` or `surface_mesh`) |
| `POST /load_images`, `POST /process_pair`, `POST /process_all`, `GET /serve_image` | Batch directory pairing and processing scoped under `rdc/data/` |
| `GET / POST / DELETE /api/bay_presets` | CRUD for saved bay dimension & calibration presets |
| `GET / POST / DELETE /api/history` | CRUD for saved measurement records |
| `GET /api/history/export?format=csv\|json` | Download history as `stockpile_measurements.csv` or `stockpile_measurements.json` |

## Runtime & Deployment

- **Local WSGI**: Waitress (`threads=8`) listening on `0.0.0.0:${PORT:-5000}`.
- **Lambda Container**: `public.ecr.aws/docker/library/python:3.13-slim` + `aws-lambda-adapter:0.9.1`, `MPLCONFIGDIR=/tmp/matplotlib`, `HOME=/tmp`, `AWS_LWA_READINESS_CHECK_PATH=/healthz`.
