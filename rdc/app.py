from flask import Flask, Response, render_template, request, jsonify, send_file
import base64
import io
import math
import os
import re
import sys
import tempfile
from pathlib import Path
import logging
import threading
import time
import cv2

BASE_DIR = Path(__file__).resolve().parent
IS_LAMBDA = bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or os.environ.get("AWS_EXECUTION_ENV"))
READ_ONLY_BASE = IS_LAMBDA or not os.access(BASE_DIR, os.W_OK)
if READ_ONLY_BASE:
    os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "matplotlib"))

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import json

CUBE_DIR = BASE_DIR / "cube_reconstruction"
DB_PATH = BASE_DIR / "db.sqlite3"
if str(CUBE_DIR) not in sys.path:
    sys.path.insert(0, str(CUBE_DIR))

try:
    from image_loader import ImageLoader
    from image_processor import ImageProcessor
    from reconstruction import CubeReconstructor
    from visualization import CubeVisualizer
    MODULES_AVAILABLE = True
except ImportError as e:
    print(f"Core modules not fully available: {e}")
    MODULES_AVAILABLE = False

try:
    from core.enhanced_pipeline import EnhancedPipeline
    ENHANCED_MODULES_AVAILABLE = True and MODULES_AVAILABLE
except ImportError:
    ENHANCED_MODULES_AVAILABLE = False

try:
    import geospatial_solar
    GEOSPATIAL_SOLAR_AVAILABLE = True
except ImportError as e:
    print(f"Geospatial solar module not available: {e}")
    GEOSPATIAL_SOLAR_AVAILABLE = False

try:
    import surface_pipeline
    SURFACE_PIPELINE_AVAILABLE = True
except ImportError as e:
    print(f"Surface pipeline not available: {e}")
    SURFACE_PIPELINE_AVAILABLE = False

try:
    import db_store
    db_store.init_db(DB_PATH)
    DB_STORE_AVAILABLE = True
except Exception as e:
    print(f"Persistence store not available: {e}")
    DB_STORE_AVAILABLE = False


app = Flask(
    __name__,
    static_folder=str(BASE_DIR / "static"),
    template_folder=str(BASE_DIR / "templates"),
)

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')

# --- Configuration ---
if READ_ONLY_BASE:
    RUNTIME_DATA_DIR = Path(tempfile.gettempdir()) / "stockpile_volume_data"
else:
    RUNTIME_DATA_DIR = BASE_DIR / "data"

UPLOAD_FOLDER = str(RUNTIME_DATA_DIR / "input_images")
OUTPUT_FOLDER = str(RUNTIME_DATA_DIR / "output")
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'bmp', 'tiff', 'tif', 'webp'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['OUTPUT_FOLDER'] = OUTPUT_FOLDER

# Ensure writable runtime directories exist (routed to /tmp on read-only Lambda FS)
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['OUTPUT_FOLDER'], exist_ok=True)

# --- Global State ---
_STATE_LOCK = threading.Lock()
image_pairs = []
current_pair_index = -1
results = []
ALLOWED_IMAGE_DIRS = {RUNTIME_DATA_DIR.resolve()}
if (BASE_DIR / "data").exists():
    ALLOWED_IMAGE_DIRS.add((BASE_DIR / "data").resolve())

# --- Helper Functions ---
def allowed_file(filename):
    return bool(filename) and '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _get_form_value(*names):
    """Return the first non-blank string value from request.form for candidate field names."""
    for name in names:
        if name in request.form:
            raw = request.form.get(name)
            if raw is not None and raw.strip() != "":
                return raw.strip()
    return None


def _parse_optional_float(raw_value, field_name, *, positive_only=False, min_val=None, max_val=None):
    """Parse an optional numeric string, returning (value, error_message)."""
    if raw_value is None:
        return None, None
    try:
        val = float(raw_value)
    except (TypeError, ValueError):
        return None, f"Invalid {field_name} value."
    if not math.isfinite(val):
        return None, f"{field_name} must be a finite number."
    if positive_only and val <= 0:
        return None, f"{field_name} must be a finite number greater than 0."
    if min_val is not None and max_val is not None:
        if val < min_val or val > max_val:
            return None, f"{field_name} must be between {min_val} and {max_val}."
    elif min_val is not None and val < min_val:
        return None, f"{field_name} must be >= {min_val}."
    elif max_val is not None and val > max_val:
        return None, f"{field_name} must be <= {max_val}."
    return val, None


def _normalize_calibration_mode(raw_mode):
    """Normalize calibrationMode strings into 'bay_dimensions', 'scale_factor', or None."""
    if not raw_mode:
        return None
    norm = raw_mode.strip().lower()
    if norm in {'bay', 'bay_dimensions', 'dimensions', 'bay_dims'}:
        return 'bay_dimensions'
    if norm in {'scale', 'scale_factor', 'manual'}:
        return 'scale_factor'
    return 'invalid'


def _read_uploaded_image_file(file_storage, field_label):
    """Validate an uploaded FileStorage and return (raw_bytes, error_response_tuple_or_None)."""
    if not file_storage or not file_storage.filename:
        return None, (jsonify({"error": f"{field_label} is required."}), 400)
    if not allowed_file(file_storage.filename):
        return None, (jsonify({"error": f"Unsupported image file extension for {field_label}."}), 400)
    raw_bytes = file_storage.read()
    if not raw_bytes:
        return None, (jsonify({"error": f"Uploaded {field_label} is empty."}), 400)
    return raw_bytes, None


def _get_payload_value(payload, *names):
    """Return the first non-blank value from request.form or JSON payload."""
    for name in names:
        if isinstance(payload, dict) and name in payload:
            val = payload.get(name)
            if val is not None and (not isinstance(val, str) or val.strip() != ""):
                return val.strip() if isinstance(val, str) else val
        if name in request.form:
            raw = request.form.get(name)
            if raw is not None and raw.strip() != "":
                return raw.strip()
    return None


def _parse_bool_flag(raw_value, default=False):
    """Parse boolean strings/bools cleanly."""
    if raw_value is None:
        return default
    if isinstance(raw_value, bool):
        return raw_value
    if isinstance(raw_value, (int, float)):
        return bool(raw_value)
    return str(raw_value).strip().lower() in {"1", "true", "yes", "on"}


