# Installation Guide

This guide covers setting up and running the **Stockpile Volume Measurement System** locally (Windows/Linux/macOS) and in Docker for serverless deployment.

## Prerequisites

- **Python 3.10+** (Python **3.13** recommended; verified with Python 3.13.12)
- **Git**
- **Docker** (optional, for Arm64 container builds matching `rdc/Dockerfile`)

## 1. Clone the Repository

```bash
git clone https://github.com/RADson2005official/RDCconPROJ.git
cd RDCconPROJ
```

## 2. Local Python Setup

### Windows Quick Setup

From the `rdc/` directory, run:

```bat
setup.bat
```

This creates/reuses `..\.venv-313`, installs dependencies from `requirements-prod.txt` (falling back to `requirements.txt`), and creates local `data/` and `media/` folders.

### Manual Setup (Windows / Linux / macOS)

From the repository root:

```bash
python -m venv .venv-313
```

Activate the virtual environment:

- **Windows (cmd / PowerShell):**
  ```bat
  .venv-313\Scripts\activate
  ```
- **Linux / macOS:**
  ```bash
  source .venv-313/bin/activate
  ```

Install the lean production dependencies (no PyTorch required):

```bash
pip install --upgrade pip
pip install -r rdc/requirements-prod.txt
```

> **Note:** `ImageProcessor(enable_dl=False)` uses OpenCV routines by default and does not require `torch` or `torchvision`. Only install heavy ML libraries if you explicitly plan to experiment with optional `enable_dl=True` scripts.

## 3. Run the Web Application

From `rdc/`:

```bash
python app.py
```

On Windows, you can also run `rdc\run.bat`. The Waitress WSGI server starts on `http://0.0.0.0:5000` (configurable via `PORT`). Open **http://localhost:5000** in your browser.

Verify server readiness:

```bash
curl http://localhost:5000/healthz
```

Expected response in local mode:

```json
{"status": "ok", "storage": "sqlite"}
```

## 4. Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | `5000` | HTTP port bound by Waitress WSGI / Flask |
| `APP_DYNAMODB_TABLE` | unset (uses local `rdc/db.sqlite3`) | Amazon DynamoDB table name for presets & history |
| `AWS_REGION` / `AWS_DEFAULT_REGION` | SDK default | AWS region for DynamoDB client when `APP_DYNAMODB_TABLE` is set |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | unset | Optional Gemini Vision key when `vlmProvider` is `gemini` or `auto` |
| `OPENAI_API_KEY` | unset | Optional OpenAI Vision key when `vlmProvider` is `openai` or `auto` |

## 5. Docker Container Build (Local / AWS Lambda)

`rdc/Dockerfile` builds a lean Arm64-compatible Python 3.13 container using AWS Lambda Web Adapter (`aws-lambda-adapter:0.9.1`) and Waitress:

```bash
cd rdc
docker build -t stockpile-volume-system .
docker run -p 5000:5000 stockpile-volume-system
```

For full AWS infrastructure and GitHub Actions OIDC setup, see [Phases & Architecture](../docs/PHASES_AND_ARCHITECTURE.md).

## Troubleshooting

- **Missing virtual environment in `run.bat`:** Ensure `.venv-313` exists at the repository root (`python -m venv .venv-313`) and install `rdc/requirements-prod.txt`.
- **Headless OpenCV errors in Linux containers:** Production builds use `opencv-python-headless` with `libglib2.0-0` and `libgomp1` (already configured in `rdc/Dockerfile`) and Matplotlib's `Agg` backend.
- **Large image upload payloads (> 6 MB):** The web UI automatically extracts EXIF metadata from the original file first, then resizes images client-side (`maxDim = 1600`, JPEG quality `0.88`) before upload.
