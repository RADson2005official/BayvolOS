# Phases & Engineering Architecture Guide

This document provides a detailed, phase-by-phase engineering record of the **Stockpile Volume Measurement System** (`https://github.com/RADson2005official/RDCconPROJ.git`) so contributors can understand how the algorithms, web application, and cloud architecture evolved—and why key design trade-offs were made.

---

## Prototype Status & Accuracy Envelope

> [!WARNING]
> **Prototype Calibration Phase:** This system estimates volume from single/dual oblique 2D photographs (Top + Front views) of wave-like sand and aggregate piles stored in rectangular bays under shed or outdoor lighting. Because 2D monocular/dual-view photos cannot directly observe occluded rear slopes or interior concavities without active depth sensing, volumes are calibrated reconstructions rather than certified metrological measurements.

Key assumptions in the current prototype:
1. **Rectangular Bay Footprint**: Sand/aggregate sits inside a rectangular bay (`bay_width_m x bay_length_m`) with `Z = 0` enforced outside the bay boundaries.
2. **Crest & Ridge Continuity**: Front-view upper crest profile `z(x)` anchors height scaling across the bay width, while top-view texture/ridge and solar-shading cues modulate interior waves and mounds.
3. **Metric Anchoring**: Accuracy improves substantially when real-world bay width, bay length, and retaining-wall height (`wall_height_m`), 4-corner Top View homography, and 2-point Front View wall references are supplied.

---

## Phase-by-Phase Evolution

```
Phase 1: Foundation                  Phase 2: Accuracy & Speed               Phase 3: Open-Source & Serverless AWS       Phase 4+: Production Metrology
- Dual-view Top + Front CV           - VLM Semantic Masking + LRU Cache      - Remove company refs & legacy stubs         - Laser / total-station / weighbridge ground truth
- Contour + basic 3D wireframe       - EXIF GPS + Solar Ephemeris + SfS      - Torch-free ImageProcessor (enable_dl=False)  - Fixed fiducials / AprilTags + intrinsic calib
- Legacy Django/Tkinter -> Flask     - Fix 35.95m spire via metric bay cal   - Client-side <=1600px JPEG (EXIF-first)      - Stereo / LiDAR / depth sensor fusion
- Matplotlib 3D preview              - 4-pt Homography + 2-pt Wall Ref       - Arm64 Docker + Lambda Web Adapter          - Cognito/IAM auth on Function URL
                                     - <10ms recalibration + WebP previews   - DynamoDB single-table + GitHub OIDC CI/CD  - S3 pre-signed URLs + async batch workers
                                     - HTML5 3D <canvas> + SQLite history
```

---

## Phase 1: Foundation (Dual-View Reconstruction & Flask Migration)

### Goals & Implementation
- Established dual-view geometry pairing a **Top View** (bay footprint) with a **Front View** (elevation crest profile).
- Replaced early Django scaffolding and desktop Tkinter wrappers (`gui_app.py`) with a unified **Flask** backend (`rdc/app.py`) serving HTML/JS/CSS locally with zero external CDN dependencies.
- Added multi-stage visual diagnostics and Matplotlib 3D rendering (`surface_pipeline.py`) so operators can inspect intermediate masks rather than trusting a black-box number.

### Limitations Discovered in Phase 1
- **Raw pixel multiplication bug**: Multiplying high-resolution Front View pixel heights (`~3595 px` on 4000 px smartphone images) directly by a default Top View `scale_factor=0.01` produced physically impossible spires (e.g., `Z max = 35.95 m` in a `12.64 m x 9.48 m` bay).
- **Shed clutter & hard shadows**: Corrugated metal shed walls, yellow roof trusses, bright sky regions, and diagonal beam shadows distorted naive contour segmentation.
- **Slow eager renders**: Generating full PNGs for every intermediate stage plus Matplotlib 3D plots on every request made tuning bay dimensions sluggish.

---

## Phase 2: Accuracy, Calibration & Performance Upgrades

Phase 2 addressed every Phase 1 bottleneck across CV, geospatial physics, backend caching, and frontend interactivity:

### 1. Semantic Scene Separation (`rdc/cube_reconstruction/vlm_analyzer.py`)
- Classifies Top and Front images into 4 semantic classes: `sand_aggregate`, `cast_shadow`, `concrete_wall_floor`, and `shed_roof_truss`.
- Supports live Vision-Language Models (`gemini`, `openai`, local `ollama`) **and** a deterministic offline `semantic_cv` fallback combining HSV/LAB chromaticity, granular texture variance, yellow truss detection, and solar cues.
- Uses a bounded 32-entry in-memory LRU cache (`OrderedDict`) so repeated calibration tweaks reuse VLM segmentation without extra API latency or cost.