def _decode_optional_json_field(raw_value, field_name):
    """Decode an optional JSON string or native structure, returning (data_or_None, err_or_None)."""
    if raw_value is None:
        return None, None
    if isinstance(raw_value, str):
        s = raw_value.strip()
        if not s or s.lower() == "null":
            return None, None
        try:
            return json.loads(s), None
        except ValueError:
            return None, f"Invalid JSON for {field_name}."
    return raw_value, None


def _coerce_finite_coord(raw_num):
    """Convert non-bool numeric coordinate to finite float, or return None."""
    if isinstance(raw_num, bool) or raw_num is None:
        return None
    try:
        val = float(raw_num)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def _parse_optional_json_points(raw_value, expected_count, field_name, *, min_count=None, max_count=500):
    """Parse an optional JSON list of (x, y) points with exact or minimum count bounds."""
    data, err = _decode_optional_json_field(raw_value, field_name)
    if err:
        return None, err
    if data is None:
        return None, None
    if not isinstance(data, list):
        return None, f"{field_name} must be a list of points."
    if len(data) == 0:
        return None, None
    if expected_count is not None and len(data) != expected_count:
        return None, f"{field_name} must contain exactly {expected_count} points."
    if min_count is not None and len(data) < min_count:
        return None, f"{field_name} must contain at least {min_count} points."
    if len(data) > max_count:
        return None, f"{field_name} cannot exceed {max_count} points."

    cleaned = []
    for idx, pt in enumerate(data):
        if isinstance(pt, dict):
            xv = _coerce_finite_coord(pt.get("x"))
            yv = _coerce_finite_coord(pt.get("y"))
        elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
            xv = _coerce_finite_coord(pt[0])
            yv = _coerce_finite_coord(pt[1])
        else:
            return None, f"{field_name}[{idx}] must be [x, y] or {{x, y}}."
        if xv is None or yv is None:
            return None, f"{field_name}[{idx}] must have finite numeric coordinates."
        cleaned.append([xv, yv])
    return cleaned, None


def _parse_optional_height_pins(raw_value, field_name="topHeightPins", *, max_count=200):
    """Parse an optional JSON list of Top-View height pins {x, y, height_m}."""
    data, err = _decode_optional_json_field(raw_value, field_name)
    if err:
        return None, err
    if data is None:
        return None, None
    if not isinstance(data, list):
        return None, f"{field_name} must be a list of height pins."
    if len(data) == 0:
        return None, None
    if len(data) > max_count:
        return None, f"{field_name} cannot exceed {max_count} pins."

    pins = []
    for idx, item in enumerate(data):
        if isinstance(item, dict):
            xv = _coerce_finite_coord(item.get("x"))
            yv = _coerce_finite_coord(item.get("y"))
            raw_h = item.get("height_m")
            for k in ("height", "z_m", "z"):
                if raw_h is None:
                    raw_h = item.get(k)
            hv = _coerce_finite_coord(raw_h)
        elif isinstance(item, (list, tuple)) and len(item) >= 3:
            xv = _coerce_finite_coord(item[0])
            yv = _coerce_finite_coord(item[1])
            hv = _coerce_finite_coord(item[2])
        else:
            return None, f"{field_name}[{idx}] must be {{x, y, height_m}} or [x, y, height_m]."
        if xv is None or yv is None or hv is None:
            return None, f"{field_name}[{idx}] must have finite numeric x, y, and height_m."
        if hv <= 0.0 or hv > 30.0:
            return None, f"{field_name}[{idx}] height_m must be > 0 and <= 30.0."
        pins.append({"x": xv, "y": yv, "height_m": hv})
    return pins, None


def _parse_cv_config(payload=None):
    """Parse optional Otsu threshold bias and Canny scale tuning parameters."""
    otsu_bias, err_msg = _parse_optional_float(
        _get_payload_value(payload, 'otsuBias', 'otsu_bias'),
        'otsuBias',
        min_val=-50.0,
        max_val=50.0,
    )
    if err_msg:
        return None, err_msg
    canny_scale, err_msg = _parse_optional_float(
        _get_payload_value(payload, 'cannyScale', 'canny_scale'),
        'cannyScale',
        min_val=0.3,
        max_val=2.5,
    )
    if err_msg:
        return None, err_msg
    return {
        "otsu_bias": int(round(otsu_bias)) if otsu_bias is not None else 0,
        "canny_scale": float(canny_scale) if canny_scale is not None else 1.0,
    }, None


def _extract_calibration_params(payload=None):
    """Validate and assemble calibration config dict from form/JSON payload."""
    raw_cal_mode = _get_payload_value(payload, 'calibrationMode', 'calibration_mode')
    cal_mode = _normalize_calibration_mode(str(raw_cal_mode) if raw_cal_mode is not None else None)
    if cal_mode == 'invalid':
        return None, None, (jsonify({
            "error": f"Invalid calibrationMode '{raw_cal_mode}'. Expected 'bay_dimensions' or 'scale_factor'."
        }), 400)

    raw_scale_factor = _get_payload_value(payload, 'scaleFactor', 'scale_factor')
    if raw_scale_factor is None:
        scale_factor = 0.01
    else:
        scale_factor, err_msg = _parse_optional_float(raw_scale_factor, 'scaleFactor', positive_only=True)
        if err_msg:
            return None, None, (jsonify({"error": err_msg}), 400)

    bay_width = None
    bay_length = None
    wall_height = None
    if cal_mode != 'scale_factor':
        bay_width, err_msg = _parse_optional_float(
            _get_payload_value(payload, 'bayWidth', 'bay_width_m', 'bay_width'), 'bayWidth', positive_only=True
        )
        if err_msg:
            return None, None, (jsonify({"error": err_msg}), 400)

        bay_length, err_msg = _parse_optional_float(
            _get_payload_value(payload, 'bayLength', 'bay_length_m', 'bay_length'), 'bayLength', positive_only=True
        )
        if err_msg:
            return None, None, (jsonify({"error": err_msg}), 400)

        wall_height, err_msg = _parse_optional_float(
            _get_payload_value(payload, 'wallHeight', 'wall_height_m', 'wall_height'), 'wallHeight', positive_only=True
        )
        if err_msg:
            return None, None, (jsonify({"error": err_msg}), 400)

        if cal_mode == 'bay_dimensions' and bay_width is None and bay_length is None:
            return None, None, (jsonify({
                "error": "Provide at least bayWidth or bayLength when calibrationMode is 'bay_dimensions'."
            }), 400)

    calibration_cfg = {
        "mode": cal_mode or ("bay_dimensions" if (bay_width is not None or bay_length is not None) else "scale_factor"),
        "scale_factor": scale_factor,
    }
    if cal_mode != 'scale_factor':
        if bay_width is not None:
            calibration_cfg["bay_width_m"] = bay_width
        if bay_length is not None:
            calibration_cfg["bay_length_m"] = bay_length
        if wall_height is not None:
            calibration_cfg["wall_height_m"] = wall_height

    return calibration_cfg, scale_factor, None


