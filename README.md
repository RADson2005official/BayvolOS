# Stockpile Volume Measurement System

An open-source computer vision web application for estimating sand and aggregate stockpile volumes inside rectangular concrete storage bays from dual-view (Top + Front) photographs.

> [!IMPORTANT]
> **Prototype Status Notice:** Volume calculation is currently in a **prototype calibration phase**. The pipeline reconstructs a 3D wave-like surface from single/dual oblique 2D camera views inside shaded storage bays (`Z(X, Y)` calibrated against bay dimensions or a retaining-wall reference). Accuracy depends on camera angle, visible bay boundaries, lighting/shadows, and surface concavity. Always validate estimates against laser scan, total-station survey, or weighbridge ground truth before using them for financial or operational billing.

---

## Features

- **6-Stage Visual Reconstruction Pipeline** (`rdc/cube_reconstruction/surface_pipeline.py`):
  1. Original Top & Front views
  2. VLM / Semantic Class Map (`sand_aggregate`, `cast_shadow`, `concrete_wall_floor`, `shed_roof_truss`)
  3. Solar-Aware Shadow & Shed Compensation (suppresses sky, yellow trusses, corrugated walls, and hard beam shadows)
  4. Wave-Ridge & Sun-Slope Gradient extraction
  5. Calibrated Rectangular Bay & Front Crest Overlay
  6. 2D Wave Elevation Heatmap
- **VLM + Offline Semantic CV Fallback** (`rdc/cube_reconstruction/vlm_analyzer.py`): Supports Gemini Vision, OpenAI Vision, and local Ollama Vision, with a deterministic zero-API-key `semantic_cv` fallback and a bounded 32-entry LRU cache.
- **Geospatial EXIF & Solar Shading Compensation** (`rdc/cube_reconstruction/geospatial_solar.py`): Reads EXIF GPS latitude/longitude, capture timestamp, and focal length (`POST /extract_metadata`), computes solar ephemeris, and applies directional Fourier shape-from-shading (SfS) slope cues.
- **Interactive Bay Calibration & `<10 ms` Re-calibration**:
  - 4-corner Top View perspective rectification (`homography_corners_top`)
  - 2-point Front View retaining-wall height reference (`wall_ref_points_front`)
  - Bay Dimensions mode (`bayWidth`, `bayLength`, `wallHeight`) or Manual Scale Factor (`m/px`)
  - Instant cached re-calibration (`POST /recalibrate`) without re-running CV or VLM inference
- **Offline Interactive 3D Canvas & Lazy 3D PNG**: Interactive HTML5 `<canvas>` 3D mesh viewer (`40x40` `surface_mesh`, drag-to-rotate, zoom, view presets) plus on-demand Matplotlib hillshaded 3D PNG rendering (`POST /render_3d_png`).
- **EXIF-Preserving Client-Side Resize**: Browser extracts EXIF GPS/time from original files first, then resizes oversized uploads (`<= 1600 px` JPEG) before `POST /process_uploaded_images` so payloads stay well below AWS Lambda's 6 MB limit.
- **Dual-Backend Persistence (`rdc/cube_reconstruction/db_store.py`)**: Local SQLite (`rdc/db.sqlite3`) by default or Amazon DynamoDB single-table storage (`APP_DYNAMODB_TABLE`) in serverless AWS deployments, supporting Bay Presets (`/api/bay_presets`) and Measurement History (`/api/history`, CSV/JSON export at `/api/history/export`).
- **Lean `torch`-Free Runtime**: `ImageProcessor(enable_dl=False)` uses OpenCV routines with zero PyTorch dependency (`rdc/requirements-prod.txt`), enabling fast container startup and AWS Lambda Arm64 deployment.

---

## Repository Structure

