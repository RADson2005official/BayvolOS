"""VLM-powered & deterministic semantic CV scene understanding for sand/aggregate piles.

Separates sand/aggregate piles, cast shadows, concrete retaining walls/floor,
and shed roof trusses/sky across Top and Front views:
1. Live VLM mode (``ollama`` local vision, ``gemini``, or ``openai``-compatible
   endpoints) sends resized Top + Front images + solar context with a strict
   JSON schema prompt, then refines pixel-level semantic masks within the
   predicted scene layout.
2. Deterministic local fallback (``semantic_cv``) builds explicit 4-class
   pixel-level semantic maps (``sand_aggregate``, ``cast_shadow``,
   ``concrete_wall_floor``, ``shed_roof_truss``) using HSV/LAB chromaticity,
   isotropic granular texture variance vs. smooth concrete, yellow steel truss
   & sky glare detection, and solar shadow cues.
"""

from __future__ import annotations

import base64
from collections import OrderedDict
import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.ndimage import median_filter


CLASS_CONCRETE_WALL_FLOOR = 0
CLASS_SAND_AGGREGATE = 1
CLASS_CAST_SHADOW = 2
CLASS_SHED_ROOF_TRUSS = 3

CLASS_NAMES = {
    CLASS_CONCRETE_WALL_FLOOR: "concrete_wall_floor",
    CLASS_SAND_AGGREGATE: "sand_aggregate",
    CLASS_CAST_SHADOW: "cast_shadow",
    CLASS_SHED_ROOF_TRUSS: "shed_roof_truss",
}

_CLASS_COLORS_BGR = {
    CLASS_CONCRETE_WALL_FLOOR: (132, 118, 104),
    CLASS_SAND_AGGREGATE: (42, 196, 248),
    CLASS_CAST_SHADOW: (196, 68, 128),
    CLASS_SHED_ROOF_TRUSS: (58, 82, 240),
}

_MAX_CV_DIM = 560
_VLM_MAX_DIM_CLOUD = 512
_VLM_MAX_DIM_OLLAMA = 320
_OLLAMA_AUTO_COOLDOWN_S = 300.0
_ollama_auto_skip_until: float = 0.0
_VLM_CACHE_MAX = 32
_VLM_CACHE: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
_VLM_CACHE_LOCK = threading.Lock()


def _build_vlm_cache_key(
    top_proc: np.ndarray,
    front_proc: np.ndarray,
    solar_ctx: dict[str, Any] | None,
    prov: str,
    model: str | None,
    clean_api_key: str | None,
) -> tuple[Any, ...]:
    """Create a deterministic cache key for VLM/semantic scene analysis without storing secrets."""
    h_top = hashlib.sha256(np.ascontiguousarray(top_proc).tobytes()).hexdigest()
    h_front = hashlib.sha256(np.ascontiguousarray(front_proc).tobytes()).hexdigest()
    solar_bucket = (
        round(float(solar_ctx.get("solar_elevation_deg", 0.0)), 1),
        round(float(solar_ctx.get("solar_azimuth_deg", 0.0)), 1),
        str(solar_ctx.get("lighting_condition", "")),
        round(float(solar_ctx.get("bay_azimuth_deg", 0.0)), 1),
    ) if isinstance(solar_ctx, dict) and solar_ctx.get("is_daylight") is not None else None
    key_hash = hashlib.sha256(clean_api_key.encode("utf-8")).hexdigest()[:12] if clean_api_key else ""
    return (
        h_top,
        top_proc.shape,
        h_front,
        front_proc.shape,
        prov,
        (model or "").strip(),
        key_hash,
        solar_bucket,
    )


def _clone_vlm_result(cached: dict[str, Any], orig_top_hw: tuple[int, int], orig_front_hw: tuple[int, int], cache_hit: bool) -> dict[str, Any]:
    """Clone cached VLM output, resizing masks if original input resolution differs."""
    out = dict(cached)
    summary = dict(cached.get("summary") or {})
    summary["cache_hit"] = cache_hit
    out["summary"] = summary
    for key in ("top_sand_mask", "top_shadow_mask", "top_shed_mask", "top_class_map"):
        out[key] = _resize_mask_back(cached[key], orig_top_hw)
    for key in ("front_sand_mask", "front_shadow_mask", "front_shed_mask", "front_class_map"):
        out[key] = _resize_mask_back(cached[key], orig_front_hw)
    return out

_VISION_MODEL_HINTS = (
    "vision",
    "vl",
    "llava",
    "minicpm",
    "qwen3.5",
    "qwythos",
    "bakllava",
    "moondream",
    "gemma3",
    "internvl",
)


def _ensure_bgr(img: np.ndarray, name: str) -> np.ndarray:
    """Validate an image array and normalize it to 3-channel uint8 BGR."""
    if img is None or not isinstance(img, np.ndarray) or img.size == 0:
        raise ValueError(f"{name} must be a non-empty numpy image array.")
    if img.ndim == 2:
        return cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    if img.ndim == 3 and img.shape[2] == 4:
        return cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_BGRA2BGR)
    if img.ndim == 3 and img.shape[2] == 3:
        if img.dtype != np.uint8:
            return np.clip(img, 0, 255).astype(np.uint8)
        return img.copy()
    raise ValueError(f"{name} has unsupported shape: {img.shape}")


def _resize_max(img: np.ndarray, max_dim: int) -> tuple[np.ndarray, float]:
    """Resize image so longest dimension <= max_dim."""
    h, w = img.shape[:2]
    longest = max(h, w)
    if longest <= max_dim:
        return img.copy(), 1.0
    scale = max_dim / float(longest)
    nw = max(16, int(round(w * scale)))
    nh = max(16, int(round(h * scale)))
    return cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA), scale


def _encode_jpeg_b64(bgr: np.ndarray, max_dim: int, quality: int = 80) -> str:
    """Resize BGR image and encode as base64 JPEG string."""
    resized, _ = _resize_max(bgr, max_dim)
    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("Failed to encode JPEG for VLM request.")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _load_dotenv_candidates() -> dict[str, str]:
    """Read key-value pairs from nearby .env files without mutating os.environ."""
    env_vals: dict[str, str] = {}
    here = Path(__file__).resolve()
    search_dirs = [here.parent, here.parent.parent, here.parent.parent.parent, Path.cwd()]
    seen: set[Path] = set()
    for d in search_dirs:
        candidate = d / ".env"
        if candidate in seen or not candidate.is_file():
            continue
        seen.add(candidate)
        try:
            for raw_line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                if key.startswith("export "):
                    key = key[7:].strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in env_vals:
                    env_vals[key] = val
        except OSError:
            continue
    return env_vals


def _get_config_value(name: str, dotenv: dict[str, str], default: str | None = None) -> str | None:
    """Look up config key from environment first, then .env files."""
    val = os.environ.get(name)
    if val is not None and val.strip():
        return val.strip()
    val = dotenv.get(name)
    if val is not None and val.strip():
        return val.strip()
    return default


def _normalize_provider_name(provider: str | None) -> str:
    """Map UI or caller provider labels onto canonical backend identifiers."""
    p = (provider or "auto").strip().lower()
    if p in {"", "auto", "auto (vlm -> semantic cv)", "auto_vlm"}:
        return "auto"
    if p in {"semantic_cv", "semantic cv", "semantic cv only", "local", "cv", "fallback"}:
        return "semantic_cv"
    if p in {"ollama", "local_ollama", "local ollama", "local ollama vision"}:
        return "ollama"
    if p in {"gemini", "google", "gemini_vision", "gemini vision"}:
        return "gemini"
    if p in {"openai", "openai_compatible", "openai_vision", "openai vision"}:
        return "openai"
    return p


def _normalize_ollama_url(raw_host: str | None) -> str:
    """Normalize OLLAMA_HOST / OLLAMA_BASE_URL to http(s)://host:port."""
    host = (raw_host or "http://localhost:11434").strip().rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = f"http://{host}"
    return host


def _is_loopback_url(url: str) -> bool:
    """Return True when a URL targets a local loopback host."""
    parsed = urllib.parse.urlparse((url or "").strip())
    host = (parsed.hostname or "").strip().lower()
    return host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def _clamp_bbox(raw_bbox: Any, fallback: list[float]) -> list[float]:
    """Validate and clamp normalized [ymin, xmin, ymax, xmax] bbox to [0, 1]."""
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
        return list(fallback)
    try:
        vals = [float(v) for v in raw_bbox]
    except (TypeError, ValueError):
        return list(fallback)
    if not all(math.isfinite(v) for v in vals):
        return list(fallback)
    # Handle 0..1000 or 0..100 normalized boxes gracefully if returned by a VLM
    max_val = max(abs(v) for v in vals)
    if 1.5 < max_val <= 100.0:
        vals = [v / 100.0 for v in vals]
    elif 100.0 < max_val <= 1000.0:
        vals = [v / 1000.0 for v in vals]

    y0, x0, y1, x1 = vals
    if y0 > y1:
        y0, y1 = y1, y0
    if x0 > x1:
        x0, x1 = x1, x0
    y0 = max(0.0, min(0.95, y0))
    x0 = max(0.0, min(0.95, x0))
    y1 = max(y0 + 0.04, min(1.0, y1))
    x1 = max(x0 + 0.04, min(1.0, x1))
    return [round(y0, 4), round(x0, 4), round(y1, 4), round(x1, 4)]