def _is_path_allowed(file_path):
    """Return True if file_path resolves inside one of the allowed image directories."""
    try:
        resolved = Path(file_path).resolve()
    except Exception:
        return False
    if not resolved.is_file() or not allowed_file(resolved.name):
        return False
    with _STATE_LOCK:
        allowed_dirs = list(ALLOWED_IMAGE_DIRS)
    for base in allowed_dirs:
        try:
            resolved.relative_to(base)
            return True
        except ValueError:
            continue
    return False


def _pair_directory_images(directory):
    """Discover and pair Top/Front images in a yard directory cleanly."""
    from urllib.parse import quote

    dir_path = Path(directory).resolve()
    files = sorted(
        [p for p in dir_path.iterdir() if p.is_file() and allowed_file(p.name)],
        key=lambda p: p.name.lower(),
    )
    top_map = {}
    front_map = {}
    unmatched = []

    for p in files:
        stem_lower = p.stem.lower()
        if re.search(r'(?:^|[_\-\s])top(?:$|[_\-\s\d])', stem_lower):
            key = re.sub(r'(?:^|[_\-\s])top(?=$|[_\-\s\d])', '', stem_lower).strip('_- ')
            top_map.setdefault(key, []).append(p)
        elif re.search(r'(?:^|[_\-\s])front(?:$|[_\-\s\d])', stem_lower):
            key = re.sub(r'(?:^|[_\-\s])front(?=$|[_\-\s\d])', '', stem_lower).strip('_- ')
            front_map.setdefault(key, []).append(p)
        else:
            unmatched.append(p)

    paired = []
    for key in sorted(set(top_map.keys()) & set(front_map.keys())):
        t_list = top_map[key]
        f_list = front_map[key]
        for t_p, f_p in zip(t_list, f_list):
            paired.append((t_p, f_p))
        if len(t_list) > len(f_list):
            unmatched.extend(t_list[len(f_list):])
        elif len(f_list) > len(t_list):
            unmatched.extend(f_list[len(t_list):])

    for key, t_list in top_map.items():
        if key not in front_map:
            unmatched.extend(t_list)
    for key, f_list in front_map.items():
        if key not in top_map:
            unmatched.extend(f_list)

    unmatched.sort(key=lambda p: p.name.lower())
    for idx in range(0, len(unmatched) - 1, 2):
        paired.append((unmatched[idx], unmatched[idx + 1]))

    pairs_out = []
    for i, (t_p, f_p) in enumerate(paired):
        pairs_out.append({
            "index": i,
            "label": f"{t_p.name} + {f_p.name}",
            "top_name": t_p.name,
            "front_name": f_p.name,
            "top_path": str(t_p),
            "front_path": str(f_p),
            "top_url": f"/serve_image?path={quote(str(t_p), safe='')}",
            "front_url": f"/serve_image?path={quote(str(f_p), safe='')}",
        })
    return pairs_out


def _build_exif_summary(top_meta, front_meta):
    """Combine Top and Front EXIF metadata dicts into a unified JSON-safe summary."""
    gps_source = None
    gps_meta = None
    if top_meta and top_meta.get("has_gps"):
        gps_source = "top"
        gps_meta = top_meta
    elif front_meta and front_meta.get("has_gps"):
        gps_source = "front"
        gps_meta = front_meta

    ts_source = None
    ts_meta = None
    if top_meta and top_meta.get("timestamp"):
        ts_source = "top"
        ts_meta = top_meta
    elif front_meta and front_meta.get("timestamp"):
        ts_source = "front"
        ts_meta = front_meta

    primary_meta = top_meta if top_meta is not None else front_meta
    camera_meta = None
    for cand in (top_meta, front_meta):
        if cand and (cand.get("focal_length_mm") or cand.get("focal_length_35mm") or cand.get("camera_model")):
            camera_meta = cand
            break
    if camera_meta is None:
        camera_meta = primary_meta

    has_exif = bool((top_meta and top_meta.get("has_exif")) or (front_meta and front_meta.get("has_exif")))
    has_gps = gps_meta is not None

    summary_parts = []
    if has_gps:
        summary_parts.append(f"GPS from {gps_source} view")
    if ts_source:
        summary_parts.append(f"capture time from {ts_source} view")
    if camera_meta and camera_meta.get("focal_length_mm"):
        summary_parts.append(f"{camera_meta['focal_length_mm']}mm lens")
    source_summary = ", ".join(summary_parts) if summary_parts else "No EXIF GPS or timestamp found in uploaded image(s)."

    return {
        "has_exif": has_exif,
        "has_gps": has_gps,
        "latitude": gps_meta.get("latitude") if gps_meta else None,
        "longitude": gps_meta.get("longitude") if gps_meta else None,
        "altitude_m": gps_meta.get("altitude_m") if gps_meta else None,
        "gps_direction_deg": gps_meta.get("gps_direction_deg") if gps_meta else None,
        "gps_source": gps_source,
        "timestamp": ts_meta.get("timestamp") if ts_meta else None,
        "timestamp_local": ts_meta.get("timestamp_local") if ts_meta else None,
        "timestamp_raw": ts_meta.get("timestamp_raw") if ts_meta else None,
        "timestamp_source": ts_source,
        "focal_length_mm": camera_meta.get("focal_length_mm") if camera_meta else None,
        "focal_length_35mm": camera_meta.get("focal_length_35mm") if camera_meta else None,
        "camera_make": camera_meta.get("camera_make") if camera_meta else None,
        "camera_model": camera_meta.get("camera_model") if camera_meta else None,
        "width": primary_meta.get("width") if primary_meta else None,
        "height": primary_meta.get("height") if primary_meta else None,
        "dimensions": primary_meta.get("dimensions") if primary_meta else None,
        "top_dimensions": top_meta.get("dimensions") if top_meta else None,
        "front_dimensions": front_meta.get("dimensions") if front_meta else None,
        "top": top_meta,
        "front": front_meta,
        "source_summary": source_summary,
    }

