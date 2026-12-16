# Stockpile Volume Measurement System (`rdc/` Application Package)

Open-source dual-view computer vision application for estimating sand and aggregate stockpile volumes inside rectangular concrete storage bays, powered by Flask, Waitress WSGI, OpenCV, geospatial solar shading compensation, and optional Vision-Language Model (VLM) scene analysis.

> **Prototype Status Notice:** Volume estimates are currently in a **prototype calibration phase** using single/dual oblique camera views over wave-like shed-bay sand piles. Outputs depend on camera geometry, bay dimension calibration, and lighting; validate against laser, total-station, or weighbridge ground truth before using for commercial billing or custody transfer.

## Core Capabilities

- **Dual-View 6-Stage Reconstruction Pipeline** (`cube_reconstruction/surface_pipeline.py`): Separates sand/aggregate from shed trusses, sky, concrete walls, and cast shadows; reconstructs a calibrated `80x80` height grid and `40x40` 3D surface mesh (`surface_mesh`).
- **VLM + Deterministic Semantic CV** (`cube_reconstruction/vlm_analyzer.py`): Supports optional Ollama, Gemini, or OpenAI vision models with a deterministic offline `semantic_cv` fallback and bounded 32-entry LRU caching.
- **Geospatial EXIF & Solar Shading Compensation** (`cube_reconstruction/geospatial_solar.py`): Extracts GPS coordinates, timestamps, and focal lengths from EXIF metadata (`POST /extract_metadata`), computes solar ephemeris, and applies directional shape-from-shading (SfS) slope compensation.
- **Interactive Calibration & `<10 ms` Re-calibration**: Supports 4-corner Top View perspective rectification (`homography_corners_top`), 2-point Front View retaining-wall height reference (`wall_ref_points_front`), bay dimension mode vs manual scale factor, and instant cached re-calibration via `POST /recalibrate`.
- **Interactive 3D Canvas & Lazy 3D PNG Render**: Offline HTML5 `<canvas>` 3D mesh viewer (`InteractiveMeshViewer`) with drag rotation, zoom, and view presets, plus on-demand Matplotlib 3D hillshaded PNG rendering (`POST /render_3d_png`).
- **Portable Persistence (`cube_reconstruction/db_store.py`)**: Uses local SQLite (`db.sqlite3`) by default or Amazon DynamoDB when `APP_DYNAMODB_TABLE` is set, storing Bay Presets (`/api/bay_presets`) and Measurement History (`/api/history`, `/api/history/export`).
- **Serverless & Local Ready**: Runs locally via Waitress WSGI (`http://localhost:5000`) or inside an Arm64 Docker container (`Dockerfile`) with AWS Lambda Web Adapter (`/healthz` readiness probe).

## Quickstart (Local)

From this `rdc/` directory (using the repository's `.venv-313` virtual environment):

```bat
run.bat
```

Or run manually from `rdc/`:

```bash
..\.venv-313\Scripts\activate
python app.py
```

Open **http://localhost:5000** in your browser.

## Documentation

- [Installation Guide](docs/installation.md)
- [Technical Architecture](docs/technical.md)
- [User Guide](docs/user_guide.md)
- [Phases & Engineering Architecture](../docs/PHASES_AND_ARCHITECTURE.md)
- [Project Root README](../README.md)

## License

MIT License — see [LICENSE](../LICENSE).