def _mask_to_bbox(mask_u8: np.ndarray, fallback: list[float]) -> list[float]:
    """Compute normalized [ymin, xmin, ymax, xmax] from a uint8 mask."""
    h, w = mask_u8.shape[:2]
    ys, xs = np.where(mask_u8 > 0)
    if ys.size < 16:
        return list(fallback)
    y0 = float(np.percentile(ys, 0.5)) / float(h)
    y1 = float(np.percentile(ys, 99.5) + 1) / float(h)
    x0 = float(np.percentile(xs, 0.5)) / float(w)
    x1 = float(np.percentile(xs, 99.5) + 1) / float(w)
    return _clamp_bbox([y0, x0, y1, x1], fallback)


def _compute_texture_features(l_chan: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute isotropic granular texture energy and vertical rib anisotropy."""
    l_f = l_chan.astype(np.float32)
    gx = np.abs(cv2.Sobel(l_f, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(l_f, cv2.CV_32F, 0, 1, ksize=3))

    k_tex = max(7, (min(l_chan.shape) // 42) | 1)
    ex = cv2.GaussianBlur(gx, (k_tex, k_tex), 0)
    ey = cv2.GaussianBlur(gy, (k_tex, k_tex), 0)

    # Granular sand/aggregate produces balanced micro-gradients in both axes;
    # corrugated metal shed walls have strong vertical ribs (ex >> ey); concrete is smooth.
    iso_tex = np.minimum(ex, ey)
    aniso_vert = ex / (ex + ey + 4.0)
    grad_energy = 0.5 * (ex + ey)
    return iso_tex, aniso_vert, grad_energy


def _detect_shed_trusses_and_sky(
    bgr: np.ndarray,
    is_front: bool,
    iso_tex: np.ndarray,
    aniso_vert: np.ndarray,
    grad_energy: np.ndarray,
) -> dict[str, Any]:
    """Detect sky glare, yellow steel trusses/hazard posts, and shed ceiling/walls."""
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    l_orig, a_orig, b_orig = cv2.split(lab)
    h_hsv, s_hsv, v_hsv = cv2.split(hsv)

    # 1) Bright overcast sky / roof-eave glare (high brightness, low saturation, low texture)
    if is_front:
        bright_low_sat = ((v_hsv > 208.0) | (l_orig > 212.0)) & (s_hsv < 40.0) & (grad_energy < 20.0)
    else:
        # In top view, only true overexposed sky/roof glare (very bright & neutral white, not cream concrete/paper)
        bright_low_sat = (
            (v_hsv > 238.0)
            & (l_orig > 234.0)
            & (s_hsv < 22.0)
            & (np.abs(a_orig - 128.0) < 7.0)
            & (np.abs(b_orig - 128.0) < 10.0)
            & (grad_energy < 18.0)
        )
    sky_mask = np.zeros((h, w), dtype=np.uint8)
    num_cc, labels, stats, _ = cv2.connectedComponentsWithStats(bright_low_sat.astype(np.uint8))
    if is_front:
        top_band = max(4, int(0.08 * h))
        for cid in range(1, num_cc):
            ys_c, _ = np.where(labels == cid)
            if ys_c.size == 0:
                continue
            area = int(stats[cid, cv2.CC_STAT_AREA])
            touches_top = int(np.min(ys_c)) <= top_band
            upper_sky = (
                float(np.mean(ys_c)) < 0.45 * h
                and area > int(0.0015 * h * w)
                and float(np.median(v_hsv[labels == cid])) > 218.0
            )
            if touches_top or upper_sky:
                sky_mask[labels == cid] = 255
    else:
        margin = max(3, int(0.04 * min(h, w)))
        for cid in range(1, num_cc):
            x0, y0, bw, bh, area = stats[cid]
            touches_edge = (
                x0 <= margin
                or y0 <= margin
                or (x0 + bw) >= (w - margin)
                or (y0 + bh) >= (h - margin)
            )
            if touches_edge and area > int(0.008 * h * w):
                sky_mask[labels == cid] = 255

    # 2) Yellow painted metal roof trusses, girders, and bay-wall hazard posts.
    # Warm golden/tan sand sits lower in hue (H < 19) or higher in a* (>= 136).
    yellow_paint = (
        (h_hsv >= 18.5)
        & (h_hsv <= 34.0)
        & (s_hsv >= 56.0)
        & (v_hsv >= 55.0)
        & (a_orig <= 135.0)
        & ((b_orig - 128.0) > 18.0)
    )
    truss_mask = np.zeros((h, w), dtype=np.uint8)
    has_linear_trusses = False
    if np.any(yellow_paint):
        yp_u8 = yellow_paint.astype(np.uint8) * 255
        line_len = max(16, int(0.035 * max(h, w)))
        h_lines = cv2.morphologyEx(yp_u8, cv2.MORPH_OPEN, np.ones((1, line_len), np.uint8))
        v_lines = cv2.morphologyEx(yp_u8, cv2.MORPH_OPEN, np.ones((line_len, 1), np.uint8))
        linear_beams = cv2.bitwise_or(h_lines, v_lines)

        _, xx = np.mgrid[0:h, 0:w]
        outer_cols = (xx < 0.14 * w) | (xx > 0.86 * w)
        outer_hazard = cv2.morphologyEx(
            cv2.bitwise_and(yp_u8, outer_cols.astype(np.uint8) * 255),
            cv2.MORPH_OPEN,
            np.ones((5, 5), np.uint8),
        )
        truss_mask = cv2.bitwise_or(linear_beams, outer_hazard)
        if np.any(truss_mask > 0):
            truss_mask = cv2.dilate(truss_mask, np.ones((3, 3), np.uint8), iterations=1)
            upper_truss_frac = float(np.mean(linear_beams[: int(0.45 * h), :] > 0))
            has_linear_trusses = upper_truss_frac > 0.0022

    # 3) Front-view corrugated shed ceiling / side structural wall enclosure
    shed_ceiling_mask = np.zeros((h, w), dtype=np.uint8)
    y_ceiling = np.zeros(w, dtype=np.int32)
    x_wall_left = 0
    x_wall_right = w

    if is_front and has_linear_trusses:
        corrugated_or_metal = (s_hsv < 38.0) & (
            (aniso_vert > 0.63) | (iso_tex < float(np.percentile(iso_tex, 35)) + 1.5)
        )
        non_pile_top = (
            (sky_mask > 0)
            | (truss_mask > 0)
            | (corrugated_or_metal & (np.arange(h)[:, None] < int(0.58 * h)))
        )
        non_pile_u8 = cv2.morphologyEx(
            non_pile_top.astype(np.uint8) * 255,
            cv2.MORPH_CLOSE,
            np.ones((9, 9), np.uint8),
        )
        max_ceil_y = int(0.58 * h)
        for x in range(w):
            col = non_pile_u8[:max_ceil_y, x] > 0
            if col[0] or np.any(col[: int(0.18 * h)]):
                pile_run = 0
                ceil_y = 0
                for y in range(max_ceil_y):
                    if col[y]:
                        ceil_y = y
                        pile_run = 0
                    else:
                        pile_run += 1
                        if pile_run >= max(8, int(0.035 * h)):
                            break
                y_ceiling[x] = ceil_y
        y_ceiling = median_filter(y_ceiling, size=max(5, int(0.03 * w) | 1))
        for x in range(w):
            if y_ceiling[x] > 4:
                shed_ceiling_mask[: y_ceiling[x], x] = 255

        lower_y0 = int(0.45 * h)
        left_hazard = np.where(truss_mask[lower_y0:, : int(0.15 * w)] > 0)[1]
        if left_hazard.size > 20:
            x_wall_left = int(np.percentile(left_hazard, 95)) + 4
        right_hazard = np.where(truss_mask[lower_y0:, int(0.85 * w) :] > 0)[1]
        if right_hazard.size > 20:
            x_wall_right = int(0.85 * w) + int(np.percentile(right_hazard, 5)) - 4

    # 4) Green foliage suppression on outdoor horizons (left/right upper edges)
    foliage_mask = np.zeros((h, w), dtype=np.uint8)
    if is_front:
        green_veg = (h_hsv >= 35.0) & (h_hsv <= 86.0) & (s_hsv >= 42.0) & (v_hsv >= 30.0)
        upper_side = (np.arange(h)[:, None] < int(0.55 * h)) & (
            (np.arange(w)[None, :] < int(0.16 * w)) | (np.arange(w)[None, :] > int(0.84 * w))
        )
        foliage_u8 = (green_veg & upper_side).astype(np.uint8) * 255
        if np.count_nonzero(foliage_u8) > int(0.002 * h * w):
            foliage_mask = cv2.morphologyEx(foliage_u8, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    shed_mask = np.maximum.reduce([sky_mask, truss_mask, shed_ceiling_mask, foliage_mask])
    return {
        "shed_mask": shed_mask,
        "sky_mask": sky_mask,
        "truss_mask": truss_mask,
        "shed_ceiling_mask": shed_ceiling_mask,
        "has_linear_trusses": has_linear_trusses,
        "y_ceiling": y_ceiling,
        "x_wall_left": int(max(0, min(w // 3, x_wall_left))),
        "x_wall_right": int(min(w, max((2 * w) // 3, x_wall_right))),
    }


def _detect_cast_shadows(
    lab: np.ndarray,
    hsv: np.ndarray,
    shed_mask: np.ndarray,
    sand_mask: np.ndarray,
    is_granular: bool,
    solar_ctx: dict[str, Any] | None,
    is_front: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """Detect cast shadows separately inside pile vs floor/walls so sky/object edges never bleed."""
    h, w = lab.shape[:2]
    l_f = lab[:, :, 0].astype(np.float32)
    b_f = lab[:, :, 2].astype(np.float32)
    s_f = hsv[:, :, 1].astype(np.float32)

    valid = shed_mask == 0
    pile_reg = (sand_mask > 0) & valid
    floor_reg = (sand_mask == 0) & valid

    ds = max(32, int(round(0.25 * max(h, w))))
    scale = ds / float(max(h, w))
    dw = max(16, int(round(w * scale)))
    dh = max(16, int(round(h * scale)))
    k_rad = max(5, int(round(0.14 * min(dh, dw))) | 1)
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_rad, k_rad))

    def _region_envelope(arr: np.ndarray, reg_mask: np.ndarray) -> np.ndarray:
        """Estimate sunlit upper envelope strictly within reg_mask (0 outside so bright borders never bleed)."""
        masked = np.where(reg_mask, arr, 0.0)
        ds_arr = cv2.resize(masked, (dw, dh), interpolation=cv2.INTER_AREA)
        ds_reg = cv2.resize(reg_mask.astype(np.float32), (dw, dh), interpolation=cv2.INTER_AREA) > 0.25
        # Dilate only non-zero region values; fallback where zero to local median of reg_mask
        env_ds = cv2.dilate(np.where(ds_reg, ds_arr, 0.0), ker)
        # Smooth gently inside region using normalized convolution to prevent 0-bleed at boundary
        num_s = cv2.GaussianBlur(np.where(ds_reg, env_ds, 0.0), (k_rad, k_rad), 0)
        den_s = cv2.GaussianBlur(ds_reg.astype(np.float32), (k_rad, k_rad), 0)
        reg_med = float(np.median(arr[reg_mask])) if np.any(reg_mask) else float(np.median(arr))
        env_norm = np.where(den_s > 0.05, num_s / np.maximum(den_s, 0.05), reg_med)
        return cv2.resize(env_norm.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)

    l_env_pile = _region_envelope(l_f, pile_reg)
    l_env_floor = _region_envelope(l_f, floor_reg)
    l_env = np.where(pile_reg, l_env_pile, l_env_floor)

    b_env_pile = _region_envelope(b_f, pile_reg)
    b_env_floor = _region_envelope(b_f, floor_reg)
    b_env = np.where(pile_reg, b_env_pile, b_env_floor)

    illum_ratio = l_f / np.maximum(l_env, 28.0)
    l_drop = np.maximum(0.0, l_env - l_f)
    cool_shift = np.clip((b_env - b_f) / 16.0, 0.0, 1.0)

    # Solar directional reinforcement on Top view when sunlight vector is available
    solar_boost = np.zeros((h, w), dtype=np.float32)
    is_diffuse = False
    if solar_ctx and isinstance(solar_ctx, dict):
        lighting = solar_ctx.get("lighting_condition")
        if lighting == "diffuse_or_night" or solar_ctx.get("is_daylight") is False:
            is_diffuse = True
        elif not is_front:
            sun_dx = solar_ctx.get("sun_dx")
            sun_dy = solar_ctx.get("sun_dy")
            if sun_dx is not None and sun_dy is not None:
                try:
                    sdx = float(sun_dx)
                    sdy = float(sun_dy)
                    mag = math.hypot(sdx, sdy)
                    if mag > 1e-6 and math.isfinite(mag):
                        sdx /= mag
                        sdy /= mag
                        step = max(6, int(0.07 * min(h, w)))
                        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
                        ux = np.clip(np.round(xx + sdx * step).astype(np.int32), 0, w - 1)
                        uy = np.clip(np.round(yy + sdy * step).astype(np.int32), 0, h - 1)
                        same_mat = (pile_reg[uy, ux] == pile_reg) & valid[uy, ux]
                        l_upwind = l_f[uy, ux]
                        solar_boost = np.where(same_mat, np.clip((l_upwind - l_f - 8.0) / 42.0, 0.0, 0.35), 0.0)
                except (TypeError, ValueError):
                    pass

    ratio_thr = 0.68 if is_diffuse else 0.79
    drop_thr = 22.0 if is_diffuse else 14.0

    ratio_score = np.clip((ratio_thr - illum_ratio) / 0.22, 0.0, 1.0)
    drop_score = np.clip((l_drop - drop_thr) / 32.0, 0.0, 1.0)

    # For non-granular smooth targets (e.g. pile1 bottle/box), suppress self-shadow inside the dark object
    # unless strongly shadowed; keep floor cast shadows outside the object crisp.
    obj_guard = np.where((not is_granular) & pile_reg, 0.35, 1.0)
    chroma_guard = np.where(s_f < 16.0, 0.85, 1.0)
    shadow_score = (0.50 * ratio_score + 0.35 * drop_score + 0.15 * cool_shift) * chroma_guard * obj_guard
    shadow_score = np.clip(shadow_score + solar_boost * obj_guard, 0.0, 1.0)
    shadow_score[~valid] = 0.0

    shadow_raw = (shadow_score > 0.34) & (illum_ratio < 0.83) & (l_drop > 12.0) & valid
    k_clean = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    shadow_u8 = cv2.morphologyEx(shadow_raw.astype(np.uint8) * 255, cv2.MORPH_OPEN, k_clean)
    shadow_u8 = cv2.morphologyEx(shadow_u8, cv2.MORPH_CLOSE, k_clean)
    return shadow_u8, shadow_score.astype(np.float32)


def _compensate_l_for_segmentation(bgr: np.ndarray, shed_mask: np.ndarray) -> np.ndarray:
    """Apply fast bilateral Retinex illumination flattening on LAB for shadow-invariant pile segmentation."""
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    l_f = l_chan.astype(np.float32)
    h, w = l_chan.shape

    scale = 0.25
    dw, dh = max(16, int(round(w * scale))), max(16, int(round(h * scale)))
    l_ds = cv2.resize(l_f, (dw, dh), interpolation=cv2.INTER_AREA)
    sigma_sp = max(8.0, 0.07 * min(dh, dw))
    illum_ds = cv2.bilateralFilter(l_ds, d=-1, sigmaColor=40.0, sigmaSpace=sigma_sp)
    illum_ds = cv2.bilateralFilter(illum_ds, d=-1, sigmaColor=34.0, sigmaSpace=sigma_sp)
    illum = cv2.resize(illum_ds, (w, h), interpolation=cv2.INTER_LINEAR)

    valid = shed_mask == 0
    target_mean = float(np.median(l_f[valid])) if np.any(valid) else float(np.mean(l_f))
    target_mean = max(85.0, min(170.0, target_mean))
    l_flat = np.clip((l_f / np.maximum(illum, 12.0)) * target_mean, 0.0, 255.0)
    blended_l = cv2.addWeighted(l_chan, 0.12, l_flat.astype(np.uint8), 0.88, 0)
    return cv2.cvtColor(cv2.merge([blended_l, a_chan, b_chan]), cv2.COLOR_LAB2BGR)


def _run_grabcut(bgr: np.ndarray, trimap: np.ndarray) -> np.ndarray:
    """Deterministic GrabCut refinement returning binary uint8 mask (0 or 255)."""
    h, w = bgr.shape[:2]
    scale = min(1.0, 280.0 / float(max(h, w)))
    gw = max(16, int(round(w * scale)))
    gh = max(16, int(round(h * scale)))

    img_s = cv2.resize(bgr, (gw, gh), interpolation=cv2.INTER_AREA)
    tri_s = cv2.resize(trimap, (gw, gh), interpolation=cv2.INTER_NEAREST)

    has_fg = np.any((tri_s == cv2.GC_FGD) | (tri_s == cv2.GC_PR_FGD))
    has_bg = np.any((tri_s == cv2.GC_BGD) | (tri_s == cv2.GC_PR_BGD))
    if not (has_fg and has_bg):
        return ((trimap == cv2.GC_FGD) | (trimap == cv2.GC_PR_FGD)).astype(np.uint8) * 255

    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    try:
        cv2.setRNGSeed(42)
        cv2.grabCut(img_s, tri_s, None, bgd, fgd, 3, cv2.GC_INIT_WITH_MASK)
        out_s = np.where((tri_s == cv2.GC_FGD) | (tri_s == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except cv2.error:
        out_s = np.where((tri_s == cv2.GC_FGD) | (tri_s == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    return cv2.resize(out_s, (w, h), interpolation=cv2.INTER_NEAREST)


def _pick_primary_component(
    mask_u8: np.ndarray,
    roi_box: tuple[float, float, float, float],
    min_frac: float = 0.025,
    max_frac: float = 0.94,
) -> np.ndarray:
    """Clean binary mask and select the primary pile component overlapping roi_box."""
    h, w = mask_u8.shape[:2]
    area_tot = float(h * w)
    cleaned = cv2.morphologyEx(mask_u8, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))

    contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    y0, x0, y1, x1 = roi_box
    roi = np.zeros((h, w), dtype=np.uint8)
    roi[int(y0 * h) : int(y1 * h), int(x0 * w) : int(x1 * w)] = 255

    best_cnt = None
    best_score = -1.0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if not (min_frac * area_tot <= area <= max_frac * area_tot):
            continue
        tmp = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(tmp, [cnt], -1, 255, thickness=cv2.FILLED)
        overlap = float(np.count_nonzero(cv2.bitwise_and(tmp, roi))) / max(float(np.count_nonzero(tmp)), 1.0)
        score = area * (0.25 + 1.5 * overlap)
        if score > best_score:
            best_score = score
            best_cnt = cnt

    out = np.zeros((h, w), dtype=np.uint8)
    if best_cnt is not None:
        cv2.drawContours(out, [best_cnt], -1, 255, thickness=cv2.FILLED)
        return out

    out[int(y0 * h) : int(y1 * h), int(x0 * w) : int(x1 * w)] = 255
    return out


def _segment_semantic_view(
    bgr: np.ndarray,
    is_front: bool,
    solar_ctx: dict[str, Any] | None,
    vlm_bbox_hint: list[float] | None = None,
    vlm_wall_top_y: float | None = None,
    vlm_shed_present: bool | None = None,
) -> dict[str, Any]:
    """Compute 4-class semantic map, masks, bbox, and material statistics for one view."""
    h, w = bgr.shape[:2]
    lab_orig = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv_orig = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    iso_tex, aniso_vert, grad_energy = _compute_texture_features(lab_orig[:, :, 0].astype(np.uint8))

    shed_info = _detect_shed_trusses_and_sky(bgr, is_front, iso_tex, aniso_vert, grad_energy)
    shed_mask = shed_info["shed_mask"].copy()
    if vlm_shed_present is True and is_front and vlm_wall_top_y is not None:
        # Respect VLM shed boundary above concrete wall if visual features were partial
        ceil_row = int(round(max(0.0, min(0.55, vlm_wall_top_y)) * h))
        if ceil_row > 8:
            smooth_upper = (hsv_orig[:ceil_row, :, 1] < 42.0) & (iso_tex[:ceil_row, :] < 12.0)
            shed_mask[:ceil_row, :][smooth_upper] = 255

    comp_bgr = _compensate_l_for_segmentation(bgr, shed_mask)
    lab_comp = cv2.cvtColor(comp_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)

    # Core anchor ROI (guided by VLM bbox when available, else standard central/lower-central ROI)
    if vlm_bbox_hint is not None:
        vy0, vx0, vy1, vx1 = vlm_bbox_hint
        yc0 = int(max(0, min(h - 4, (vy0 + 0.20 * (vy1 - vy0)) * h)))
        yc1 = int(max(yc0 + 4, min(h, (vy0 + 0.80 * (vy1 - vy0)) * h)))
        xc0 = int(max(0, min(w - 4, (vx0 + 0.20 * (vx1 - vx0)) * w)))
        xc1 = int(max(xc0 + 4, min(w, (vx0 + 0.80 * (vx1 - vx0)) * w)))
    else:
        yc0, yc1 = (int(0.40 * h), int(0.74 * h)) if is_front else (int(0.32 * h), int(0.68 * h))
        xc0 = max(shed_info["x_wall_left"] + 2, int(0.32 * w))
        xc1 = min(shed_info["x_wall_right"] - 2, int(0.68 * w))

    core_valid = np.zeros((h, w), dtype=bool)
    core_valid[yc0:yc1, xc0:xc1] = True
    core_valid &= shed_mask == 0
    if np.count_nonzero(core_valid) < 40:
        core_valid[yc0:yc1, xc0:xc1] = True

    tex_p85 = max(float(np.percentile(iso_tex, 85)), 6.0)
    tex_norm = np.clip(iso_tex / tex_p85, 0.0, 1.0)
    core_tex_med = float(np.median(iso_tex[core_valid]))
    is_granular = (core_tex_med > 10.0) and (float(np.median(tex_norm[core_valid])) > 0.26)

    feat_lab = lab_comp if is_granular else lab_orig
    core_px = feat_lab[core_valid]
    core_med = np.median(core_px, axis=0)
    mad = 1.4826 * np.median(np.abs(core_px - core_med[None, :]), axis=0)
    core_std = np.maximum(mad, np.array([10.0, 5.0, 5.0], dtype=np.float32))
    l_scale = max(core_std[0] * 3.5, 48.0) if is_granular else max(core_std[0] * 2.4, 28.0)

    diff_c = (feat_lab - core_med[None, None, :]) / np.array(
        [l_scale, max(core_std[1] * 2.2, 11.0), max(core_std[2] * 2.2, 11.0)],
        dtype=np.float32,
    )
    sim_core = np.exp(-0.5 * np.sum(diff_c * diff_c, axis=2))

    # Background / concrete floor & wall reference
    bw = max(4, int(0.055 * min(h, w)))
    border = np.zeros((h, w), dtype=bool)
    if is_front:
        border[:bw, :] = True
        border[:, :bw] = True
        border[:, -bw:] = True
    else:
        border[:bw, :] = True
        border[-bw:, :] = True
        border[:, :bw] = True
        border[:, -bw:] = True
    bg_valid = border & (shed_mask == 0)
    if np.count_nonzero(bg_valid) < 30:
        bg_valid = border

    bg_med_comp = np.median(lab_comp[bg_valid], axis=0)
    bg_med_orig = np.median(lab_orig[bg_valid], axis=0)
    bg_spread = float(np.mean(np.std(lab_orig[bg_valid], axis=0)))
    border_uniform = bg_spread < 26.0

    if is_granular:
        diff_bg = lab_comp - bg_med_comp[None, None, :]
        bg_dist = np.linalg.norm(diff_bg[:, :, 1:], axis=2) + 0.35 * np.abs(diff_bg[:, :, 0])
    else:
        bg_dist = np.linalg.norm(lab_orig - bg_med_orig[None, None, :], axis=2)
    bg_norm = np.clip(bg_dist / max(float(np.percentile(bg_dist, 85)), 16.0), 0.0, 1.0)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if vlm_bbox_hint is not None:
        vy0, vx0, vy1, vx1 = vlm_bbox_hint
        cy_b, cx_b = 0.5 * (vy0 + vy1), 0.5 * (vx0 + vx1)
        ry_b, rx_b = max(0.18, 0.55 * (vy1 - vy0)), max(0.18, 0.55 * (vx1 - vx0))
        prior = np.exp(-0.5 * (((xx / w - cx_b) / rx_b) ** 2 + ((yy / h - cy_b) / ry_b) ** 2))
    else:
        r_c = np.sqrt(((xx / w - 0.5) / 0.52) ** 2 + ((yy / h - 0.5) / 0.52) ** 2)
        prior = np.exp(-0.5 * (r_c ** 2))

    if is_granular and border_uniform:
        fg_score = 0.42 * tex_norm + 0.34 * bg_norm + 0.24 * sim_core
    elif is_granular:
        fg_score = 0.38 * tex_norm + 0.34 * sim_core + 0.28 * bg_norm
    elif border_uniform:
        fg_score = 0.54 * bg_norm + 0.30 * sim_core + 0.16 * prior
    elif is_front:
        x_col_prior = np.exp(-0.5 * ((xx / w - 0.5) / 0.21) ** 2)
        fg_score = 0.44 * bg_norm + 0.26 * sim_core + 0.30 * x_col_prior
    else:
        fg_score = 0.68 * sim_core + 0.32 * prior

    if vlm_bbox_hint is not None:
        fg_score = 0.78 * fg_score + 0.22 * prior

    fg_score[shed_mask > 0] *= 0.08
    if is_front:
        x_wl, x_wr = shed_info["x_wall_left"], shed_info["x_wall_right"]
        if x_wl > 0:
            fg_score[:, :x_wl] = 0.0
        if x_wr < w:
            fg_score[:, x_wr:] = 0.0

    fg_blur = cv2.GaussianBlur(fg_score.astype(np.float32), (7, 7), 0)

    trimap = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    if not border_uniform and not is_granular:
        trimap[fg_blur > 0.50] = cv2.GC_PR_FGD
        sure_fg = max(0.68, float(np.percentile(fg_blur, 85)))
        trimap[(fg_blur >= sure_fg) & (prior > 0.35) & (shed_mask == 0)] = cv2.GC_FGD
        trimap[(shed_mask > 0) | (fg_blur < 0.28) | (prior < 0.08)] = cv2.GC_BGD
    else:
        pr_fg = min(0.45, float(np.percentile(fg_blur, 52)))
        trimap[fg_blur > pr_fg] = cv2.GC_PR_FGD
        sure_fg = max(0.60, float(np.percentile(fg_blur, 80)))
        trimap[(fg_blur >= sure_fg) & (shed_mask == 0)] = cv2.GC_FGD
        sure_bg = min(0.24, float(np.percentile(fg_blur, 22)))
        trimap[(shed_mask > 0) | (fg_blur < sure_bg)] = cv2.GC_BGD

    gc_img = comp_bgr if (is_granular or border_uniform) else bgr
    gc_mask = _run_grabcut(gc_img, trimap)
    gc_mask[shed_mask > 0] = 0
    if is_front:
        if shed_info["x_wall_left"] > 0:
            gc_mask[:, : shed_info["x_wall_left"]] = 0
        if shed_info["x_wall_right"] < w:
            gc_mask[:, shed_info["x_wall_right"] :] = 0

    roi_tuple = (0.20, 0.20, 0.85, 0.80) if is_front else (0.18, 0.18, 0.82, 0.82)
    sand_mask = _pick_primary_component(gc_mask, roi_box=roi_tuple)

    # Trim foreground flat ground apron in front view if pile mask reaches bottom edge
    if is_front:
        ys_s, _ = np.where(sand_mask > 0)
        if ys_s.size > 0 and int(np.percentile(ys_s, 92)) >= int(0.95 * h):
            l_comp = lab_comp[:, :, 0]
            y_lo, y_hi = int(0.68 * h), int(0.92 * h)
            x_wl, x_wr = shed_info["x_wall_left"], shed_info["x_wall_right"]
            row_e = np.mean(
                np.abs(cv2.Sobel(l_comp[y_lo:y_hi, x_wl:x_wr], cv2.CV_32F, 0, 1, ksize=3)),
                axis=1,
            )
            if row_e.size > 0 and float(np.max(row_e)) > 1.0:
                toe_y = y_lo + int(np.argmax(cv2.GaussianBlur(row_e[:, None], (1, 9), 0)[:, 0]))
                if int(0.70 * h) <= toe_y <= int(0.93 * h):
                    sand_mask[toe_y + 1 :, :] = 0

    # Detect cast shadows AFTER isolating sand_mask so sky/object edges never bleed across regions
    shadow_mask, shadow_score = _detect_cast_shadows(
        lab_orig, hsv_orig, shed_mask, sand_mask, is_granular, solar_ctx, is_front
    )

    # Assemble 4-class mutually exclusive pixel map (shed > shadow > sand > concrete_wall_floor)
    class_map = np.full((h, w), CLASS_CONCRETE_WALL_FLOOR, dtype=np.uint8)
    class_map[sand_mask > 0] = CLASS_SAND_AGGREGATE
    # Cast shadows are explicitly marked whether on floor or across pile slopes
    class_map[shadow_mask > 0] = CLASS_CAST_SHADOW
    class_map[shed_mask > 0] = CLASS_SHED_ROOF_TRUSS

    # Ensure outer border smooth low-texture regions are cleanly concrete_wall_floor
    smooth_concrete = (
        (shed_mask == 0)
        & (sand_mask == 0)
        & (shadow_mask == 0)
        & (hsv_orig[:, :, 1] < 45.0)
        & (iso_tex < 14.0)
    )
    class_map[smooth_concrete] = CLASS_CONCRETE_WALL_FLOOR

    fallback_bbox = [0.20, 0.10, 0.88, 0.90] if is_front else [0.15, 0.15, 0.85, 0.85]
    bbox = _mask_to_bbox(sand_mask, fallback_bbox)

    # Material signature inside pile mask
    sand_px = sand_mask > 0
    if np.count_nonzero(sand_px) < 30:
        sand_px = core_valid
    med_a = float(np.median(lab_orig[sand_px, 1]))
    med_b = float(np.median(lab_orig[sand_px, 2]))
    med_l = float(np.median(lab_orig[sand_px, 0]))
    med_s = float(np.median(hsv_orig[sand_px, 1]))
    med_tex = float(np.median(iso_tex[sand_px]))

    # Estimate concrete retaining wall top y_norm in Front view
    wall_detected = False
    if is_front:
        if shed_info["has_linear_trusses"] and np.any(shed_info["y_ceiling"] > 6):
            # Prefer top of concrete side retaining wall / hazard posts if present, else upper shed eave line
            lower_ys, _ = np.where(
                (shed_info["truss_mask"] > 0)
                & (np.arange(h)[:, None] > int(0.25 * h))
                & ((np.arange(w)[None, :] < int(0.16 * w)) | (np.arange(w)[None, :] > int(0.84 * w)))
            )
            if lower_ys.size > 20:
                wall_top_y_norm = float(np.percentile(lower_ys, 5)) / float(h)
            else:
                pos_c = shed_info["y_ceiling"][shed_info["y_ceiling"] > 6]
                wall_top_y_norm = float(np.percentile(pos_c, 15)) / float(h)
            wall_detected = True
        elif vlm_wall_top_y is not None:
            wall_top_y_norm = float(max(0.05, min(0.85, vlm_wall_top_y)))
            wall_detected = bool(vlm_shed_present)
        else:
            # Estimate horizon / retaining wall reference from upper background-to-pile transition
            sky_rows = np.where(np.mean(shed_info["sky_mask"] > 0, axis=1) > 0.15)[0]
            if sky_rows.size > 0:
                wall_top_y_norm = float(np.max(sky_rows)) / float(h)
            else:
                wall_top_y_norm = max(0.15, min(0.55, bbox[0]))
    else:
        wall_top_y_norm = 0.0

    counts = {name: int(np.count_nonzero(class_map == cid)) for cid, name in CLASS_NAMES.items()}
    total_px = float(max(h * w, 1))
    fractions = {name: round(cnt / total_px, 4) for name, cnt in counts.items()}

    return {
        "class_map": class_map,
        "sand_mask": sand_mask,
        "shadow_mask": shadow_mask,
        "shed_mask": shed_mask,
        "bbox": bbox,
        "is_granular": is_granular,
        "has_linear_trusses": shed_info["has_linear_trusses"],
        "wall_detected": wall_detected,
        "wall_top_y_norm": round(float(max(0.0, min(0.95, wall_top_y_norm))), 4),
        "fractions": fractions,
        "shadow_fraction": round(float(np.count_nonzero(shadow_mask > 0)) / total_px, 4),
        "material_stats": {
            "med_l": med_l,
            "med_a": med_a,
            "med_b": med_b,
            "med_s": med_s,
            "med_tex": med_tex,
        },
        "shed_info": shed_info,
    }


def _classify_pile_material(top_res: dict[str, Any], front_res: dict[str, Any]) -> str:
    """Infer concise material label from granular texture and LAB/HSV color stats."""
    is_gran = top_res["is_granular"] or front_res["is_granular"]
    ts = top_res["material_stats"]
    fs = front_res["material_stats"]

    if not is_gran:
        return "smooth_reference_object"

    # Prefer granular view stats if only one view is granular
    stats = ts if top_res["is_granular"] else fs
    b_warm = stats["med_b"] - 128.0
    a_warm = stats["med_a"] - 128.0
    sat = stats["med_s"]
    lum = stats["med_l"]

    if b_warm > 14.0 and sat > 38.0:
        return "golden_construction_sand"
    if b_warm > 6.0 and a_warm > 2.0:
        return "natural_river_sand"
    if sat < 24.0 and lum < 155.0:
        return "crushed_gray_aggregate"
    if sat < 28.0:
        return "light_limestone_aggregate"
    return "mixed_sand_aggregate"


def _describe_shadow_regions(shadow_mask: np.ndarray, view_label: str) -> list[str]:
    """Summarize spatial locations of major cast shadow regions in a view."""
    h, w = shadow_mask.shape[:2]
    total = float(max(h * w, 1))
    num_cc, _, stats, centroids = cv2.connectedComponentsWithStats((shadow_mask > 0).astype(np.uint8))
    regions: list[tuple[int, str]] = []
    for cid in range(1, num_cc):
        area = int(stats[cid, cv2.CC_STAT_AREA])
        if area < 0.008 * total:
            continue
        cx, cy = centroids[cid]
        v_pos = "upper" if cy < 0.36 * h else ("lower" if cy > 0.64 * h else "mid")
        h_pos = "left" if cx < 0.36 * w else ("right" if cx > 0.64 * w else "center")
        pct = 100.0 * area / total
        regions.append((area, f"{view_label} {v_pos}-{h_pos} ({pct:.1f}%)"))
    regions.sort(reverse=True)
    return [label for _, label in regions[:3]]


def _render_semantic_overlay(
    bgr: np.ndarray,
    class_map: np.ndarray,
    sand_mask: np.ndarray,
    bbox: list[float],
    view_title: str,
    mode_tag: str,
    wall_top_y_norm: float | None = None,
    solar_ctx: dict[str, Any] | None = None,
    is_front: bool = False,
) -> np.ndarray:
    """Create semantic class visualization overlay with bbox, wall line, solar cue, and legend."""
    h, w = bgr.shape[:2]
    tint = np.zeros_like(bgr)
    for cid, color in _CLASS_COLORS_BGR.items():
        tint[class_map == cid] = color

    overlay = cv2.addWeighted(bgr, 0.58, tint, 0.42, 0)

    cnts, _ = cv2.findContours(sand_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if cnts:
        cv2.drawContours(overlay, cnts, -1, (0, 255, 255), 2, cv2.LINE_AA)

    y0, x0, y1, x1 = bbox
    px0, py0 = int(round(x0 * w)), int(round(y0 * h))
    px1, py1 = int(round(x1 * w)), int(round(y1 * h))
    cv2.rectangle(overlay, (px0, py0), (px1, py1), (255, 255, 0), 2, cv2.LINE_AA)

    if is_front and wall_top_y_norm is not None and 0.04 < wall_top_y_norm < 0.90:
        wy = int(round(wall_top_y_norm * h))
        cv2.line(overlay, (0, wy), (w - 1, wy), (60, 140, 255), 2, cv2.LINE_AA)
        lbl = f"Wall/Horizon y={wall_top_y_norm:.2f}"
        (tw, th), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)
        ty = max(24, wy - 6)
        cv2.rectangle(overlay, (8, ty - th - 4), (16 + tw, ty + 4), (20, 24, 30), -1)
        cv2.putText(
            overlay,
            lbl,
            (12, ty),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            (95, 185, 255),
            1,
            cv2.LINE_AA,
        )

    # Top header banner
    banner_h = max(28, int(0.055 * h))
    cv2.rectangle(overlay, (0, 0), (w, banner_h), (24, 28, 36), -1)
    cv2.putText(
        overlay,
        f"{view_title} | {mode_tag}",
        (10, int(0.70 * banner_h)),
        cv2.FONT_HERSHEY_SIMPLEX,
        max(0.42, min(0.60, w / 1100.0)),
        (240, 245, 250),
        1,
        cv2.LINE_AA,
    )

    # Solar shadow arrow badge on Top View
    if not is_front and solar_ctx and solar_ctx.get("is_daylight") and solar_ctx.get("shadow_dx") is not None:
        try:
            sdx = float(solar_ctx["shadow_dx"])
            sdy = float(solar_ctx["shadow_dy"])
            mag = math.hypot(sdx, sdy)
            if mag > 1e-5:
                cx_a, cy_a = max(36, w - 40), banner_h + 28
                cv2.circle(overlay, (cx_a, cy_a), 20, (24, 28, 36), -1)
                cv2.circle(overlay, (cx_a, cy_a), 20, (200, 180, 90), 1)
                ex = int(round(cx_a + (sdx / mag) * 14))
                ey = int(round(cy_a + (sdy / mag) * 14))
                cv2.arrowedLine(overlay, (cx_a, cy_a), (ex, ey), (220, 120, 255), 2, tipLength=0.35)
                cv2.putText(
                    overlay,
                    "SHD",
                    (cx_a - 14, cy_a + 32),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.34,
                    (220, 180, 255),
                    1,
                    cv2.LINE_AA,
                )
        except (TypeError, ValueError):
            pass

    # Compact bottom legend bar
    leg_h = max(24, int(0.05 * h))
    cv2.rectangle(overlay, (0, h - leg_h), (w, h), (20, 24, 30), -1)
    items = [
        ("Sand", _CLASS_COLORS_BGR[CLASS_SAND_AGGREGATE]),
        ("Shadow", _CLASS_COLORS_BGR[CLASS_CAST_SHADOW]),
        ("Wall/Floor", _CLASS_COLORS_BGR[CLASS_CONCRETE_WALL_FLOOR]),
        ("Shed/Sky", _CLASS_COLORS_BGR[CLASS_SHED_ROOF_TRUSS]),
    ]
    step_x = max(54, (w - 16) // 4)
    y_txt = h - max(6, int(0.28 * leg_h))
    font_s = max(0.32, min(0.46, w / 1250.0))
    for i, (label, col) in enumerate(items):
        bx = 8 + i * step_x
        if bx + 48 > w:
            break
        cv2.rectangle(overlay, (bx, h - leg_h + 6), (bx + 10, h - 6), col, -1)
        cv2.putText(
            overlay,
            label,
            (bx + 14, y_txt),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_s,
            (235, 240, 245),
            1,
            cv2.LINE_AA,
        )
    return overlay


def _extract_json_from_text(raw_text: str) -> dict[str, Any]:
    """Parse strict JSON from model text, handling code fences or surrounding prose."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty VLM response text.")
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Could not extract JSON object from VLM output.")