def _parse_record_id(raw_id):
    """Parse a preset/history record ID as int when numeric, otherwise string or None."""
    if raw_id is None:
        return None
    s = str(raw_id).strip()
    if not s:
        return None
    return int(s) if s.isdigit() else s


# --- Routes ---
@app.route('/healthz', methods=['GET'])
def healthz_route():
    """Fast readiness check for AWS Lambda Web Adapter and local probes."""
    storage = db_store.get_storage_backend() if DB_STORE_AVAILABLE else "unavailable"
    return jsonify({"status": "ok", "storage": storage})


@app.route('/')
def index():
    """Renders the main application page."""
    return render_template('index.html', enhanced_available=ENHANCED_MODULES_AVAILABLE)

@app.route('/load_images', methods=['POST'])
def load_images_route():
    """Loads and pairs top/front images from a specified directory."""
    global image_pairs, current_pair_index, results
    payload = request.get_json(silent=True) or {}
    directory = _get_payload_value(payload, 'directory', 'dirPath')

    if not directory or not os.path.isdir(directory):
        return jsonify({"error": "Invalid or missing directory path."}), 400

    try:
        resolved_dir = Path(directory).resolve()
        with _STATE_LOCK:
            ALLOWED_IMAGE_DIRS.add(resolved_dir)

        pairs_out = _pair_directory_images(resolved_dir)
        with _STATE_LOCK:
            image_pairs = pairs_out
            results = []
            current_pair_index = 0 if pairs_out else -1

        if not pairs_out:
            logging.info("No image pairs found.")
            return jsonify({"message": "No image pairs found.", "count": 0, "pairs": []})

        logging.info(f"Loaded {len(pairs_out)} image pairs from {resolved_dir}.")
        return jsonify({
            "message": f"Loaded {len(pairs_out)} image pairs.",
            "count": len(pairs_out),
            "pairs": pairs_out,
            "current_index": 0,
            "current_pair": pairs_out[0],
        })
    except Exception as e:
        logging.error(f"Error loading images: {str(e)}", exc_info=True)
        return jsonify({"error": f"Failed to load images: {str(e)}"}), 500


@app.route('/serve_image', methods=['GET'])
def serve_image_route():
    """Serve an image file from an allowed directory loaded via /load_images or data/."""
    raw_path = request.args.get('path', '').strip()
    if not raw_path or not _is_path_allowed(raw_path):
        return jsonify({"error": "Image path is not accessible or not allowed."}), 403
    return send_file(str(Path(raw_path).resolve()))

def _render_3d_preview(corners_3d, volume):
    """Render a 3D pile reconstruction preview and return a data URI PNG."""
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    pts = np.asarray(corners_3d, dtype=float)
    if len(pts) < 8:
        z_min, z_max = float(np.min(pts[:, 2])), float(np.max(pts[:, 2]))
        if np.isclose(z_min, z_max):
            z_max = z_min + max(float(np.ptp(pts[:, :2])), 1e-3)
        base = np.column_stack([pts[:4, :2], np.full(4, z_min)])
        top = np.column_stack([pts[:4, :2], np.full(4, z_max)])
        pts = np.vstack([base, top])

    fig = plt.figure(figsize=(6, 5))
    try:
        ax = fig.add_subplot(111, projection='3d')
        ax.scatter(pts[:, 0], pts[:, 1], pts[:, 2], c='r', marker='o')

        faces = [
            [pts[0], pts[1], pts[2], pts[3]],
            [pts[4], pts[5], pts[6], pts[7]],
            [pts[0], pts[1], pts[5], pts[4]],
            [pts[1], pts[2], pts[6], pts[5]],
            [pts[2], pts[3], pts[7], pts[6]],
            [pts[3], pts[0], pts[4], pts[7]],
        ]
        poly = Poly3DCollection(faces, alpha=0.3, facecolor='#007bff', edgecolor='#222222', linewidths=1.0)
        ax.add_collection3d(poly)

        center = np.mean(pts, axis=0)
        ax.text(center[0], center[1], float(np.max(pts[:, 2])), f'Volume: {volume:.2f} m³', ha='center')
        ax.set_xlabel('X (m)')
        ax.set_ylabel('Y (m)')
        ax.set_zlabel('Z (m)')
        ax.set_title('3D Pile Reconstruction')

        max_range = max(
            float(pts[:, 0].max() - pts[:, 0].min()),
            float(pts[:, 1].max() - pts[:, 1].min()),
            float(pts[:, 2].max() - pts[:, 2].min()),
            1e-3,
        ) / 2.0
        mid = (pts.max(axis=0) + pts.min(axis=0)) * 0.5
        ax.set_xlim(mid[0] - max_range, mid[0] + max_range)
        ax.set_ylim(mid[1] - max_range, mid[1] + max_range)
        ax.set_zlim(mid[2] - max_range, mid[2] + max_range)

        buf = io.BytesIO()
        fig.savefig(buf, format='png', bbox_inches='tight', dpi=120)
        buf.seek(0)
        encoded = base64.b64encode(buf.read()).decode('ascii')
        return f"data:image/png;base64,{encoded}"
    finally:
        plt.close(fig)


