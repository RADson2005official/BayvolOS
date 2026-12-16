# User Guide

## Accessing the Application

1. Start the server from `rdc/` using `run.bat` (Windows) or `python app.py` inside `.venv-313`.
2. Open your browser and navigate to **http://localhost:5000** (or your deployed AWS Lambda Function URL).
3. Verify the status banner displays `Status: Application loaded.`

> **Prototype Note:** Calculated volumes are estimates derived from dual-view 2D imagery and calibrated bay geometry. Always verify critical inventory numbers against physical survey or weighbridge references.

## Step-by-Step Measurement Workflow

### 1. Select Top and Front View Images
- **Top View Image**: Overhead or steep oblique view showing the full bay footprint and sand ridges.
- **Front View Image**: Side/front elevation view showing pile height relative to the concrete retaining walls.
- As soon as you select images, the UI automatically calls `POST /extract_metadata` on the **original** image files to read EXIF GPS latitude, longitude, capture timestamp, and focal length.
- When you click **Upload and Process**, the browser automatically downscales oversized photos (`> 1600 px` or `> 2 MB`) to JPEG (`quality=0.88`) to keep uploads fast and safely under AWS Lambda's 6 MB payload limit, while keeping the already-extracted EXIF GPS/time values intact.

### 2. Configure 3D Calibration & Geometry
Choose one of two calibration modes:
- **Bay Dimensions (Recommended)**: Enter real-world **Bay Width X (m)**, **Bay Length Y (m)**, and optional **Wall Height (m)**.
- **Manual Scale Factor (m/px)**: Enter a direct meters-per-pixel factor for top-view scaling.

Optional interactive visual calibration overlays:
- **Calibrate 4 Bay Corners (Top View)**: Click the 4 corners of the concrete bay floor on the Top View canvas to apply a perspective homography warp before surface reconstruction.
- **Calibrate Wall Height (Front View)**: Click 2 points (bottom to top) along a visible concrete retaining wall of known height to lock vertical pixel-to-meter scaling.

### 3. Instant Re-calibration (`< 10 ms`) & Bay Presets
- After processing an image pair once, changing `Bay Width`, `Bay Length`, `Wall Height`, `Scale Factor`, or `Calibration Mode` triggers `POST /recalibrate` (or click **Apply Calibration (Instant)**) to recalculate volume and update the interactive 3D mesh without re-running CV/VLM.
- Use **Saved Bay Preset** (`Save Preset`, dropdown selector, `Delete`) to persist bay dimensions, azimuth, and reference geometry across sessions.

### 4. Geospatial & Solar Lighting
- If EXIF GPS/timestamp were detected, Latitude, Longitude, and Capture Time auto-populate. You can also enter or adjust them manually along with **Bay Compass Bearing (deg)**.
- The **Solar Lighting** summary card displays solar elevation, solar azimuth, relative sun angle, and lighting classification (e.g., `Moderate Angled Sun`), helping explain directional shadow compensation.

### 5. VLM Semantic Scene Analyzer
- Select a provider: `Auto (VLM -> Semantic CV)`, `Semantic CV Only` (100% offline deterministic), `Local Ollama Vision`, `Gemini Vision`, or `OpenAI Vision`.
- Optional model names and API keys can be supplied per session (API keys are never stored in browser storage or persisted server-side).
- Inspect the **VLM Scene Understanding** card to see class coverage (`Sand`, `Shadow`, `Shed/Trusses`, `Walls/Floor`) and reasoning.

### 6. Inspecting the 6-Stage Pipeline & 3D Visualization
- **Processing Pipeline Window**: Step through Stages `01`–`06` in Single-Stage Inspector or All-Layers Pipeline Flow, or click any preview image to open the zoomable lightbox (`stockpile_stage_*.png` download supported).
- **3D Visualization**: Defaults to the offline **Interactive 3D Mesh** (`<canvas>` drag-to-rotate, Shift+drag pan, scroll zoom, `Iso`/`Top`/`Front`/`Side` presets). Click **3D Surface Render** or **Inspect Render** to lazily generate the high-res Matplotlib hillshaded PNG (`stockpile_3d_surface.png`).

### 7. Batch Yard Processing & Measurement History
- Under **Batch Directory Mode**, enter a folder path inside `rdc/data/` (for example `data/input_images`), click **Load Images**, navigate pairs with **Previous** / **Next**, or run **Process Current** / **Process All**.
- Click **Save Results** to record measurements into persistent history (SQLite locally, DynamoDB in AWS), and use **Export CSV** or **Export JSON** to download `stockpile_measurements.csv` or `stockpile_measurements.json`.

## Image Capture Tips

- Capture the entire bay floor and retaining walls clearly in Top View.
- Capture Front View as perpendicular as possible to the bay opening so the upper sand crest and wall top are visible.
- Avoid motion blur and keep GPS + accurate device clock enabled on field phones/cameras when outdoor solar angle compensation is desired.