def _build_vlm_prompt(solar_ctx: dict[str, Any] | None) -> str:
    """Build strict JSON-schema prompt describing Top + Front images and solar context."""
    solar_note = "No geospatial solar metadata provided."
    if solar_ctx and isinstance(solar_ctx, dict):
        solar_note = (
            f"Solar context: elevation={solar_ctx.get('solar_elevation_deg')} deg, "
            f"azimuth={solar_ctx.get('solar_azimuth_deg')} deg, "
            f"lighting={solar_ctx.get('lighting_condition')}, "
            f"top-view shadow cast direction=(dx={solar_ctx.get('shadow_dx')}, dy={solar_ctx.get('shadow_dy')})."
        )
    return (
        "You are an expert construction materials and 3D computer-vision analyst. "
        "Image 1 is the TOP VIEW and Image 2 is the FRONT VIEW of a sand/aggregate pile "
        "or stockpile bay (sometimes inside a concrete shed with roof trusses, retaining walls, and shadows).\n"
        f"{solar_note}\n"
        "Distinguish: (1) sand/aggregate pile, (2) cast shadows, (3) concrete retaining walls, "
        "(4) shed roof/trusses/sky, and (5) concrete/ground floor.\n"
        "Respond ONLY with a single valid JSON object containing these exact keys:\n"
        "{\n"
        '  "top_pile_bbox": [ymin, xmin, ymax, xmax],\n'
        '  "front_pile_bbox": [ymin, xmin, ymax, xmax],\n'
        '  "front_wall_top_y_norm": float,\n'
        '  "estimated_height_to_wall_ratio": float,\n'
        '  "shadow_regions": [str],\n'
        '  "pile_material": str,\n'
        '  "shed_present": bool,\n'
        '  "concrete_walls_present": bool,\n'
        '  "confidence": float,\n'
        '  "reasoning": str\n'
        "}\n"
        "Rules: All bbox coordinates and front_wall_top_y_norm MUST be normalized floats in [0.0, 1.0] "
        "(0=top/left, 1=bottom/right). estimated_height_to_wall_ratio is pile peak height divided by "
        "concrete retaining wall height (typical 0.3 to 2.0)."
    )