@app.route('/extract_metadata', methods=['POST'])
def extract_metadata_route():
    """Extract EXIF GPS, capture timestamp, focal length, and dimensions from uploaded image(s)."""
    if not GEOSPATIAL_SOLAR_AVAILABLE:
        return jsonify({"error": "Geospatial metadata extraction module is not available."}), 500

    top_file = request.files.get('topImageFile')
    front_file = request.files.get('frontImageFile')

    has_top = bool(top_file and top_file.filename)
    has_front = bool(front_file and front_file.filename)

    if not has_top and not has_front:
        fallback_file = request.files.get('image') or request.files.get('file')
        if fallback_file and fallback_file.filename:
            top_file = fallback_file
            has_top = True
        else:
            return jsonify({"error": "At least one of topImageFile or frontImageFile is required."}), 400

    top_bytes = None
    front_bytes = None
    if has_top:
        top_bytes, err = _read_uploaded_image_file(top_file, "topImageFile")
        if err is not None:
            return err
    if has_front:
        front_bytes, err = _read_uploaded_image_file(front_file, "frontImageFile")
        if err is not None:
            return err

    try:
        top_meta = geospatial_solar.extract_image_metadata(top_bytes) if top_bytes is not None else None
        front_meta = geospatial_solar.extract_image_metadata(front_bytes) if front_bytes is not None else None

        for label, meta in (("topImageFile", top_meta), ("frontImageFile", front_meta)):
            if meta and meta.get("error"):
                return jsonify({"error": f"{label}: {meta['error']}"}), 400

        return jsonify(_build_exif_summary(top_meta, front_meta))
    except Exception as e:
        logging.error(f"Error extracting image metadata: {str(e)}", exc_info=True)
        return jsonify({"error": f"Failed to extract metadata: {str(e)}"}), 500


def _run_pipeline_on_bytes(top_raw_bytes, front_raw_bytes, payload=None, top_name=None, front_name=None):
    """Shared validation and execution helper for single upload and batch directory pairs."""
    if not SURFACE_PIPELINE_AVAILABLE:
        return None, (jsonify({"error": "Surface reconstruction pipeline is not available."}), 500)

    calibration_cfg, scale_factor, err_resp = _extract_calibration_params(payload)
    if err_resp is not None:
        return None, err_resp

    homo_corners, err_msg = _parse_optional_json_points(
        _get_payload_value(payload, 'homographyCorners', 'homography_corners', 'homography_corners_top'),
        4,
        'homographyCorners',
    )
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    wall_ref_pts, err_msg = _parse_optional_json_points(
        _get_payload_value(payload, 'wallRefPoints', 'wall_ref_points', 'wall_ref_points_front'),
        2,
        'wallRefPoints',
    )
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    top_pile_polygon, err_msg = _parse_optional_json_points(
        _get_payload_value(payload, 'topPilePolygon', 'top_pile_polygon'),
        None,
        'topPilePolygon',
        min_count=3,
    )
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    top_height_pins, err_msg = _parse_optional_height_pins(
        _get_payload_value(payload, 'topHeightPins', 'top_height_pins'),
        'topHeightPins',
    )
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    front_crest_points, err_msg = _parse_optional_json_points(
        _get_payload_value(payload, 'frontCrestPoints', 'front_crest_points'),
        None,
        'frontCrestPoints',
        min_count=2,
    )
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    front_floor_points, err_msg = _parse_optional_json_points(
        _get_payload_value(payload, 'frontFloorPoints', 'front_floor_points'),
        None,
        'frontFloorPoints',
        min_count=2,
    )
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    cv_cfg, err_msg = _parse_cv_config(payload)
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    include_render = _parse_bool_flag(
        _get_payload_value(payload, 'includeRender', 'include_render', 'render_3d_png'),
        default=False,
    )
    save_to_history = _parse_bool_flag(
        _get_payload_value(payload, 'saveToHistory', 'save_to_history'),
        default=False,
    )

    # Validate Manual Geospatial Parameters
    raw_lat = _get_payload_value(payload, 'latitude', 'lat')
    raw_lon = _get_payload_value(payload, 'longitude', 'lon', 'lng')
    if (raw_lat is not None) != (raw_lon is not None):
        return None, (jsonify({"error": "Both latitude and longitude are required when specifying manual coordinates."}), 400)

    manual_lat, err_msg = _parse_optional_float(raw_lat, 'latitude', min_val=-90.0, max_val=90.0)
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)
    manual_lon, err_msg = _parse_optional_float(raw_lon, 'longitude', min_val=-180.0, max_val=180.0)
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)

    manual_capture_time = _get_payload_value(payload, 'captureTime', 'capture_time', 'timestamp_iso')
    bay_azimuth, err_msg = _parse_optional_float(
        _get_payload_value(payload, 'bayAzimuth', 'bay_azimuth_deg', 'bay_azimuth'), 'bayAzimuth'
    )
    if err_msg:
        return None, (jsonify({"error": err_msg}), 400)
    if bay_azimuth is None:
        bay_azimuth = 0.0

    vlm_provider = str(_get_payload_value(payload, 'vlmProvider', 'vlm_provider') or 'auto')
    vlm_model = _get_payload_value(payload, 'vlmModel', 'vlm_model')
    vlm_api_key = _get_payload_value(payload, 'vlmApiKey', 'vlm_api_key')
    vlm_cfg = {
        "provider": vlm_provider,
        "model": str(vlm_model) if vlm_model is not None else None,
        "api_key": str(vlm_api_key) if vlm_api_key is not None else None,
    }

    start_time = time.time()
    top_bytes = np.frombuffer(top_raw_bytes, np.uint8)
    front_bytes = np.frombuffer(front_raw_bytes, np.uint8)
    top_img = cv2.imdecode(top_bytes, cv2.IMREAD_COLOR)
    front_img = cv2.imdecode(front_bytes, cv2.IMREAD_COLOR)
    if top_img is None or front_img is None:
        return None, (jsonify({"error": "Failed to decode one or both uploaded images."}), 400)

    if GEOSPATIAL_SOLAR_AVAILABLE:
        top_meta = geospatial_solar.extract_image_metadata(top_raw_bytes)
        front_meta = geospatial_solar.extract_image_metadata(front_raw_bytes)
        exif_metadata = _build_exif_summary(top_meta, front_meta)
    else:
        exif_metadata = _build_exif_summary(None, None)

    used_exif_gps = False
    used_exif_time = False
    eff_lat = manual_lat
    eff_lon = manual_lon
    if eff_lat is None and eff_lon is None and exif_metadata.get("has_gps"):
        eff_lat = exif_metadata.get("latitude")
        eff_lon = exif_metadata.get("longitude")
        used_exif_gps = (eff_lat is not None and eff_lon is not None)

    eff_capture_time = manual_capture_time
    if eff_capture_time is None and exif_metadata.get("timestamp"):
        eff_capture_time = exif_metadata.get("timestamp")
        used_exif_time = True

    exif_metadata["solar_fallback_used"] = {
        "gps": used_exif_gps,
        "timestamp": used_exif_time,
    }

    geospatial_cfg = None
    if eff_lat is not None and eff_lon is not None:
        geospatial_cfg = {
            "latitude": eff_lat,
            "longitude": eff_lon,
            "bay_azimuth_deg": bay_azimuth,
        }
        if eff_capture_time:
            geospatial_cfg["capture_time"] = eff_capture_time
            if used_exif_gps and used_exif_time:
                geospatial_cfg["source"] = "exif"
            elif used_exif_gps or used_exif_time:
                geospatial_cfg["source"] = "manual+exif"
            else:
                geospatial_cfg["source"] = "manual"

    pipeline_result = surface_pipeline.process_pile_with_layers(
        top_img,
        front_img,
        scale_factor,
        calibration=calibration_cfg,
        geospatial=geospatial_cfg,
        vlm_config=vlm_cfg,
        homography_corners_top=homo_corners,
        wall_ref_points_front=wall_ref_pts,
        render_3d_png=include_render,
        cv_config=cv_cfg,
        top_pile_polygon=top_pile_polygon,
        top_height_pins=top_height_pins,
        front_crest_points=front_crest_points,
        front_floor_points=front_floor_points,
    )
    elapsed = time.time() - start_time

    visualization = {}
    if pipeline_result.get("visualization_image") is not None:
        visualization["image"] = pipeline_result.get("visualization_image")
    surface_mesh = pipeline_result.get("surface_mesh")
    if surface_mesh is not None:
        visualization["mesh"] = surface_mesh

    grid_shape = pipeline_result.get("grid_shape")
    if grid_shape is not None:
        grid_shape = list(grid_shape)

    cal_metrics = pipeline_result.get("calibration_metrics") or {}
    vlm_info = pipeline_result.get("vlm_analysis") or {}
    solar_info = pipeline_result.get("solar_context") or {}

    saved_record = None
    if save_to_history and DB_STORE_AVAILABLE:
        saved_record = db_store.add_history_entry(
            DB_PATH,
            {
                "top_name": top_name,
                "front_name": front_name,
                "volume_m3": float(pipeline_result["volume"]),
                "z_max_m": cal_metrics.get("z_max_m"),
                "bay_width_m": cal_metrics.get("bay_width_m"),
                "bay_length_m": cal_metrics.get("bay_length_m"),
                "wall_height_m": cal_metrics.get("wall_height_m"),
                "scale_factor": scale_factor,
                "calibration_mode": cal_metrics.get("calibration_mode"),
                "calibration_method": cal_metrics.get("calibration_method"),
                "vlm_provider": vlm_info.get("provider_used"),
                "pile_material": vlm_info.get("pile_material"),
                "solar_lighting": solar_info.get("lighting_condition"),
            },
        )

    return {
        "message": "Images processed successfully.",
        "volume": float(pipeline_result["volume"]),
        "scale_factor": scale_factor,
        "processing_time": elapsed,
        "timestamp": time.strftime("%H:%M:%S"),
        "top_name": top_name,
        "front_name": front_name,
        "cache_key": pipeline_result.get("cache_key"),
        "cache_hit": bool(pipeline_result.get("cache_hit", False)),
        "layers": pipeline_result.get("layers", []),
        "grid_shape": grid_shape,
        "calibration_metrics": cal_metrics,
        "edge_analysis": pipeline_result.get("edge_analysis"),
        "solar_context": solar_info,
        "vlm_analysis": vlm_info,
        "exif_metadata": exif_metadata,
        "visualization": visualization,
        "history_entry": saved_record,
    }, None