### 2. Geospatial EXIF & Solar Shape-from-Shading (`rdc/cube_reconstruction/geospatial_solar.py`)
- `extract_image_metadata(image_bytes)` parses EXIF GPS latitude/longitude, altitude, capture timestamp (`DateTimeOriginal`), focal length, and orientation via `PIL.ExifTags`.
- `compute_solar_context(...)` computes solar declination, hour angle, solar elevation, compass azimuth, and 2D sun/shadow vectors relative to `bay_azimuth_deg`.
- `estimate_shading_height_delta(...)` applies padded 2D Fourier directional shape-from-shading (SfS) along the sun-to-shadow axis so sunlit vs shadowed sand slopes inform wave-ridge height instead of creating false pits.

### 3. Metric Calibration, Perspective Rectification & Spire Fix (`rdc/cube_reconstruction/surface_pipeline.py`)
- **Spire Fix**: Anchors Front View vertical scaling to `bay_width_m / front_bay_width_px`, constrains height against `wall_height_m` (when provided) and angle-of-repose bounds, and produces physically realistic `~1 m – 4 m` sand pile heights.
- **4-Corner Top View Homography (`homography_corners_top`)**: Operators click the 4 corners of an obliquely photographed bay floor; OpenCV (`cv2.getPerspectiveTransform` + `cv2.warpPerspective`) rectifies the bay into a top-down metric rectangle before surface reconstruction.
- **2-Point Front View Wall Reference (`wall_ref_points_front`)**: Operators click the bottom and top of a visible retaining wall of known `wall_height_m` to lock `front_px_to_m_wall`.

### 4. Sub-10 ms Cached Re-calibration & Payload Shrinkage
- `process_pile_with_layers(..., render_3d_png=False)` stores normalized height grids and masks in a bounded 16-entry LRU cache (`_SURFACE_CACHE`) and returns `cache_key`.
- `recalibrate_cached_surface(cache_key, calibration)` recomputes `volume`, `surface_mesh` (`40x40`), and `calibration_metrics` in **under 10 ms** without re-running CV, VLM, or Matplotlib.
- Stage preview images are downscaled to `<= 520 px` and encoded as **WebP** (JPEG fallback) via `_encode_preview_data_uri`, shrinking JSON responses 5–10× compared to full-resolution PNGs.
- Matplotlib 3D PNG rendering moved behind lazy `POST /render_3d_png` (`render_surface_3d_png`), while the UI defaults to an offline HTML5 `<canvas>` 3D mesh viewer (`InteractiveMeshViewer`).

### 5. Persistent Bay Presets & Measurement History (`rdc/cube_reconstruction/db_store.py`)
- Added `bay_presets` and `measurement_history` CRUD endpoints (`/api/bay_presets`, `/api/history`, `/api/history/export?format=csv|json`), plus batch yard directory pairing (`/load_images`, `/process_pair`, `/process_all`).
- Replaced Flask's `debug=True` development server with **Waitress WSGI** (`threads=8`).

---

## Phase 3: Open-Source Hygiene & Serverless AWS Option 1 Architecture

Phase 3 prepared the codebase for public open-source release and zero-idle-cost cloud deployment.

### 1. Open-Source & Runtime Hygiene
- Removed all proprietary company references, obsolete Python 3.11/3.12 virtual environments, Django `manage.py` stubs, and root reorganization clutter; added MIT `LICENSE` and updated `origin` to `https://github.com/RADson2005official/RDCconPROJ.git`.
- **Torch-Free Runtime (`rdc/cube_reconstruction/image_processor.py`)**: Isolated `import torch` and `torch.hub.load` inside `initialize_dl_model()`, which only runs when `enable_dl=True` (default `False`). Importing `cube_reconstruction` and `app` requires zero PyTorch/TorchVision installation, cutting container image size from multi-GB to a lean OpenCV/NumPy/SciPy/Matplotlib image (`rdc/requirements-prod.txt`).

### 2. Why Option 1 (Arm64 Lambda Container + Lambda Web Adapter + DynamoDB) Was Chosen