def _http_post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
    """Execute HTTP POST JSON request with urllib.request."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _probe_ollama(base_url: str) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Query Ollama /api/tags and /api/ps to find vision models and VRAM status."""
    tags_req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
    with urllib.request.urlopen(tags_req, timeout=1.0) as resp:
        tags_data = json.loads(resp.read().decode("utf-8"))

    models = tags_data.get("models") or []
    vision_models: list[str] = []
    for m in models:
        name = str(m.get("name") or m.get("model") or "").strip()
        if not name:
            continue
        caps = [str(c).lower() for c in (m.get("capabilities") or [])]
        low = name.lower()
        if "vision" in caps or any(h in low for h in _VISION_MODEL_HINTS):
            vision_models.append(name)

    ps_info: dict[str, dict[str, Any]] = {}
    try:
        ps_req = urllib.request.Request(f"{base_url}/api/ps", method="GET")
        with urllib.request.urlopen(ps_req, timeout=1.0) as resp:
            ps_data = json.loads(resp.read().decode("utf-8"))
        for m in ps_data.get("models") or []:
            name = str(m.get("name") or m.get("model") or "").strip()
            if name:
                ps_info[name] = m
    except Exception:
        pass
    return vision_models, ps_info


def _call_ollama_vlm(
    top_bgr: np.ndarray,
    front_bgr: np.ndarray,
    solar_ctx: dict[str, Any] | None,
    base_url: str,
    model_name: str | None,
    timeout: float,
    auto_mode: bool,
) -> tuple[dict[str, Any], str]:
    """Call local Ollama vision endpoint and return (parsed_json, model_used)."""
    global _ollama_auto_skip_until
    if auto_mode and time.monotonic() < _ollama_auto_skip_until:
        raise TimeoutError("Ollama auto-probe in cooldown after previous CPU latency timeout.")

    try:
        vision_models, ps_info = _probe_ollama(base_url)
    except Exception as exc:
        if auto_mode:
            _ollama_auto_skip_until = time.monotonic() + _OLLAMA_AUTO_COOLDOWN_S
        raise exc
    if not vision_models and not model_name:
        raise RuntimeError("No vision-capable model found on local Ollama.")

    chosen = model_name or vision_models[0]
    if auto_mode and chosen in ps_info:
        total_sz = float(ps_info[chosen].get("size") or 0.0)
        vram_sz = float(ps_info[chosen].get("size_vram") or 0.0)
        if total_sz > 2e9 and vram_sz < 0.5 * total_sz:
            _ollama_auto_skip_until = time.monotonic() + _OLLAMA_AUTO_COOLDOWN_S
            raise TimeoutError(
                f"Ollama model '{chosen}' is mostly CPU-resident ({vram_sz / 1e6:.0f} MB VRAM / "
                f"{total_sz / 1e9:.1f} GB total); skipped in auto mode."
            )

    top_b64 = _encode_jpeg_b64(top_bgr, _VLM_MAX_DIM_OLLAMA, quality=75)
    front_b64 = _encode_jpeg_b64(front_bgr, _VLM_MAX_DIM_OLLAMA, quality=75)
    payload = {
        "model": chosen,
        "stream": False,
        "think": False,
        "format": "json",
        "messages": [
            {
                "role": "user",
                "content": _build_vlm_prompt(solar_ctx),
                "images": [top_b64, front_b64],
            }
        ],
        "options": {"num_ctx": 2048, "temperature": 0.1, "num_predict": 320},
    }
    try:
        resp = _http_post_json(f"{base_url}/api/chat", payload, headers={}, timeout=timeout)
    except Exception as exc:
        if auto_mode:
            _ollama_auto_skip_until = time.monotonic() + _OLLAMA_AUTO_COOLDOWN_S
        raise exc

    msg = resp.get("message") or {}
    raw_text = str(msg.get("content") or resp.get("response") or "")
    return _extract_json_from_text(raw_text), chosen