```text
.
├── .github/workflows/          # GitHub Actions OIDC CI/CD deployment to AWS (deploy-aws.yml)
├── docs/
│   └── PHASES_AND_ARCHITECTURE.md  # High-guidance engineering phases, trade-offs, and roadmap
├── rdc/                        # Core Flask + Waitress web app & CV engine
│   ├── app.py                  # Flask API, Waitress WSGI entrypoint, /healthz readiness check
│   ├── Dockerfile              # Arm64 Python 3.13-slim + AWS Lambda Web Adapter container
│   ├── requirements-prod.txt   # Lean production dependencies (no torch/torchvision)
│   ├── .dockerignore           # Excludes local DBs, sample media, GUI scripts, and caches
│   ├── cube_reconstruction/    # Core CV, VLM, solar SfS, calibration, and DB modules
│   ├── static/                 # Frontend JS (app.js) & offline CSS (style.css)
│   ├── templates/              # Web UI HTML (index.html)
│   ├── docs/                   # Component installation, technical, and user guides
│   ├── data/                   # Sample input images and local batch directories
│   ├── run.bat                 # Windows launcher (activates ../.venv-313, runs app.py)
│   └── setup.bat               # Windows local environment setup helper
├── LICENSE                     # MIT License
└── README.md                   # This file
```

---

## Local Quickstart

### Prerequisites

- Python **3.10+** (Python **3.13** recommended)
- Git

### 1. Clone and Set Up `.venv-313`

```bash
git clone https://github.com/RADson2005official/RDCconPROJ.git
cd RDCconPROJ

python -m venv .venv-313
```

Activate the virtual environment and install lean production dependencies:

- **Windows:**
  ```bat
  .venv-313\Scripts\activate
  pip install -r rdc\requirements-prod.txt
  ```
- **Linux / macOS:**
  ```bash
  source .venv-313/bin/activate
  pip install -r rdc/requirements-prod.txt
  ```

### 2. Start the Local Server

From `rdc/`:

```bat
run.bat
```

Or cross-platform:

```bash
cd rdc
python app.py
```

The Waitress WSGI server starts on **http://localhost:5000** (readiness endpoint: `GET /healthz` returning `{"status": "ok", "storage": "sqlite"}`).

---

## Docker & AWS Serverless Option 1 Quickstart

The `rdc/Dockerfile` packages the Flask + Waitress server for **Arm64** using `public.ecr.aws/docker/library/python:3.13-slim` and `aws-lambda-adapter:0.9.1`:

```bash
cd rdc
docker build -t stockpile-volume-system .
docker run -p 5000:5000 stockpile-volume-system
```

### AWS Option 1 Serverless Architecture

- **Compute**: AWS Lambda (`stockpile-volume-system`, container image, `arm64`, `3008 MB` RAM, `60 s` timeout) + Lambda Function URL.
- **Registry**: Amazon ECR (`stockpile-volume-system`) with lifecycle policy retaining the latest 5 images.
- **Persistence**: Amazon DynamoDB (`stockpile-volume-system-data`, on-demand `PAY_PER_REQUEST`, single-table `PK`/`SK`), configured via `APP_DYNAMODB_TABLE=stockpile-volume-system-data`.
- **CI/CD**: GitHub Actions using OIDC (`https://token.actions.githubusercontent.com`) scoped strictly to `repo:RADson2005official/RDCconPROJ:ref:refs/heads/main` (`stockpile-volume-github-deploy-role`), building and deploying from `context: ./rdc` with idempotent Lambda creation/update and Function URL bootstrap on push to `main` or `workflow_dispatch`.

See **[docs/PHASES_AND_ARCHITECTURE.md](docs/PHASES_AND_ARCHITECTURE.md)** for full architectural diagrams, IAM least-privilege design, trade-off analysis, and the Phase 4+ roadmap.

---

## Documentation Index

- **[Phases & Engineering Architecture Guide](docs/PHASES_AND_ARCHITECTURE.md)** — Detailed evolution from Phase 1 to Phase 4+, design trade-offs, and production roadmap
- **[Application Installation Guide](rdc/docs/installation.md)** — Environment setup, env vars, and troubleshooting
- **[Technical Reference](rdc/docs/technical.md)** — Module breakdown, HTTP API reference, and DynamoDB schema
- **[User Guide](rdc/docs/user_guide.md)** — Step-by-step measurement, calibration, and export workflow

---

## License

Released under the **MIT License**. See [LICENSE](LICENSE).