| Criterion | Option 1: Arm64 Lambda Container + Web Adapter + DynamoDB (Chosen) | Alternative A: EC2 `t4g.small` + SSM + SQLite/EBS | Alternative B: ECS Fargate + ALB + RDS |
| --- | --- | --- | --- |
| **Idle Cost** | **$0 / month** (pay-per-request; fits AWS Free Tier generously) | ~$12–$15/month always-on compute + EBS | ~$30+/month ALB + Fargate + RDS baseline |
| **App Refactoring** | **Minimal** — AWS Lambda Web Adapter runs existing Flask + Waitress WSGI unmodified on port `5000` (`/healthz`) | Zero app changes, requires OS patching & systemd | Minimal app changes, heavy network/ALB boilerplate |
| **Vendor Lock-in** | **Low** — Standard OCI container (`rdc/Dockerfile`) runs identically on local Docker, EC2, or ECS Fargate later | Low, but couples to host scripts/state | Low, higher fixed baseline cost |
| **Persistence** | **Amazon DynamoDB** (`PAY_PER_REQUEST`, single-table `PK`/`SK`) via `APP_DYNAMODB_TABLE`, zero-config scaling, while local SQLite remains intact | Local `db.sqlite3` on single node (does not scale horizontally) | Managed Postgres (overkill for presets/history) |
| **Security & CI/CD** | **GitHub Actions OIDC** short-lived STS tokens scoped to `repo:RADson2005official/RDCconPROJ:ref:refs/heads/main`; zero static AWS keys | SSH/SSM key management | OIDC possible, larger IAM surface |

### 3. Key Serverless Engineering Patterns Used
1. **EXIF-Before-Resize Client Upload (`rdc/static/app.js`)**:
   - AWS Lambda synchronous Function URL / invocation payloads have a **6 MB** limit. Modern smartphone photos are often 4–12 MB each, and resizing via `<canvas>` strips EXIF metadata.
   - **Solution**: When a user selects images, the browser immediately sends the **original** `File` to `POST /extract_metadata` to preserve GPS coordinates, capture time, and focal length. Before `POST /process_uploaded_images`, `resizeImageForUpload(file, maxDim=1600, quality=0.88)` scales oversized photos to `~250–400 KB` JPEGs in browser memory.
2. **Read-Only Container Filesystem Compatibility (`rdc/app.py`, `rdc/Dockerfile`, `db_store.py`)**:
   - Lambda mounts `/var/task` read-only and allows writes only in `/tmp`.
   - Setting `MPLCONFIGDIR=/tmp/matplotlib` and `HOME=/tmp`, plus skipping SQLite initialization when `APP_DYNAMODB_TABLE` is set, ensures zero filesystem permission errors during cold starts.
3. **Storage & Registry Hygiene**:
   - ECR repository `stockpile-volume-system` enforces a lifecycle policy keeping at most **5 images** to stay within Free Tier registry limits.
   - DynamoDB single-table layout (`stockpile-volume-system-data`):
     - Bay Presets: `PK = "PRESET"`, `SK = "NAME#<name>"`
     - Measurement History: `PK = "HISTORY"`, `SK = "TS#<timestamp_iso>#<id>"`
4. **Function URL Auth Trade-Off (`AuthType=NONE`)**:
   - Prototype deployments expose the Lambda Function URL with `AuthType=NONE` and CORS enabled so field testers can open the web UI directly from any browser without AWS IAM signing.
   - **Production Trade-Off**: Any internet caller can invoke the endpoint (subject to account concurrency/spend limits). Before production rollout, add **Amazon Cognito** authentication or AWS IAM (`AuthType=AWS_IAM` behind CloudFront/API Gateway) plus WAF rate limiting.

---

## Phase 4+: Roadmap to Production Accuracy & Scale

To graduate this system from a **calibrated prototype** to **production-grade industrial metrology**:

1. **Field Ground-Truth Benchmarking**:
   - Collect paired smartphone/CCTV bay images alongside terrestrial LiDAR scans, total-station surveys, or weighbridge-verified truck loads across diverse aggregates (river sand, crushed stone, M-sand, wet vs dry moisture states).
   - Quantify error distributions (`MAPE`, `RMSE`) and tune bay-specific shape/repose priors.
2. **Fixed Camera Extrinsic & Fiducial Calibration**:
   - Paint high-contrast corner fiducials or mount **AprilTags** at known 3D coordinates on concrete bay walls so perspective homography and vertical wall scaling run automatically on every capture without manual clicking.
   - Store camera intrinsic matrices (`fx, fy, cx, cy, distortion`) per fixed CCTV/bay camera profile.
3. **True Depth / Multi-View Stereo / LiDAR Fusion**:
   - Dual-view 2D photos struggle with deep concavities (e.g., loader excavation craters on the far side of a pile). Integrating mobile LiDAR (iPhone/iPad Pro depth maps), stereo camera pairs, or low-cost ToF sensors provides direct `Z(X, Y)` ground truth that can fuse cleanly into the existing `80x80` grid.
4. **Production Security & Async High-Res Batch Ingestion**:
   - Front the Lambda Function URL or API Gateway with **Amazon Cognito** JWT auth and per-site tenant isolation in DynamoDB (`PK = "SITE#<site_id>#HISTORY"`).
   - If high-resolution 4K RAW batches or multi-camera photogrammetry exceed Lambda's 6 MB payload / 60 s sync window, upload images via **S3 pre-signed URLs** and trigger asynchronous **SQS / AWS Step Functions** workers pushing completion events back to the UI.