def _call_gemini_vlm(
    top_bgr: np.ndarray,
    front_bgr: np.ndarray,
    solar_ctx: dict[str, Any] | None,
    api_key: str,
    model_name: str | None,
    timeout: float = 20.0,
) -> tuple[dict[str, Any], str]:
    """Call Google Gemini Vision generateContent REST endpoint."""
    chosen = model_name or "gemini-2.5-flash"
    top_b64 = _encode_jpeg_b64(top_bgr, _VLM_MAX_DIM_CLOUD, quality=82)
    front_b64 = _encode_jpeg_b64(front_bgr, _VLM_MAX_DIM_CLOUD, quality=82)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{chosen}:generateContent?key={api_key}"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": _build_vlm_prompt(solar_ctx)},
                    {"inline_data": {"mime_type": "image/jpeg", "data": top_b64}},
                    {"inline_data": {"mime_type": "image/jpeg", "data": front_b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "maxOutputTokens": 600,
        },
    }
    resp = _http_post_json(url, payload, headers={}, timeout=timeout)
    candidates = resp.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    raw_text = "".join(str(p.get("text") or "") for p in parts)
    return _extract_json_from_text(raw_text), chosen


def _call_openai_vlm(
    top_bgr: np.ndarray,
    front_bgr: np.ndarray,
    solar_ctx: dict[str, Any] | None,
    api_key: str,
    base_url: str,
    model_name: str | None,
    timeout: float = 20.0,
) -> tuple[dict[str, Any], str]:
    """Call OpenAI-compatible Vision Chat Completions REST endpoint."""
    chosen = model_name or "gpt-4o-mini"
    top_b64 = _encode_jpeg_b64(top_bgr, _VLM_MAX_DIM_CLOUD, quality=82)
    front_b64 = _encode_jpeg_b64(front_bgr, _VLM_MAX_DIM_CLOUD, quality=82)
    endpoint = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": chosen,
        "temperature": 0.1,
        "max_tokens": 600,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _build_vlm_prompt(solar_ctx)},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{top_b64}"}},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{front_b64}"}},
                ],
            }
        ],
    }
    resp = _http_post_json(
        endpoint,
        payload,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=timeout,
    )
    choices = resp.get("choices") or []
    msg = (choices[0].get("message") or {}) if choices else {}
    raw_text = str(msg.get("content") or "")
    return _extract_json_from_text(raw_text), chosen