@app.route('/process_uploaded_images', methods=['POST'])
def process_uploaded_images_route():
    """Processes uploaded top and front pile images with calibration, solar/EXIF context, and VLM analysis."""
    if not SURFACE_PIPELINE_AVAILABLE:
        return jsonify({"error": "Surface reconstruction pipeline is not available."}), 500

    top_file = request.files.get('topImageFile')
    front_file = request.files.get('frontImageFile')
    if not top_file or not top_file.filename or not front_file or not front_file.filename:
        return jsonify({"error": "Both topImageFile and frontImageFile are required."}), 400

    top_raw_bytes, err = _read_uploaded_image_file(top_file, "topImageFile")
    if err is not None:
        return err
    front_raw_bytes, err = _read_uploaded_image_file(front_file, "frontImageFile")
    if err is not None:
        return err

    try:
        out, err_resp = _run_pipeline_on_bytes(
            top_raw_bytes,
            front_raw_bytes,
            payload=None,
            top_name=Path(top_file.filename).name,
            front_name=Path(front_file.filename).name,
        )
        if err_resp is not None:
            return err_resp
        return jsonify(out)
    except Exception as e:
        logging.error(f"Error processing uploaded images: {str(e)}", exc_info=True)
        return jsonify({"error": f"Failed to process images: {str(e)}"}), 500


@app.route('/recalibrate', methods=['POST'])
def recalibrate_route():
    """Recompute metric volume and 3D mesh in <10ms from cached CV/VLM surface state."""
    if not SURFACE_PIPELINE_AVAILABLE:
        return jsonify({"error": "Surface reconstruction pipeline is not available."}), 500

    payload = request.get_json(silent=True) or {}
    cache_key = _get_payload_value(payload, 'cache_key', 'cacheKey')
    if not cache_key:
        return jsonify({"error": "cache_key is required."}), 400

    calibration_cfg, scale_factor, err_resp = _extract_calibration_params(payload)
    if err_resp is not None:
        return err_resp

    t0 = time.perf_counter()
    try:
        recal = surface_pipeline.recalibrate_cached_surface(
            str(cache_key),
            calibration=calibration_cfg,
            scale_factor=scale_factor,
        )
        recal_ms = (time.perf_counter() - t0) * 1000.0
        return jsonify({
            "message": "Recalibrated cleanly from cache.",
            "cache_key": recal["cache_key"],
            "volume": float(recal["volume"]),
            "scale_factor": float(recal["scale_factor"]),
            "grid_shape": recal["grid_shape"],
            "calibration_metrics": recal["calibration_metrics"],
            "visualization": {"mesh": recal["surface_mesh"]},
            "recalibrate_ms": round(recal_ms, 2),
        })
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logging.error(f"Error recalibrating: {str(e)}", exc_info=True)
        return jsonify({"error": f"Recalibration failed: {str(e)}"}), 500