def _resize_mask_back(mask_u8: np.ndarray, target_hw: tuple[int, int]) -> np.ndarray:
    """Resize binary or class-label uint8 mask back to original image (H, W)."""
    th, tw = target_hw
    if mask_u8.shape[0] == th and mask_u8.shape[1] == tw:
        return mask_u8
    return cv2.resize(mask_u8, (tw, th), interpolation=cv2.INTER_NEAREST)


def analyze_scene_with_vlm(
    top_img: np.ndarray,
    front_img: np.ndarray,
    solar_ctx: dict[str, Any] | None = None,
    provider: str = "auto",
    model: str | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Analyze Top and Front pile images with a live VLM or deterministic semantic CV fallback.

    Args:
        top_img: Top-view BGR uint8 image array.
        front_img: Front-view BGR uint8 image array.
        solar_ctx: Optional dictionary from ``geospatial_solar.compute_solar_context``.
        provider: ``"auto"``, ``"ollama"``, ``"gemini"``, ``"openai"``, or ``"semantic_cv"``.
        model: Optional model override for the chosen VLM backend.
        api_key: Optional API key for Gemini/OpenAI (never persisted or returned).

    Returns:
        Dictionary containing ``provider_used``, ``mode`` (``"vlm"`` or ``"semantic_cv"``),
        ``top_pile_bbox``, ``front_pile_bbox``, ``front_wall_top_y_norm``,
        ``estimated_height_to_wall_ratio``, ``shadow_fraction_top``, ``shadow_fraction_front``,
        uint8 masks (``top_sand_mask``, ``front_sand_mask``, ``top_shadow_mask``,
        ``front_shadow_mask``, ``top_shed_mask``, ``front_shed_mask``),
        ``top_class_map``, ``front_class_map``, ``top_overlay``, ``front_overlay``,
        ``reasoning``, and JSON-safe ``summary``.
    """
    top_bgr = _ensure_bgr(top_img, "top_img")
    front_bgr = _ensure_bgr(front_img, "front_img")
    orig_top_hw = top_bgr.shape[:2]
    orig_front_hw = front_bgr.shape[:2]

    top_proc, _ = _resize_max(top_bgr, _MAX_CV_DIM)
    front_proc, _ = _resize_max(front_bgr, _MAX_CV_DIM)

    dotenv = _load_dotenv_candidates()
    prov = _normalize_provider_name(provider)

    # Resolve credentials without ever hardcoding secrets
    clean_api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
    gemini_key = clean_api_key if (prov == "gemini" or (clean_api_key and not clean_api_key.startswith("sk-"))) else None
    if gemini_key is None:
        gemini_key = _get_config_value("GEMINI_API_KEY", dotenv) or _get_config_value("GOOGLE_API_KEY", dotenv)

    openai_key = clean_api_key if (prov == "openai" or (clean_api_key and clean_api_key.startswith("sk-"))) else None
    if openai_key is None:
        openai_key = _get_config_value("OPENAI_API_KEY", dotenv)

    openai_base = _get_config_value("OPENAI_BASE_URL", dotenv, "https://api.openai.com/v1") or "https://api.openai.com/v1"
    ollama_url = _normalize_ollama_url(
        _get_config_value("OLLAMA_BASE_URL", dotenv) or _get_config_value("OLLAMA_HOST", dotenv)
    )
    is_serverless = bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or os.environ.get("AWS_EXECUTION_ENV"))

    effective_key_for_hash = clean_api_key or gemini_key or openai_key
    allow_auto_ollama = not (is_serverless and _is_loopback_url(ollama_url))
    cache_prov = f"{prov}:local_ollama" if (prov == "auto" and allow_auto_ollama) else prov
    cache_key = _build_vlm_cache_key(top_proc, front_proc, solar_ctx, cache_prov, model, effective_key_for_hash)
    with _VLM_CACHE_LOCK:
        cached_entry = _VLM_CACHE.get(cache_key)
        if cached_entry is not None:
            _VLM_CACHE.move_to_end(cache_key)
            return _clone_vlm_result(cached_entry, orig_top_hw, orig_front_hw, cache_hit=True)

    vlm_payload: dict[str, Any] | None = None
    provider_used = "semantic_cv"
    model_used: str | None = None
    mode = "semantic_cv"
    fallback_note: str | None = None

    if prov != "semantic_cv":
        attempts: list[str] = []
        if prov == "auto":
            if gemini_key and (not model or "gemini" in model.lower()):
                attempts.append("gemini")
            if openai_key:
                attempts.append("openai")
            # Skip local loopback Ollama probes in AWS Lambda / serverless containers
            # unless a non-loopback OLLAMA_BASE_URL / OLLAMA_HOST is explicitly set.
            if allow_auto_ollama:
                attempts.append("ollama")
        elif prov in {"gemini", "openai", "ollama"}:
            attempts = [prov]
        else:
            fallback_note = f"Unsupported provider '{provider}'; used semantic_cv."

        for cand in attempts:
            try:
                if cand == "gemini":
                    key = clean_api_key or gemini_key
                    if not key:
                        raise RuntimeError("Missing GEMINI_API_KEY / GOOGLE_API_KEY.")
                    vlm_payload, model_used = _call_gemini_vlm(
                        top_proc,
                        front_proc,
                        solar_ctx,
                        api_key=key,
                        model_name=model or _get_config_value("VLM_GEMINI_MODEL", dotenv),
                    )
                    provider_used = "gemini"
                    mode = "vlm"
                    break
                if cand == "openai":
                    key = clean_api_key or openai_key
                    if not key:
                        raise RuntimeError("Missing OPENAI_API_KEY.")
                    vlm_payload, model_used = _call_openai_vlm(
                        top_proc,
                        front_proc,
                        solar_ctx,
                        api_key=key,
                        base_url=openai_base,
                        model_name=model or _get_config_value("VLM_OPENAI_MODEL", dotenv),
                    )
                    provider_used = "openai"
                    mode = "vlm"
                    break
                if cand == "ollama":
                    ollama_timeout = float(_get_config_value("VLM_OLLAMA_TIMEOUT", dotenv, "9.0" if prov == "auto" else "90.0") or "9.0")
                    vlm_payload, model_used = _call_ollama_vlm(
                        top_proc,
                        front_proc,
                        solar_ctx,
                        base_url=ollama_url,
                        model_name=model or _get_config_value("VLM_OLLAMA_MODEL", dotenv),
                        timeout=ollama_timeout,
                        auto_mode=(prov == "auto"),
                    )
                    provider_used = "ollama"
                    mode = "vlm"
                    break
            except Exception as exc:
                # Keep fallback_note quiet in auto mode when optional local Ollama is absent,
                # while surfacing failures for explicitly chosen providers or configured cloud keys.
                if prov != "auto" or cand in {"gemini", "openai"}:
                    fallback_note = f"{cand} unavailable ({type(exc).__name__}: {str(exc)[:140]})"
                continue

    # Parse VLM hints if live VLM succeeded
    vlm_top_bbox: list[float] | None = None
    vlm_front_bbox: list[float] | None = None
    vlm_wall_top: float | None = None
    vlm_shed_present: bool | None = None
    if vlm_payload is not None:
        vlm_top_bbox = _clamp_bbox(vlm_payload.get("top_pile_bbox"), [0.15, 0.15, 0.85, 0.85])
        vlm_front_bbox = _clamp_bbox(vlm_payload.get("front_pile_bbox"), [0.20, 0.10, 0.88, 0.90])
        try:
            wt = float(vlm_payload.get("front_wall_top_y_norm"))
            if math.isfinite(wt) and 0.0 <= wt <= 0.95:
                vlm_wall_top = round(wt, 4)
        except (TypeError, ValueError):
            vlm_wall_top = None
        if isinstance(vlm_payload.get("shed_present"), bool):
            vlm_shed_present = vlm_payload["shed_present"]

    # Always generate crisp pixel-level semantic class maps & masks (guided by VLM if available)
    top_cv = _segment_semantic_view(
        top_proc,
        is_front=False,
        solar_ctx=solar_ctx,
        vlm_bbox_hint=vlm_top_bbox,
    )
    front_cv = _segment_semantic_view(
        front_proc,
        is_front=True,
        solar_ctx=solar_ctx,
        vlm_bbox_hint=vlm_front_bbox,
        vlm_wall_top_y=vlm_wall_top,
        vlm_shed_present=vlm_shed_present,
    )

    top_bbox = vlm_top_bbox if vlm_top_bbox is not None else top_cv["bbox"]
    front_bbox = vlm_front_bbox if vlm_front_bbox is not None else front_cv["bbox"]
    wall_top_y = vlm_wall_top if vlm_wall_top is not None else front_cv["wall_top_y_norm"]

    # Height-to-wall ratio
    pile_h_norm = max(0.03, front_bbox[2] - front_bbox[0])
    wall_h_norm = max(0.08, front_bbox[2] - wall_top_y)
    cv_hw_ratio = round(max(0.15, min(2.8, pile_h_norm / wall_h_norm)), 3)
    hw_ratio = cv_hw_ratio
    if vlm_payload is not None:
        try:
            raw_ratio = float(vlm_payload.get("estimated_height_to_wall_ratio"))
            if math.isfinite(raw_ratio) and 0.05 <= raw_ratio <= 4.0:
                hw_ratio = round(raw_ratio, 3)
        except (TypeError, ValueError):
            pass

    pile_material = _classify_pile_material(top_cv, front_cv)
    if vlm_payload is not None and isinstance(vlm_payload.get("pile_material"), str) and vlm_payload["pile_material"].strip():
        pile_material = vlm_payload["pile_material"].strip()

    cv_shadows = _describe_shadow_regions(top_cv["shadow_mask"], "Top") + _describe_shadow_regions(
        front_cv["shadow_mask"], "Front"
    )
    shadow_regions: list[str] = cv_shadows
    if vlm_payload is not None and isinstance(vlm_payload.get("shadow_regions"), list):
        cleaned_sr = [str(s).strip() for s in vlm_payload["shadow_regions"] if str(s).strip()]
        if cleaned_sr:
            shadow_regions = cleaned_sr

    shed_detected = bool(
        top_cv["has_linear_trusses"]
        or front_cv["has_linear_trusses"]
        or front_cv["fractions"]["shed_roof_truss"] > 0.04
        or (vlm_shed_present is True)
    )
    walls_detected = bool(
        front_cv["wall_detected"]
        or front_cv["fractions"]["concrete_wall_floor"] > 0.10
        or (vlm_payload.get("concrete_walls_present") if isinstance(vlm_payload, dict) else False)
    )

    confidence = 0.84 if (top_cv["is_granular"] or front_cv["is_granular"]) else 0.72
    if mode == "vlm" and vlm_payload is not None:
        try:
            c_vlm = float(vlm_payload.get("confidence"))
            if math.isfinite(c_vlm) and 0.0 <= c_vlm <= 1.0:
                confidence = round(c_vlm, 3)
        except (TypeError, ValueError):
            confidence = 0.86

    # Build reasoning text
    if mode == "vlm" and vlm_payload is not None and str(vlm_payload.get("reasoning") or "").strip():
        reasoning = str(vlm_payload["reasoning"]).strip()
    else:
        solar_txt = ""
        if solar_ctx and solar_ctx.get("is_daylight"):
            solar_txt = (
                f" Solar context ({solar_ctx.get('lighting_condition')}, "
                f"elev {solar_ctx.get('solar_elevation_deg')} deg) guided shadow-cast separation."
            )
        shed_txt = (
            "Shed roof trusses/sky glare were masked out above the retaining horizon."
            if shed_detected
            else "No overhead shed trusses detected; bright sky/border clutter masked."
        )
        fb_txt = f" Fallback note: {fallback_note}." if fallback_note else ""
        reasoning = (
            f"Semantic CV classified '{pile_material}' occupying Top bbox {top_bbox} "
            f"({top_cv['fractions']['sand_aggregate']*100:.1f}% sand, "
            f"{top_cv['shadow_fraction']*100:.1f}% cast shadow) and Front bbox {front_bbox} "
            f"({front_cv['fractions']['sand_aggregate']*100:.1f}% sand, "
            f"{front_cv['shadow_fraction']*100:.1f}% cast shadow) with height-to-wall ratio "
            f"{hw_ratio:.2f}. {shed_txt}{solar_txt}{fb_txt}"
        )

    mode_tag = f"VLM: {provider_used} ({model_used})" if mode == "vlm" else "Semantic CV"
    top_overlay = _render_semantic_overlay(
        top_proc,
        top_cv["class_map"],
        top_cv["sand_mask"],
        top_bbox,
        "Top Semantic Map",
        mode_tag,
        wall_top_y_norm=None,
        solar_ctx=solar_ctx,
        is_front=False,
    )
    front_overlay = _render_semantic_overlay(
        front_proc,
        front_cv["class_map"],
        front_cv["sand_mask"],
        front_bbox,
        "Front Semantic Map",
        mode_tag,
        wall_top_y_norm=wall_top_y,
        solar_ctx=solar_ctx,
        is_front=True,
    )

    summary = {
        "provider_used": provider_used,
        "model_used": model_used,
        "mode": mode,
        "pile_material": pile_material,
        "confidence": confidence,
        "top_pile_bbox": top_bbox,
        "front_pile_bbox": front_bbox,
        "front_wall_top_y_norm": wall_top_y,
        "estimated_height_to_wall_ratio": hw_ratio,
        "shadow_fraction_top": top_cv["shadow_fraction"],
        "shadow_fraction_front": front_cv["shadow_fraction"],
        "shadow_regions": shadow_regions,
        "shed_detected": shed_detected,
        "concrete_walls_detected": walls_detected,
        "top_class_fractions": top_cv["fractions"],
        "front_class_fractions": front_cv["fractions"],
        "reasoning": reasoning,
        "fallback_note": fallback_note,
    }

    result_entry = {
        "provider_used": provider_used,
        "model_used": model_used,
        "mode": mode,
        "top_pile_bbox": top_bbox,
        "front_pile_bbox": front_bbox,
        "front_wall_top_y_norm": wall_top_y,
        "estimated_height_to_wall_ratio": hw_ratio,
        "shadow_fraction_top": top_cv["shadow_fraction"],
        "shadow_fraction_front": front_cv["shadow_fraction"],
        "top_sand_mask": _resize_mask_back(top_cv["sand_mask"], orig_top_hw),
        "front_sand_mask": _resize_mask_back(front_cv["sand_mask"], orig_front_hw),
        "top_shadow_mask": _resize_mask_back(top_cv["shadow_mask"], orig_top_hw),
        "front_shadow_mask": _resize_mask_back(front_cv["shadow_mask"], orig_front_hw),
        "top_shed_mask": _resize_mask_back(top_cv["shed_mask"], orig_top_hw),
        "front_shed_mask": _resize_mask_back(front_cv["shed_mask"], orig_front_hw),
        "top_class_map": _resize_mask_back(top_cv["class_map"], orig_top_hw),
        "front_class_map": _resize_mask_back(front_cv["class_map"], orig_front_hw),
        "top_overlay": top_overlay,
        "front_overlay": front_overlay,
        "pile_material": pile_material,
        "shadow_regions": shadow_regions,
        "confidence": confidence,
        "reasoning": reasoning,
        "summary": summary,
    }
    with _VLM_CACHE_LOCK:
        _VLM_CACHE[cache_key] = result_entry
        _VLM_CACHE.move_to_end(cache_key)
        while len(_VLM_CACHE) > _VLM_CACHE_MAX:
            _VLM_CACHE.popitem(last=False)

    return _clone_vlm_result(result_entry, orig_top_hw, orig_front_hw, cache_hit=False)