@app.route('/render_3d_png', methods=['POST'])
def render_3d_png_route():
    """Lazily render the Matplotlib 3D surface PNG on demand."""
    if not SURFACE_PIPELINE_AVAILABLE:
        return jsonify({"error": "Surface reconstruction pipeline is not available."}), 500

    payload = request.get_json(silent=True) or {}
    cache_key = _get_payload_value(payload, 'cache_key', 'cacheKey')
    surface_mesh = payload.get('surface_mesh') or payload.get('mesh')
    cal_metrics = payload.get('calibration_metrics')
    volume_val = payload.get('volume')

    try:
        img_uri = surface_pipeline.render_surface_3d_png(
            cache_key=str(cache_key) if cache_key else None,
            surface_mesh=surface_mesh,
            calibration_metrics=cal_metrics,
            volume=float(volume_val) if volume_val is not None else None,
        )
        return jsonify({"image": img_uri})
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logging.error(f"Error rendering 3D PNG: {str(e)}", exc_info=True)
        return jsonify({"error": f"Failed to render 3D PNG: {str(e)}"}), 500


@app.route('/process_pair', methods=['POST'])
def process_pair_route():
    """Process a single pair loaded via /load_images (by index or allowed top_path/front_path)."""
    payload = request.get_json(silent=True) or {}
    raw_idx = _get_payload_value(payload, 'index', 'pair_index', 'pairIndex')
    top_path = _get_payload_value(payload, 'top_path', 'topPath')
    front_path = _get_payload_value(payload, 'front_path', 'frontPath')

    pair_idx = None
    if raw_idx is not None:
        try:
            pair_idx = int(raw_idx)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid pair index."}), 400
        with _STATE_LOCK:
            if pair_idx < 0 or pair_idx >= len(image_pairs):
                return jsonify({"error": f"Pair index {pair_idx} out of range."}), 404
            pair = dict(image_pairs[pair_idx])
        top_path = pair["top_path"]
        front_path = pair["front_path"]

    if not top_path or not front_path:
        return jsonify({"error": "Provide pair index (after /load_images) or top_path and front_path."}), 400
    if not (_is_path_allowed(top_path) and _is_path_allowed(front_path)):
        return jsonify({"error": "One or both image paths are invalid or not permitted."}), 403

    try:
        top_raw = Path(top_path).read_bytes()
        front_raw = Path(front_path).read_bytes()
        out, err_resp = _run_pipeline_on_bytes(
            top_raw,
            front_raw,
            payload=payload,
            top_name=Path(top_path).name,
            front_name=Path(front_path).name,
        )
        if err_resp is not None:
            return err_resp
        out["pair_index"] = pair_idx
        return jsonify(out)
    except Exception as e:
        logging.error(f"Error processing directory pair: {str(e)}", exc_info=True)
        return jsonify({"error": f"Failed to process pair: {str(e)}"}), 500


@app.route('/process_all', methods=['POST'])
def process_all_route():
    """Process all image pairs loaded via /load_images in batch."""
    payload = request.get_json(silent=True) or {}
    with _STATE_LOCK:
        pairs_snapshot = [dict(p) for p in image_pairs]

    if not pairs_snapshot:
        return jsonify({"error": "No image pairs loaded. Call /load_images first."}), 400

    batch_results = []
    errors = []
    total_volume = 0.0

    for pair in pairs_snapshot:
        idx = pair["index"]
        try:
            top_raw = Path(pair["top_path"]).read_bytes()
            front_raw = Path(pair["front_path"]).read_bytes()
            out, err_resp = _run_pipeline_on_bytes(
                top_raw,
                front_raw,
                payload=payload,
                top_name=pair["top_name"],
                front_name=pair["front_name"],
            )
            if err_resp is not None:
                resp_obj, status_code = err_resp
                errors.append({"index": idx, "label": pair["label"], "error": resp_obj.get_json().get("error"), "status": status_code})
                continue
            out["pair_index"] = idx
            total_volume += float(out["volume"])
            batch_results.append(out)
        except Exception as exc:
            errors.append({"index": idx, "label": pair["label"], "error": str(exc)})

    with _STATE_LOCK:
        results = list(batch_results)

    return jsonify({
        "message": f"Processed {len(batch_results)} of {len(pairs_snapshot)} image pairs.",
        "count": len(pairs_snapshot),
        "processed_count": len(batch_results),
        "failed_count": len(errors),
        "total_volume": round(total_volume, 4),
        "results": batch_results,
        "errors": errors,
    })


@app.route('/api/bay_presets', methods=['GET', 'POST', 'DELETE'])
def bay_presets_route():
    """CRUD API for saved shed bay calibration presets in SQLite or DynamoDB."""
    if not DB_STORE_AVAILABLE:
        return jsonify({"error": "Persistence store is not available."}), 500

    if request.method == 'GET':
        return jsonify({"presets": db_store.list_bay_presets(DB_PATH)})

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify({"error": "Preset name is required."}), 400

        cal_mode = _normalize_calibration_mode(str(payload.get("calibration_mode") or payload.get("calibrationMode") or "bay_dimensions"))
        if cal_mode == 'invalid':
            return jsonify({"error": "Invalid calibration_mode."}), 400

        bay_width_m, err_msg = _parse_optional_float(payload.get("bay_width_m", payload.get("bayWidth")), "bayWidth", positive_only=True)
        if err_msg:
            return jsonify({"error": err_msg}), 400
        bay_length_m, err_msg = _parse_optional_float(payload.get("bay_length_m", payload.get("bayLength")), "bayLength", positive_only=True)
        if err_msg:
            return jsonify({"error": err_msg}), 400
        wall_height_m, err_msg = _parse_optional_float(payload.get("wall_height_m", payload.get("wallHeight")), "wallHeight", positive_only=True)
        if err_msg:
            return jsonify({"error": err_msg}), 400
        raw_sf = payload.get("scale_factor", payload.get("scaleFactor"))
        scale_factor_val = 0.01
        if raw_sf is not None:
            scale_factor_val, err_msg = _parse_optional_float(raw_sf, "scaleFactor", positive_only=True)
            if err_msg:
                return jsonify({"error": err_msg}), 400
        raw_az = payload.get("bay_azimuth_deg", payload.get("bayAzimuth"))
        azimuth_val = 0.0
        if raw_az is not None:
            azimuth_val, err_msg = _parse_optional_float(raw_az, "bayAzimuth")
            if err_msg:
                return jsonify({"error": err_msg}), 400

        homo_corners, err_msg = _parse_optional_json_points(
            payload.get("homography_corners", payload.get("homographyCorners")),
            4,
            "homographyCorners",
        )
        if err_msg:
            return jsonify({"error": err_msg}), 400
        wall_ref_pts, err_msg = _parse_optional_json_points(
            payload.get("wall_ref_points", payload.get("wallRefPoints")),
            2,
            "wallRefPoints",
        )
        if err_msg:
            return jsonify({"error": err_msg}), 400
        top_poly, err_msg = _parse_optional_json_points(
            payload.get("top_pile_polygon", payload.get("topPilePolygon")),
            None,
            "topPilePolygon",
            min_count=3,
        )
        if err_msg:
            return jsonify({"error": err_msg}), 400
        front_floor, err_msg = _parse_optional_json_points(
            payload.get("front_floor_points", payload.get("frontFloorPoints")),
            None,
            "frontFloorPoints",
            min_count=2,
        )
        if err_msg:
            return jsonify({"error": err_msg}), 400

        preset_data = {
            "name": name,
            "calibration_mode": cal_mode or "bay_dimensions",
            "bay_width_m": bay_width_m,
            "bay_length_m": bay_length_m,
            "wall_height_m": wall_height_m,
            "scale_factor": scale_factor_val,
            "bay_azimuth_deg": azimuth_val,
            "homography_corners": homo_corners,
            "wall_ref_points": wall_ref_pts,
            "top_pile_polygon": top_poly,
            "front_floor_points": front_floor,
        }
        saved = db_store.save_bay_preset(DB_PATH, preset_data)
        return jsonify({"message": f"Saved preset '{saved['name']}'.", "preset": saved}), 201

    payload = request.get_json(silent=True) or {}
    preset_id = _parse_record_id(request.args.get("id") or payload.get("id"))
    preset_name = request.args.get("name") or payload.get("name")
    deleted = db_store.delete_bay_preset(
        DB_PATH,
        preset_id=preset_id,
        name=preset_name,
    )
    if not deleted:
        return jsonify({"error": "Bay preset not found."}), 404
    return jsonify({"deleted": True})


@app.route('/api/history', methods=['GET', 'POST', 'DELETE'])
def history_route():
    """CRUD API for measurement history persistence in SQLite or DynamoDB."""
    if not DB_STORE_AVAILABLE:
        return jsonify({"error": "Persistence store is not available."}), 500

    if request.method == 'GET':
        raw_limit = request.args.get("limit", "100")
        try:
            limit_val = int(raw_limit)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid limit parameter."}), 400
        return jsonify({"history": db_store.list_history(DB_PATH, limit=limit_val)})

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        entries = payload.get("entries")
        if isinstance(entries, list):
            saved_list = []
            for entry in entries:
                if not entry or entry.get("volume_m3") is None:
                    continue
                try:
                    saved_list.append(db_store.add_history_entry(DB_PATH, entry))
                except (TypeError, ValueError) as exc:
                    return jsonify({"error": f"Invalid history entry: {exc}"}), 400
            return jsonify({"message": f"Saved {len(saved_list)} measurement(s).", "entries": saved_list}), 201
        if payload.get("volume_m3") is None:
            return jsonify({"error": "volume_m3 is required."}), 400
        try:
            saved = db_store.add_history_entry(DB_PATH, payload)
        except (TypeError, ValueError) as exc:
            return jsonify({"error": f"Invalid history entry: {exc}"}), 400
        return jsonify({"message": "Saved measurement to history.", "entry": saved}), 201

    payload = request.get_json(silent=True) or {}
    delete_all = _parse_bool_flag(request.args.get("all") or payload.get("all"), default=False)
    entry_id = _parse_record_id(request.args.get("id") or payload.get("id"))
    count = db_store.delete_history_entry(
        DB_PATH,
        entry_id=entry_id,
        delete_all=delete_all,
    )
    return jsonify({"deleted_count": count})


@app.route('/api/history/export', methods=['GET'])
def export_history_route():
    """Export measurement history as CSV or JSON download."""
    if not DB_STORE_AVAILABLE:
        return jsonify({"error": "Persistence store is not available."}), 500

    fmt = (request.args.get("format") or "csv").strip().lower()
    if fmt == "json":
        data = db_store.list_history(DB_PATH, limit=1000)
        return Response(
            json.dumps({"history": data}, indent=2),
            mimetype="application/json",
            headers={"Content-Disposition": "attachment; filename=stockpile_measurements.json"},
        )
    if fmt == "csv":
        csv_text = db_store.export_history_csv(DB_PATH, limit=1000)
        return Response(
            csv_text,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=stockpile_measurements.csv"},
        )
    return jsonify({"error": "Unsupported export format. Use 'csv' or 'json'."}), 400


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    try:
        from waitress import serve
        logging.info(f"Starting Stockpile Volume Measurement System with Waitress WSGI on http://0.0.0.0:{port}")
        serve(app, host='0.0.0.0', port=port, threads=8)
    except ImportError:
        logging.info(f"Starting Stockpile Volume Measurement System with threaded Flask server on http://0.0.0.0:{port}")
        app.run(debug=False, threaded=True, host='0.0.0.0', port=port)
