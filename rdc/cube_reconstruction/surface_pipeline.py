"""Surface-based 3D pile reconstruction, VLM/solar fusion, and 7-stage CV pipeline.

Processes top-view and front-view images of sand/aggregate piles inside rectangular
construction shed bays (or open stockpiles):
1. Runs geospatial solar ephemeris (``geospatial_solar``) when GPS/timestamp metadata
   are provided so directional sunlight & cast-shadow vectors inform wave reconstruction.
2. Runs VLM / semantic CV scene analysis (``vlm_analyzer``) to explicitly separate
   sand/aggregate, cast shadows, concrete retaining walls/floor, and shed trusses/sky.
3. Compensates hard diagonal shed shadows via solar-aware bilateral Retinex + CLAHE.
4. Computes valid-region bilateral Otsu sand thresholding and adaptive Canny edges
   (``_compute_sand_otsu_and_canny``) for clean stockpile boundary and wave isolation.
5. Extracts multi-scale wave-ridge crests, Sobel gradient energy, and directional
   shape-from-shading height undulations (``estimate_shading_height_delta``).
6. Calibrates real metric 3D bay coordinates ``(X, Y, Z)`` using ``bay_width_m`` x
   ``bay_length_m`` (or calibrated ``scale_factor``), Front-view width matching,
   optional ``wall_height_m`` / wall points, 4-corner homography, N-point polygon /
   height-pin / front-crest / floor-line annotations, and perspective/repose bounds.
7. Produces 7 WebP/JPEG inspection stages, an optional 1:1:1 metric-proportioned 3D
   surface PNG, a 40x40 ``surface_mesh``, and JSON-safe telemetry summaries.
"""

from __future__ import annotations

import base64
from collections import OrderedDict
import hashlib
import io
import json
import math
import threading
from typing import Any

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource, Normalize
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from scipy.ndimage import gaussian_filter, gaussian_filter1d, median_filter

try:
    from . import geospatial_solar, vlm_analyzer
except ImportError:
    import geospatial_solar  # type: ignore[no-redef]
    import vlm_analyzer  # type: ignore[no-redef]


_MAX_PROC_DIM = 800
_PREVIEW_MAX_DIM = 520
_PREVIEW_QUALITY = 82
_GRID_NX = 80
_GRID_NY = 80
_MESH_NX = 40
_MESH_NY = 40
_SURFACE_CACHE_MAX = 16
_SURFACE_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_SURFACE_CACHE_LOCK = threading.Lock()


def _encode_png_data_uri(bgr_img: np.ndarray) -> str:
    """Encode a BGR (or grayscale) OpenCV image as a base64 PNG data URI."""
    ok, buf = cv2.imencode(".png", bgr_img)
    if not ok:
        raise RuntimeError("Failed to encode image to PNG.")
    encoded = base64.b64encode(buf.tobytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _encode_preview_data_uri(
    bgr_img: np.ndarray,
    max_dim: int = _PREVIEW_MAX_DIM,
    quality: int = _PREVIEW_QUALITY,
) -> str:
    """Downscale and encode a layer preview as compact WebP (fallback JPEG) data URI."""
    h, w = bgr_img.shape[:2]
    longest = max(h, w)
    if longest > max_dim:
        scale = max_dim / float(longest)
        nw = max(16, int(round(w * scale)))
        nh = max(16, int(round(h * scale)))
        thumb = cv2.resize(bgr_img, (nw, nh), interpolation=cv2.INTER_AREA)
    else:
        thumb = bgr_img

    ok, buf = cv2.imencode(".webp", thumb, [int(cv2.IMWRITE_WEBP_QUALITY), int(quality)])
    if ok:
        encoded = base64.b64encode(buf.tobytes()).decode("ascii")
        return f"data:image/webp;base64,{encoded}"

    ok_jpg, buf_jpg = cv2.imencode(".jpg", thumb, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok_jpg:
        return _encode_png_data_uri(thumb)
    encoded_jpg = base64.b64encode(buf_jpg.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded_jpg}"


def _ensure_bgr(img: np.ndarray, name: str) -> np.ndarray:
    """Validate an input image array and normalize it to 3-channel BGR uint8."""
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


def _resize_for_processing(img: np.ndarray, max_dim: int = _MAX_PROC_DIM) -> tuple[np.ndarray, float]:
    """Downscale large images for fast CV processing, returning (resized, downscale_ratio)."""
    h, w = img.shape[:2]
    longest = max(h, w)
    if longest <= max_dim:
        return img.copy(), 1.0
    ratio = max_dim / float(longest)
    new_w = max(16, int(round(w * ratio)))
    new_h = max(16, int(round(h * ratio)))
    resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return resized, ratio


def _parse_pos_float(val: Any) -> float | None:
    """Parse a strictly positive finite float, or return None."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str) and not val.strip():
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if (math.isfinite(num) and num > 0.0) else None


def _parse_finite_float(val: Any) -> float | None:
    """Parse any finite float, or return None."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str) and not val.strip():
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _get_first(mapping: dict[str, Any], *keys: str) -> Any:
    """Return the first non-None value from mapping matching any candidate key."""
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _resolve_solar_context(geospatial: dict[str, Any] | None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Resolve raw geospatial inputs or a precomputed solar_ctx into (solar_ctx_for_cv, json_safe_summary)."""
    unavailable = {
        "available": False,
        "source": "none",
        "lighting_condition": "not_provided",
        "is_daylight": None,
        "solar_elevation_deg": None,
        "solar_azimuth_deg": None,
        "relative_sun_angle_deg": None,
        "sun_dx": 0.0,
        "sun_dy": 0.0,
        "sun_direction_2d": [0.0, 0.0],
        "shadow_dx": 0.0,
        "shadow_dy": 0.0,
        "shadow_direction_2d": [0.0, 0.0],
        "note": "No GPS/timestamp provided; solar-directional SfS disabled.",
    }
    if not geospatial or not isinstance(geospatial, dict):
        return None, unavailable

    # Accept an already-computed solar_context dict directly
    if (
        _parse_finite_float(geospatial.get("solar_elevation_deg")) is not None
        and _parse_finite_float(geospatial.get("sun_dx")) is not None
        and _parse_finite_float(geospatial.get("sun_dy")) is not None
    ):
        out = dict(geospatial)
        out["available"] = True
        out.setdefault("source", "precomputed")
        return out, out

    lat = _parse_finite_float(_get_first(geospatial, "latitude", "lat"))
    lon = _parse_finite_float(_get_first(geospatial, "longitude", "lon", "lng"))
    ts_raw = _get_first(geospatial, "capture_time", "captureTime", "timestamp_iso", "timestamp")
    bay_az = _parse_finite_float(_get_first(geospatial, "bay_azimuth_deg", "bay_azimuth", "bayAzimuth"))
    if bay_az is None:
        bay_az = 0.0

    if lat is None or lon is None or not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        return None, unavailable

    ts_str = str(ts_raw).strip() if ts_raw is not None else ""
    ts_assumed = False
    if not ts_str:
        ts_str = "2025-04-23T12:00:00"
        ts_assumed = True

    try:
        ctx = geospatial_solar.compute_solar_context(
            latitude=lat,
            longitude=lon,
            timestamp_iso=ts_str,
            bay_azimuth_deg=bay_az,
        )
    except ValueError as exc:
        err_summary = dict(unavailable)
        err_summary["note"] = f"Invalid geospatial parameters ({exc}); solar-directional SfS skipped."
        return None, err_summary

    out = dict(ctx)
    out["available"] = True
    out["source"] = str(_get_first(geospatial, "source") or ("exif_or_manual" if not ts_assumed else "lat_lon_default_noon"))
    if ts_assumed:
        out["timestamp_assumed"] = True
    return ctx, out


def _resize_mask_to(mask: np.ndarray | None, target_hw: tuple[int, int]) -> np.ndarray:
    """Resize an optional uint8 mask cleanly to (target_h, target_w)."""
    th, tw = target_hw
    if mask is None or not isinstance(mask, np.ndarray) or mask.size == 0:
        return np.zeros((th, tw), dtype=np.uint8)
    m = mask[:, :, 0] if mask.ndim == 3 else mask
    if m.shape[:2] == (th, tw):
        return (m > 0).astype(np.uint8) * 255
    resized = cv2.resize((m > 0).astype(np.uint8) * 255, (tw, th), interpolation=cv2.INTER_NEAREST)
    return (resized > 0).astype(np.uint8) * 255


def _compute_texture_features(l_chan: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute fine isotropic granular texture and directional gradient energies."""
    l_f = l_chan.astype(np.float32)
    gx = np.abs(cv2.Sobel(l_f, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(l_f, cv2.CV_32F, 0, 1, ksize=3))

    k_tex = max(9, (min(l_chan.shape) // 45) | 1)
    ex = cv2.GaussianBlur(gx, (k_tex, k_tex), 0)
    ey = cv2.GaussianBlur(gy, (k_tex, k_tex), 0)

    iso_tex = np.minimum(ex, ey)
    aniso_vert = ex / (ex + ey + 4.0)
    return iso_tex, aniso_vert, (ex + ey) * 0.5


def _detect_shed_and_sky_regions(
    bgr_orig: np.ndarray,
    is_front: bool,
    vlm_shed_mask: np.ndarray | None = None,
    vlm_sand_mask: np.ndarray | None = None,
    vlm_wall_top_y_norm: float | None = None,
    vlm_shed_present: bool = False,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Detect shed roof trusses, bright sky, yellow steel beams, and side concrete walls."""
    h, w = bgr_orig.shape[:2]
    lab = cv2.cvtColor(bgr_orig, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(bgr_orig, cv2.COLOR_BGR2HSV).astype(np.float32)
    l_orig, a_orig, b_orig = cv2.split(lab)
    h_hsv, s_hsv, v_hsv = cv2.split(hsv)

    iso_tex, aniso_vert, grad_energy = _compute_texture_features(l_orig.astype(np.uint8))

    # 1) Bright sky / roof-eave glare (low saturation, high brightness, low texture)
    if is_front:
        bright_low_sat = ((v_hsv > 205) | (l_orig > 208)) & (s_hsv < 45) & (grad_energy < 22.0)
    else:
        bright_low_sat = (
            (v_hsv > 234)
            & (l_orig > 230)
            & (s_hsv < 26)
            & (np.abs(a_orig - 128.0) < 8.0)
            & (np.abs(b_orig - 128.0) < 12.0)
            & (grad_energy < 20.0)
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
            upper_sky_slit = (
                float(np.mean(ys_c)) < 0.45 * h
                and area > int(0.0015 * h * w)
                and float(np.median(v_hsv[labels == cid])) > 220.0
            )
            if touches_top or upper_sky_slit:
                sky_mask[labels == cid] = 255
    else:
        margin = max(3, int(0.04 * min(h, w)))
        for cid in range(1, num_cc):
            x0, y0, bw, bh, area = stats[cid]
            touches_edge = x0 <= margin or y0 <= margin or (x0 + bw) >= (w - margin) or (y0 + bh) >= (h - margin)
            if touches_edge and area > int(0.006 * h * w):
                sky_mask[labels == cid] = 255

    # 2) Linear yellow-painted shed beams, roof trusses, and hazard posts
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
        line_len = max(18, int(0.035 * max(h, w)))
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

    # 3) Front-view shed ceiling / corrugated back-wall / concrete retaining walls
    shed_wall_mask = np.zeros((h, w), dtype=np.uint8)
    y_ceiling = np.zeros(w, dtype=np.int32)
    x_wall_left = 0
    x_wall_right = w
    wall_top_y_px: int | None = None

    corrugated_upper_frac = float(
        np.mean((s_hsv[: int(0.38 * h), :] < 34.0) & (aniso_vert[: int(0.38 * h), :] > 0.67) & (iso_tex[: int(0.38 * h), :] < 11.0))
    )
    shed_engaged = is_front and (has_linear_trusses or (vlm_shed_present and corrugated_upper_frac > 0.14))

    if shed_engaged:
        corrugated_or_metal = (s_hsv < 38.0) & (
            (aniso_vert > 0.64) | (iso_tex < float(np.percentile(iso_tex, 35)) + 1.5)
        )
        non_pile_top = (sky_mask > 0) | (truss_mask > 0) | (
            corrugated_or_metal & (np.arange(h)[:, None] < int(0.58 * h))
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
                shed_wall_mask[: y_ceiling[x], x] = 255

        lower_y0 = int(0.38 * h)
        left_hazard_yx = np.where(truss_mask[lower_y0:, : int(0.16 * w)] > 0)
        if left_hazard_yx[1].size > 20:
            x_wall_left = int(np.percentile(left_hazard_yx[1], 95)) + 4
            shed_wall_mask[:, :x_wall_left] = 255
        right_hazard_yx = np.where(truss_mask[lower_y0:, int(0.84 * w) :] > 0)
        if right_hazard_yx[1].size > 20:
            x_wall_right = int(0.84 * w) + int(np.percentile(right_hazard_yx[1], 5)) - 4
            shed_wall_mask[:, x_wall_right:] = 255

        # Estimate top of concrete retaining walls from side hazard posts or ceiling-to-wall inflection
        hazard_ys = []
        if left_hazard_yx[0].size > 20:
            hazard_ys.append(lower_y0 + float(np.percentile(left_hazard_yx[0], 5)))
        if right_hazard_yx[0].size > 20:
            hazard_ys.append(lower_y0 + float(np.percentile(right_hazard_yx[0], 5)))
        if hazard_ys:
            wall_top_y_px = int(round(np.median(hazard_ys)))
        elif np.any(y_ceiling > 6):
            pos_c = y_ceiling[y_ceiling > 6]
            wall_top_y_px = int(round(np.percentile(pos_c, 18)))

    if wall_top_y_px is None and vlm_wall_top_y_norm is not None and 0.04 < vlm_wall_top_y_norm < 0.85:
        wall_top_y_px = int(round(vlm_wall_top_y_norm * h))

    # Merge VLM shed/sky/truss mask cleanly while protecting confirmed sand core
    vlm_shed_u8 = _resize_mask_to(vlm_shed_mask, (h, w))
    vlm_sand_u8 = _resize_mask_to(vlm_sand_mask, (h, w))
    vlm_shed_clean = cv2.bitwise_and(vlm_shed_u8, cv2.bitwise_not(vlm_sand_u8))

    combined_u8 = np.maximum.reduce([sky_mask, truss_mask, shed_wall_mask, vlm_shed_clean])
    suppress = cv2.GaussianBlur(combined_u8.astype(np.float32) / 255.0, (7, 7), 0)
    suppress = np.clip(suppress, 0.0, 1.0)

    info = {
        "sky_mask": sky_mask,
        "truss_mask": truss_mask,
        "shed_wall_mask": shed_wall_mask,
        "vlm_shed_mask": vlm_shed_clean,
        "has_linear_trusses": bool(has_linear_trusses or shed_engaged),
        "y_ceiling": y_ceiling,
        "x_wall_left": int(max(0, min(w // 3, x_wall_left))),
        "x_wall_right": int(min(w, max((2 * w) // 3, x_wall_right))),
        "wall_top_y_px": wall_top_y_px,
        "iso_tex": iso_tex,
    }
    return suppress, info


def _apply_shadow_and_shed_compensation(
    bgr_img: np.ndarray,
    shed_suppress: np.ndarray,
    vlm_sand_mask: np.ndarray | None = None,
    vlm_shadow_mask: np.ndarray | None = None,
    solar_ctx: dict[str, Any] | None = None,
    is_front: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compensate hard shed shadows via solar-aware bilateral Retinex + CLAHE."""
    lab = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    l_f = l_chan.astype(np.float32)
    h, w = l_chan.shape

    ds_scale = 0.35
    ds_w = max(24, int(round(w * ds_scale)))
    ds_h = max(24, int(round(h * ds_scale)))
    valid = shed_suppress < 0.4
    sand_u8 = _resize_mask_to(vlm_sand_mask, (h, w))
    shadow_u8 = _resize_mask_to(vlm_shadow_mask, (h, w))
    sunlit_sand = valid & (sand_u8 > 0) & (shadow_u8 == 0)

    if np.count_nonzero(sunlit_sand) > 80:
        target_mean = float(np.median(l_f[sunlit_sand]))
    elif np.any(valid):
        target_mean = float(np.median(l_f[valid]))
    else:
        target_mean = float(np.mean(l_f))
    target_mean = max(85.0, min(172.0, target_mean))

    # Pre-lift VLM-detected cast shadows gently toward sunlit sand luminance before Retinex
    # so sharp diagonal beam boundaries do not produce bright edge halos.
    l_pre = l_f.copy()
    shd_valid = valid & (shadow_u8 > 0)
    if np.count_nonzero(shd_valid) > 60:
        shd_med = max(float(np.median(l_f[shd_valid])), 12.0)
        gain = min(2.4, max(1.0, target_mean / shd_med))
        shd_soft = cv2.GaussianBlur((shd_valid).astype(np.float32), (5, 5), 0)
        l_pre = np.clip(l_f * (1.0 + (gain - 1.0) * 0.78 * shd_soft), 0.0, 255.0)

    l_ds = cv2.resize(l_pre, (ds_w, ds_h), interpolation=cv2.INTER_AREA)
    sigma_sp = max(4.0, 0.032 * min(ds_h, ds_w))
    illum_ds = cv2.bilateralFilter(l_ds, d=9, sigmaColor=24.0, sigmaSpace=sigma_sp)
    illum_ds = cv2.bilateralFilter(illum_ds, d=9, sigmaColor=20.0, sigmaSpace=sigma_sp)
    illum = cv2.resize(illum_ds, (w, h), interpolation=cv2.INTER_LINEAR)

    illum_safe = np.maximum(illum, 14.0)
    l_flat = np.clip((l_pre / illum_safe) * target_mean, 0.0, 255.0)
    blended_l = cv2.addWeighted(np.clip(l_pre, 0, 255).astype(np.uint8), 0.14, l_flat.astype(np.uint8), 0.86, 0)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_clahe = clahe.apply(blended_l)

    # Neutralize cool blue shadow cast while preserving sunlit aggregate/sand hue
    shadow_weight = np.clip((target_mean - l_f) / max(target_mean, 1.0), 0.0, 0.72)
    shadow_weight = np.maximum(shadow_weight, (shadow_u8 > 0).astype(np.float32) * 0.48)
    b_f = b_chan.astype(np.float32)
    b_ref_mask = sunlit_sand if np.count_nonzero(sunlit_sand) > 80 else valid
    b_med_valid = float(np.median(b_f[b_ref_mask])) if np.any(b_ref_mask) else 128.0
    b_adj = np.clip(b_f + shadow_weight * 0.34 * (b_med_valid - b_f), 0.0, 255.0).astype(np.uint8)

    merged = cv2.merge([l_clahe, a_chan, b_adj])
    comp_bgr = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)

    # Stage 3 visual: shadow-compensated bed + muted slate on suppressed shed/sky + shadow boundary highlight
    stage_vis = comp_bgr.copy().astype(np.float32)
    slate = np.array([58.0, 48.0, 40.0], dtype=np.float32)
    alpha = (0.64 * shed_suppress)[:, :, None]
    stage_vis = stage_vis * (1.0 - alpha) + slate * alpha
    stage_vis_u8 = np.clip(stage_vis, 0, 255).astype(np.uint8)

    sup_bin = (shed_suppress > 0.55).astype(np.uint8) * 255
    if np.count_nonzero(sup_bin) > 0.02 * h * w:
        cnts_sup, _ = cv2.findContours(sup_bin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(stage_vis_u8, cnts_sup, -1, (0, 175, 255), 1, cv2.LINE_AA)

    if np.count_nonzero(shadow_u8) > 0.008 * h * w:
        cnts_shd, _ = cv2.findContours(shadow_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(stage_vis_u8, cnts_shd, -1, (220, 120, 255), 1, cv2.LINE_AA)

    if not is_front and solar_ctx and solar_ctx.get("is_daylight") and solar_ctx.get("sun_dx") is not None:
        try:
            sdx = float(solar_ctx["sun_dx"])
            sdy = float(solar_ctx["sun_dy"])
            mag = math.hypot(sdx, sdy)
            if mag > 1e-5:
                cx_a, cy_a = max(36, w - 38), 38
                cv2.circle(stage_vis_u8, (cx_a, cy_a), 20, (22, 26, 34), -1)
                cv2.circle(stage_vis_u8, (cx_a, cy_a), 20, (0, 220, 255), 1)
                # Arrow pointing in shadow-cast direction from sun
                ex = int(round(cx_a - (sdx / mag) * 14))
                ey = int(round(cy_a - (sdy / mag) * 14))
                cv2.arrowedLine(stage_vis_u8, (cx_a, cy_a), (ex, ey), (0, 225, 255), 2, tipLength=0.35)
                cv2.putText(
                    stage_vis_u8,
                    f"SUN {float(solar_ctx.get('solar_elevation_deg', 0.0)):.0f}d",
                    (max(6, cx_a - 30), cy_a + 32),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.36,
                    (180, 240, 255),
                    1,
                    cv2.LINE_AA,
                )
        except (TypeError, ValueError):
            pass

    return comp_bgr, l_clahe, stage_vis_u8


def _parse_cv_config(cv_config: dict[str, Any] | None) -> dict[str, Any]:
    """Parse optional Otsu bias and Canny scale parameters with safe clamps."""
    cfg = cv_config if isinstance(cv_config, dict) else {}
    raw_bias = _parse_finite_float(_get_first(cfg, "otsu_bias", "otsuBias"))
    otsu_bias = int(round(max(-50.0, min(50.0, raw_bias)))) if raw_bias is not None else 0
    raw_scale = _parse_pos_float(_get_first(cfg, "canny_scale", "cannyScale"))
    canny_scale = float(max(0.3, min(2.5, raw_scale))) if raw_scale is not None else 1.0
    return {"otsu_bias": otsu_bias, "canny_scale": round(canny_scale, 3)}


def _compute_sand_otsu_and_canny(
    proc_bgr: np.ndarray,
    comp_bgr: np.ndarray,
    shed_mask: np.ndarray,
    shadow_mask: np.ndarray | None = None,
    is_front: bool = False,
    otsu_bias: int = 0,
    canny_scale: float = 1.0,
) -> dict[str, Any]:
    """Compute non-shed Otsu sand mask, adaptive Canny edges, and Stage 4 visualization."""
    h, w = proc_bgr.shape[:2]
    shed_bool = (shed_mask > 0.5) if shed_mask.dtype.kind == "f" else (shed_mask > 0)
    valid = ~shed_bool
    if np.count_nonzero(valid) < 64:
        valid = np.ones((h, w), dtype=bool)

    if comp_bgr.ndim == 3:
        lab_c = cv2.cvtColor(comp_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        # Blend shadow-compensated luminance with warm aggregate b*-chroma contrast so
        # Retinex luminance flattening does not erase sand-vs-concrete floor separation.
        l_u8 = np.clip(lab_c[:, :, 0] * 0.72 + (lab_c[:, :, 2] - 128.0) * 1.15 + 35.0, 0.0, 255.0).astype(np.uint8)
    else:
        l_u8 = np.clip(comp_bgr, 0, 255).astype(np.uint8)

    # Bilateral filtering preserves macro pile boundaries & ridges while smoothing sand grain speckle.
    l_bilat = cv2.bilateralFilter(l_u8, d=9, sigmaColor=32.0, sigmaSpace=10.0)

    valid_vals = l_bilat[valid].reshape(-1, 1)
    otsu_raw, _ = cv2.threshold(valid_vals, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    otsu_thresh = int(round(max(8.0, min(248.0, float(otsu_raw) + float(otsu_bias)))))

    otsu_bin = ((l_bilat >= otsu_thresh) & valid).astype(np.uint8) * 255
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    otsu_mask = cv2.morphologyEx(otsu_bin, cv2.MORPH_CLOSE, k_close)
    otsu_mask = cv2.morphologyEx(otsu_mask, cv2.MORPH_OPEN, k_open)
    otsu_mask[shed_bool] = 0

    eff_scale = max(0.3, min(2.5, float(canny_scale)))
    canny_low = max(10, int(round(0.45 * float(otsu_thresh) * eff_scale)))
    canny_high = max(canny_low + 20, min(250, int(round(1.05 * float(otsu_thresh) * eff_scale))))
    canny_edges = cv2.Canny(l_bilat, canny_low, canny_high)
    canny_edges[shed_bool] = 0

    valid_px = float(max(int(np.count_nonzero(valid)), 1))
    sand_pct = 100.0 * float(np.count_nonzero(otsu_mask > 0)) / valid_px
    edge_pct = 100.0 * float(np.count_nonzero(canny_edges > 0)) / valid_px

    # Render Stage 4 diagnostic visualization
    edge_vis = (proc_bgr.astype(np.float32) * 0.42).astype(np.uint8)
    if np.any(shed_bool):
        edge_vis[shed_bool] = (proc_bgr[shed_bool].astype(np.float32) * 0.22).astype(np.uint8)

    sand_sel = otsu_mask > 0
    if np.any(sand_sel):
        overlay_tint = np.array([45.0, 200.0, 125.0], dtype=np.float32)
        edge_vis[sand_sel] = np.clip(
            edge_vis[sand_sel].astype(np.float32) * 0.64 + overlay_tint * 0.36, 0, 255
        ).astype(np.uint8)
        otsu_cnts, _ = cv2.findContours(otsu_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(edge_vis, otsu_cnts, -1, (255, 235, 35), 2, cv2.LINE_AA)

    if shadow_mask is not None:
        shd_u8 = _resize_mask_to(shadow_mask, (h, w))
        if np.count_nonzero(shd_u8) > int(0.008 * h * w):
            shd_cnts, _ = cv2.findContours(shd_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(edge_vis, shd_cnts, -1, (210, 110, 240), 1, cv2.LINE_AA)

    if np.any(canny_edges > 0):
        # Lightly thicken 1px Canny edges so they remain crisp in 520px WebP previews.
        edge_draw = cv2.dilate(canny_edges, np.ones((2, 2), np.uint8), iterations=1)
        edge_vis[edge_draw > 0] = (0, 165, 255)

    banner_h = max(26, int(0.055 * h))
    cv2.rectangle(edge_vis, (0, 0), (w, banner_h), (18, 22, 28), -1)
    view_tag = "Front" if is_front else "Top"
    hdr_txt = f"{view_tag} | Otsu T={otsu_thresh}, Canny=[{canny_low},{canny_high}], Sand={sand_pct:.1f}%, Edge={edge_pct:.1f}%"
    font_s = max(0.34, min(0.50, w / 1350.0))
    cv2.putText(
        edge_vis,
        hdr_txt,
        (8, int(0.70 * banner_h)),
        cv2.FONT_HERSHEY_SIMPLEX,
        font_s,
        (240, 248, 255),
        1,
        cv2.LINE_AA,
    )

    return {
        "otsu_mask": otsu_mask,
        "canny_edges": canny_edges,
        "edge_vis": edge_vis,
        "otsu_threshold": int(otsu_thresh),
        "canny_low": int(canny_low),
        "canny_high": int(canny_high),
        "otsu_sand_pct": round(float(sand_pct), 2),
        "edge_density_pct": round(float(edge_pct), 2),
    }


def _compute_wave_ridge_and_gradient(
    l_chan: np.ndarray,
    shed_suppress: np.ndarray,
    shading_delta: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute multi-scale wave-ridge crest response, Sobel gradient, and sun-slope cue."""
    l_f = l_chan.astype(np.float32)
    min_dim = min(l_chan.shape)

    s1 = max(2.0, 0.008 * min_dim)
    s2 = max(4.5, 0.018 * min_dim)
    s3 = max(9.5, 0.038 * min_dim)

    g_blur1 = cv2.GaussianBlur(l_f, (0, 0), s1)
    g_blur2 = cv2.GaussianBlur(l_f, (0, 0), s2)
    g_blur3 = cv2.GaussianBlur(l_f, (0, 0), s3)

    def _sobel_mag(img_f: np.ndarray) -> np.ndarray:
        sx = cv2.Sobel(img_f, cv2.CV_32F, 1, 0, ksize=3)
        sy = cv2.Sobel(img_f, cv2.CV_32F, 0, 1, ksize=3)
        return np.sqrt(sx * sx + sy * sy)

    grad_ms = 0.25 * _sobel_mag(g_blur1) + 0.45 * _sobel_mag(g_blur2) + 0.30 * _sobel_mag(g_blur3)
    shed_atten = 1.0 - 0.85 * shed_suppress
    grad_ms *= shed_atten

    p99 = float(np.percentile(grad_ms, 99.2))
    grad_norm = np.clip(grad_ms / max(p99, 1e-5), 0.0, 1.0)

    dog_ridge = np.maximum(0.0, g_blur1 - g_blur3)
    lap = cv2.Laplacian(g_blur2, cv2.CV_32F, ksize=3)
    neg_lap = np.maximum(0.0, -lap)
    ridge_raw = (0.65 * dog_ridge + 0.35 * (neg_lap * 4.0)) * shed_atten
    r_p98 = float(np.percentile(ridge_raw, 98.5))
    ridge_crest = np.clip(ridge_raw / max(r_p98, 1e-5), 0.0, 1.0)

    if shading_delta is not None and shading_delta.shape[:2] == l_chan.shape[:2]:
        sfs_pos = np.clip(shading_delta, 0.0, 1.0)
        ridge_crest = np.clip(0.70 * ridge_crest + 0.30 * sfs_pos, 0.0, 1.0)

    grad_u8 = (grad_norm * 255.0).astype(np.uint8)
    heat = cv2.applyColorMap(grad_u8, cv2.COLORMAP_INFERNO)
    base_gray = cv2.cvtColor(l_chan, cv2.COLOR_GRAY2BGR)
    visual = cv2.addWeighted(heat, 0.78, base_gray, 0.22, 0)

    med = float(np.median(g_blur2))
    low_t = int(max(12, 0.55 * med))
    high_t = int(min(230, max(low_t + 25, 1.25 * med)))
    canny_wave = cv2.Canny(np.clip(g_blur2, 0, 255).astype(np.uint8), low_t, high_t)
    canny_wave[shed_suppress > 0.55] = 0

    crest_pts = (ridge_crest > 0.52) & (shed_suppress < 0.50)
    visual[crest_pts] = (255, 230, 40)
    visual[canny_wave > 0] = (255, 255, 0)
    if shading_delta is not None and np.any(shading_delta > 0.45):
        sfs_crest = (shading_delta > 0.50) & (shed_suppress < 0.50)
        visual[sfs_crest] = (60, 255, 160)

    dim_mask = (1.0 - 0.65 * shed_suppress)[:, :, None]
    visual = np.clip(visual.astype(np.float32) * dim_mask, 0, 255).astype(np.uint8)

    return visual, grad_norm, ridge_crest


def _run_grabcut_refined(bgr_img: np.ndarray, trimap_init: np.ndarray) -> np.ndarray:
    """Run deterministic GrabCut refinement on a downscaled image and return uint8 mask (0 or 255)."""
    h, w = bgr_img.shape[:2]
    max_gc = 320
    scale = min(1.0, max_gc / float(max(h, w)))
    gw = max(16, int(round(w * scale)))
    gh = max(16, int(round(h * scale)))

    img_gc = cv2.resize(bgr_img, (gw, gh), interpolation=cv2.INTER_AREA)
    mask_gc = cv2.resize(trimap_init, (gw, gh), interpolation=cv2.INTER_NEAREST)

    has_fg = np.any((mask_gc == cv2.GC_FGD) | (mask_gc == cv2.GC_PR_FGD))
    has_bg = np.any((mask_gc == cv2.GC_BGD) | (mask_gc == cv2.GC_PR_BGD))
    if not (has_fg and has_bg):
        return ((trimap_init == cv2.GC_FGD) | (trimap_init == cv2.GC_PR_FGD)).astype(np.uint8) * 255

    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    try:
        cv2.setRNGSeed(42)
        cv2.grabCut(img_gc, mask_gc, None, bgd_model, fgd_model, 3, cv2.GC_INIT_WITH_MASK)
        fg_small = np.where((mask_gc == cv2.GC_FGD) | (mask_gc == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except cv2.error:
        fg_small = np.where((mask_gc == cv2.GC_FGD) | (mask_gc == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

    return cv2.resize(fg_small, (w, h), interpolation=cv2.INTER_NEAREST)


def _fill_mask_holes_and_pick_component(
    mask_u8: np.ndarray,
    center_box: tuple[float, float, float, float] = (0.20, 0.80, 0.25, 0.85),
    min_area_frac: float = 0.02,
    max_area_frac: float = 0.94,
) -> tuple[np.ndarray, np.ndarray]:
    """Clean mask, fill holes, and choose best primary foreground contour."""
    h, w = mask_u8.shape
    img_area = float(h * w)
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    cleaned = cv2.morphologyEx(mask_u8, cv2.MORPH_CLOSE, k_close)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, k_open)

    contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    cx0, cx1, cy0, cy1 = center_box
    roi_mask = np.zeros((h, w), dtype=np.uint8)
    roi_mask[int(cy0 * h) : int(cy1 * h), int(cx0 * w) : int(cx1 * w)] = 255

    best_cnt = None
    best_score = -1.0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if not (min_area_frac * img_area <= area <= max_area_frac * img_area):
            continue
        tmp = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(tmp, [cnt], -1, 255, thickness=cv2.FILLED)
        overlap = float(np.count_nonzero(cv2.bitwise_and(tmp, roi_mask))) / max(float(np.count_nonzero(tmp)), 1.0)
        score = area * (0.25 + 1.5 * overlap)
        if score > best_score:
            best_score = score
            best_cnt = cnt

    out = np.zeros((h, w), dtype=np.uint8)
    if best_cnt is not None:
        cv2.drawContours(out, [best_cnt], -1, 255, thickness=cv2.FILLED)
        return out, best_cnt

    x0, y0 = int(0.15 * w), int(0.25 * h)
    x1, y1 = int(0.85 * w), int(0.85 * h)
    out[y0:y1, x0:x1] = 255
    fb_cnts, _ = cv2.findContours(out, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return out, fb_cnts[0]


def _segment_top_bay_and_pile(
    top_comp: np.ndarray,
    top_orig: np.ndarray,
    shed_top: np.ndarray,
    shed_info: dict[str, Any],
    grad_top: np.ndarray,
    vlm_sand_mask: np.ndarray | None = None,
    vlm_shadow_mask: np.ndarray | None = None,
    vlm_bbox: list[float] | None = None,
    otsu_mask: np.ndarray | None = None,
    canny_edges: np.ndarray | None = None,
    cv_cfg: dict[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray, tuple[int, int, int, int], np.ndarray, bool]:
    """Segment the top-view interior sand/pile mask and fit a rectangular bay footprint."""
    h, w = top_comp.shape[:2]
    lab_comp = cv2.cvtColor(top_comp, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab_orig = cv2.cvtColor(top_orig, cv2.COLOR_BGR2LAB).astype(np.float32)
    iso_tex = shed_info["iso_tex"]

    bw = max(5, int(0.055 * min(h, w)))
    border_mask = np.zeros((h, w), dtype=bool)
    border_mask[:bw, :] = True
    border_mask[-bw:, :] = True
    border_mask[:, :bw] = True
    border_mask[:, -bw:] = True
    border_valid = border_mask & (shed_top < 0.5)
    if np.count_nonzero(border_valid) < 30:
        border_valid = border_mask

    bg_med_comp = np.median(lab_comp[border_valid], axis=0)
    bg_med_orig = np.median(lab_orig[border_valid], axis=0)
    bg_spread = float(np.mean(np.std(lab_orig[border_valid], axis=0)))
    border_is_uniform = bg_spread < 26.0

    y_c0, y_c1 = int(0.34 * h), int(0.66 * h)
    x_c0, x_c1 = int(0.34 * w), int(0.66 * w)
    center_valid = np.zeros((h, w), dtype=bool)
    center_valid[y_c0:y_c1, x_c0:x_c1] = True
    center_valid &= shed_top < 0.45
    if np.count_nonzero(center_valid) < 50:
        center_valid[y_c0:y_c1, x_c0:x_c1] = True

    tex_p80 = max(float(np.percentile(iso_tex, 85)), 6.0)
    tex_norm = np.clip(iso_tex / tex_p80, 0.0, 1.0)
    center_is_granular = (float(np.median(iso_tex[center_valid])) > 10.5) and (
        float(np.median(tex_norm[center_valid])) > 0.30
    )

    feat_lab = lab_comp if center_is_granular else lab_orig
    center_px = feat_lab[center_valid]
    center_med = np.median(center_px, axis=0)
    mad_std = 1.4826 * np.median(np.abs(center_px - center_med[None, :]), axis=0)
    center_std = np.maximum(mad_std, np.array([10.0, 5.0, 5.0], dtype=np.float32))
    l_scale = max(center_std[0] * 3.5, 48.0) if center_is_granular else max(center_std[0] * 2.2, 20.0)

    diff_c = (feat_lab - center_med[None, None, :]) / np.array(
        [l_scale, max(center_std[1] * 2.2, 10.0), max(center_std[2] * 2.2, 10.0)],
        dtype=np.float32,
    )
    sim_center = np.exp(-0.5 * np.sum(diff_c * diff_c, axis=2))

    if center_is_granular:
        diff_bg = lab_comp - bg_med_comp[None, None, :]
        bg_dist = np.linalg.norm(diff_bg[:, :, 1:], axis=2) + 0.35 * np.abs(diff_bg[:, :, 0])
    else:
        bg_dist = np.linalg.norm(lab_orig - bg_med_orig[None, None, :], axis=2)
    bg_norm = np.clip(bg_dist / max(float(np.percentile(bg_dist, 85)), 14.0), 0.0, 1.0)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r_center = np.sqrt(((xx / w - 0.5) / 0.55) ** 2 + ((yy / h - 0.5) / 0.55) ** 2)
    center_prior = np.exp(-0.5 * (r_center ** 2))

    if center_is_granular and border_is_uniform:
        fg_score = 0.42 * tex_norm + 0.34 * bg_norm + 0.24 * sim_center
    elif border_is_uniform:
        fg_score = 0.50 * bg_norm + 0.35 * sim_center + 0.15 * grad_top
    else:
        fg_score = 0.72 * sim_center + 0.28 * center_prior

    # Fuse VLM semantic sand + pile-interior shadow cues when available
    v_sand = _resize_mask_to(vlm_sand_mask, (h, w)) > 0
    v_shd = _resize_mask_to(vlm_shadow_mask, (h, w)) > 0
    if np.any(v_sand):
        in_v_box = np.ones((h, w), dtype=bool)
        if vlm_bbox and len(vlm_bbox) == 4:
            vy0, vx0, vy1, vx1 = vlm_bbox
            in_v_box = (
                (yy >= vy0 * h) & (yy <= vy1 * h) & (xx >= vx0 * w) & (xx <= vx1 * w)
            )
        vlm_fg = (v_sand | (v_shd & in_v_box)).astype(np.float32)
        vlm_fg_blur = cv2.GaussianBlur(vlm_fg, (9, 9), 0)
        fg_score = 0.72 * fg_score + 0.28 * vlm_fg_blur

    # Auxiliary Otsu / Canny boundary cues (helpful when unambiguous or explicitly tuned)
    if otsu_mask is not None and otsu_mask.shape[:2] == (h, w):
        otsu_bin = otsu_mask > 0
        c_cov = float(np.mean(otsu_bin[center_valid]))
        b_cov = float(np.mean(otsu_bin[border_valid]))
        tot_cov = float(np.mean(otsu_bin[shed_top < 0.5])) if np.any(shed_top < 0.5) else float(np.mean(otsu_bin))
        has_custom_cv = bool(cv_cfg and (cv_cfg.get("otsu_bias", 0) != 0 or abs(cv_cfg.get("canny_scale", 1.0) - 1.0) > 1e-3))
        if (0.12 <= tot_cov <= 0.78) and ((c_cov > b_cov + 0.15) or has_custom_cv):
            otsu_fg = otsu_bin if c_cov >= b_cov else ((~otsu_bin) & (shed_top < 0.5))
            otsu_blur = cv2.GaussianBlur(otsu_fg.astype(np.float32), (9, 9), 0)
            w_otsu = 0.14 if has_custom_cv else 0.06
            fg_score = (1.0 - w_otsu) * fg_score + w_otsu * otsu_blur
    if canny_edges is not None and canny_edges.shape[:2] == (h, w) and cv_cfg and abs(cv_cfg.get("canny_scale", 1.0) - 1.0) > 1e-3:
        edge_wall = cv2.GaussianBlur((canny_edges > 0).astype(np.float32), (5, 5), 0)
        fg_score = fg_score * (1.0 - 0.10 * edge_wall)

    fg_score *= 1.0 - 0.88 * shed_top
    fg_blur = cv2.GaussianBlur(fg_score.astype(np.float32), (7, 7), 0)

    trimap = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    if not border_is_uniform and not center_is_granular:
        trimap[fg_blur > 0.50] = cv2.GC_PR_FGD
        sure_fg_thr = max(0.68, float(np.percentile(fg_blur, 85)))
        trimap[(fg_blur >= sure_fg_thr) & (r_center < 0.90) & (shed_top < 0.25)] = cv2.GC_FGD
        trimap[(shed_top > 0.65) | (fg_blur < 0.28) | (r_center > 1.25)] = cv2.GC_BGD
    else:
        pr_fg_thr = min(0.45, float(np.percentile(fg_blur, 50)))
        trimap[fg_blur > pr_fg_thr] = cv2.GC_PR_FGD
        sure_fg_thr = max(0.60, float(np.percentile(fg_blur, 78)))
        trimap[(fg_blur >= sure_fg_thr) & (r_center < 1.05) & (shed_top < 0.25)] = cv2.GC_FGD
        sure_bg_thr = min(0.25, float(np.percentile(fg_blur, 22)))
        trimap[(shed_top > 0.65) | (fg_blur < sure_bg_thr)] = cv2.GC_BGD

    gc_img = top_comp if (center_is_granular or border_is_uniform) else top_orig
    gc_mask = _run_grabcut_refined(gc_img, trimap)
    gc_mask[shed_top > 0.68] = 0

    pile_mask, pile_cnt = _fill_mask_holes_and_pick_component(
        gc_mask, center_box=(0.20, 0.80, 0.20, 0.80), min_area_frac=0.03, max_area_frac=0.95
    )

    ys_m, xs_m = np.where(pile_mask > 0)
    if xs_m.size > 20:
        bx0 = int(np.floor(np.percentile(xs_m, 1.0)))
        bx1 = int(np.ceil(np.percentile(xs_m, 99.0)))
        by0 = int(np.floor(np.percentile(ys_m, 1.0)))
        by1 = int(np.ceil(np.percentile(ys_m, 99.0)))
    else:
        bx0, by0, bx1, by1 = int(0.15 * w), int(0.20 * h), int(0.85 * w), int(0.85 * h)

    bx0 = max(0, min(w - 8, bx0))
    by0 = max(0, min(h - 8, by0))
    bx1 = max(bx0 + 8, min(w, bx1))
    by1 = max(by0 + 8, min(h, by1))

    bay_rect = (bx0, by0, bx1 - bx0, by1 - by0)
    bay_mask = np.zeros((h, w), dtype=np.uint8)
    bay_mask[by0:by1, bx0:bx1] = 255
    pile_mask = cv2.bitwise_and(pile_mask, bay_mask)

    return pile_mask, pile_cnt, bay_rect, bay_mask, center_is_granular


def _segment_front_pile_and_crest(
    front_comp: np.ndarray,
    front_orig: np.ndarray,
    shed_front: np.ndarray,
    shed_info: dict[str, Any],
    vlm_sand_mask: np.ndarray | None = None,
    vlm_shadow_mask: np.ndarray | None = None,
    vlm_bbox: list[float] | None = None,
    otsu_mask: np.ndarray | None = None,
    canny_edges: np.ndarray | None = None,
    cv_cfg: dict[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, tuple[int, int], bool]:
    """Segment the front-view pile/bed and extract upper wave crest profile z(x)."""
    h, w = front_comp.shape[:2]
    lab_comp = cv2.cvtColor(front_comp, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab_orig = cv2.cvtColor(front_orig, cv2.COLOR_BGR2LAB).astype(np.float32)
    iso_tex = shed_info["iso_tex"]
    x_wl = shed_info["x_wall_left"]
    x_wr = shed_info["x_wall_right"]

    y_c0, y_c1 = int(0.42 * h), int(0.76 * h)
    x_c0 = max(x_wl + 2, int(0.32 * w))
    x_c1 = min(x_wr - 2, int(0.68 * w))
    core_valid = np.zeros((h, w), dtype=bool)
    core_valid[y_c0:y_c1, x_c0:x_c1] = True
    core_valid &= shed_front < 0.35
    if np.count_nonzero(core_valid) < 50:
        core_valid[y_c0:y_c1, x_c0:x_c1] = True

    tex_p80 = max(float(np.percentile(iso_tex, 85)), 6.0)
    tex_norm = np.clip(iso_tex / tex_p80, 0.0, 1.0)
    core_is_granular = (float(np.median(iso_tex[core_valid])) > 10.5) and (
        float(np.median(tex_norm[core_valid])) > 0.28
    )

    feat_lab = lab_comp if core_is_granular else lab_orig
    core_px = feat_lab[core_valid]
    core_med = np.median(core_px, axis=0)
    mad_std = 1.4826 * np.median(np.abs(core_px - core_med[None, :]), axis=0)
    core_std = np.maximum(mad_std, np.array([12.0, 6.0, 6.0], dtype=np.float32))
    l_scale = max(core_std[0] * 3.5, 50.0) if core_is_granular else max(core_std[0] * 2.5, 36.0)

    diff_c = (feat_lab - core_med[None, None, :]) / np.array(
        [l_scale, max(core_std[1] * 2.2, 12.0), max(core_std[2] * 2.2, 12.0)],
        dtype=np.float32,
    )
    sim_core = np.exp(-0.5 * np.sum(diff_c * diff_c, axis=2))

    if core_is_granular:
        top_valid = (shed_front > 0.5) if np.count_nonzero(shed_front > 0.5) > 100 else (np.arange(h)[:, None] < int(0.12 * h))
        bg_med = np.median(lab_orig[top_valid], axis=0)
    else:
        bg_strips = np.zeros((h, w), dtype=bool)
        bw_f = max(4, int(0.06 * min(h, w)))
        bg_strips[:bw_f, :] = True
        bg_strips[:, :bw_f] = True
        bg_strips[:, -bw_f:] = True
        bg_med = np.median(lab_orig[bg_strips], axis=0)
    dist_bg = np.linalg.norm(lab_orig - bg_med[None, None, :], axis=2)
    bg_norm = np.clip(dist_bg / max(float(np.percentile(dist_bg, 85)), 18.0), 0.0, 1.0)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if core_is_granular:
        fg_score = 0.40 * tex_norm + 0.32 * sim_core + 0.28 * bg_norm
    else:
        x_col_prior = np.exp(-0.5 * ((xx / w - 0.5) / 0.26) ** 2)
        fg_score = 0.58 * bg_norm + 0.24 * sim_core + 0.18 * x_col_prior

    # Fuse VLM semantic sand + interior cast-shadow prior
    v_sand = _resize_mask_to(vlm_sand_mask, (h, w)) > 0
    v_shd = _resize_mask_to(vlm_shadow_mask, (h, w)) > 0
    if np.any(v_sand):
        in_v_box = np.ones((h, w), dtype=bool)
        if vlm_bbox and len(vlm_bbox) == 4:
            vy0, vx0, vy1, vx1 = vlm_bbox
            in_v_box = (
                (yy >= vy0 * h) & (yy <= vy1 * h) & (xx >= vx0 * w) & (xx <= vx1 * w)
            )
        vlm_fg = (v_sand | (v_shd & in_v_box)).astype(np.float32)
        vlm_fg_blur = cv2.GaussianBlur(vlm_fg, (9, 9), 0)
        fg_score = 0.70 * fg_score + 0.30 * vlm_fg_blur

    if otsu_mask is not None and otsu_mask.shape[:2] == (h, w):
        otsu_bin = otsu_mask > 0
        c_cov = float(np.mean(otsu_bin[core_valid]))
        top_cov = float(np.mean(otsu_bin[: max(4, int(0.15 * h)), :]))
        tot_cov = float(np.mean(otsu_bin[shed_front < 0.5])) if np.any(shed_front < 0.5) else float(np.mean(otsu_bin))
        has_custom_cv = bool(cv_cfg and (cv_cfg.get("otsu_bias", 0) != 0 or abs(cv_cfg.get("canny_scale", 1.0) - 1.0) > 1e-3))
        if (0.12 <= tot_cov <= 0.78) and ((c_cov > top_cov + 0.15) or has_custom_cv):
            otsu_fg = otsu_bin if c_cov >= top_cov else ((~otsu_bin) & (shed_front < 0.5))
            otsu_blur = cv2.GaussianBlur(otsu_fg.astype(np.float32), (9, 9), 0)
            w_otsu = 0.14 if has_custom_cv else 0.06
            fg_score = (1.0 - w_otsu) * fg_score + w_otsu * otsu_blur
    if canny_edges is not None and canny_edges.shape[:2] == (h, w) and cv_cfg and abs(cv_cfg.get("canny_scale", 1.0) - 1.0) > 1e-3:
        edge_wall = cv2.GaussianBlur((canny_edges > 0).astype(np.float32), (5, 5), 0)
        fg_score = fg_score * (1.0 - 0.10 * edge_wall)

    fg_score *= 1.0 - 0.92 * shed_front
    if x_wl > 0:
        fg_score[:, :x_wl] = 0.0
    if x_wr < w:
        fg_score[:, x_wr:] = 0.0

    fg_blur = cv2.GaussianBlur(fg_score.astype(np.float32), (7, 7), 0)

    trimap = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    if core_is_granular:
        pr_fg_thr = min(0.46, float(np.percentile(fg_blur, 55)))
        trimap[fg_blur > pr_fg_thr] = cv2.GC_PR_FGD
        sure_fg_thr = max(0.58, float(np.percentile(fg_blur, 80)))
        trimap[(fg_blur >= sure_fg_thr) & (shed_front < 0.25)] = cv2.GC_FGD
        sure_bg_thr = min(0.24, float(np.percentile(fg_blur, 20)))
        trimap[(shed_front > 0.65) | (fg_blur < sure_bg_thr)] = cv2.GC_BGD
    else:
        trimap[fg_blur > 0.50] = cv2.GC_PR_FGD
        sure_fg_thr = max(0.65, float(np.percentile(fg_blur, 82)))
        trimap[(fg_blur >= sure_fg_thr) & (shed_front < 0.25)] = cv2.GC_FGD
        trimap[(shed_front > 0.65) | (fg_blur < 0.32)] = cv2.GC_BGD

    gc_img = front_comp if core_is_granular else front_orig
    gc_mask = _run_grabcut_refined(gc_img, trimap)
    gc_mask[shed_front > 0.68] = 0
    if x_wl > 0:
        gc_mask[:, :x_wl] = 0
    if x_wr < w:
        gc_mask[:, x_wr:] = 0

    front_mask, _ = _fill_mask_holes_and_pick_component(
        gc_mask, center_box=(0.20, 0.80, 0.25, 0.88), min_area_frac=0.02, max_area_frac=0.94
    )

    y_top = np.full(w, np.nan, dtype=np.float32)
    y_bot_cols = []
    for x in range(w):
        ys = np.where(front_mask[:, x] > 0)[0]
        if ys.size > 0:
            y_top[x] = float(ys[0])
            y_bot_cols.append(float(ys[-1]))

    if not y_bot_cols:
        y_base = int(h * 0.85)
        return front_mask, np.zeros(w, dtype=np.float32), np.full(w, float(y_base), dtype=np.float32), y_base, (0, w), core_is_granular

    raw_y_base = int(np.percentile(y_bot_cols, 90))
    if raw_y_base >= int(0.93 * h):
        l_comp = lab_comp[:, :, 0]
        y_lo, y_hi = int(0.68 * h), int(0.90 * h)
        row_energy = np.mean(np.abs(cv2.Sobel(l_comp[y_lo:y_hi, x_wl:x_wr], cv2.CV_32F, 0, 1, ksize=3)), axis=1)
        if row_energy.size > 0 and float(np.max(row_energy)) > 1.0:
            y_base = y_lo + int(np.argmax(gaussian_filter1d(row_energy, sigma=3.0)))
        else:
            y_base = int(0.84 * h)
        front_mask[y_base + 1 :, :] = 0
    else:
        y_base = raw_y_base

    valid_x = np.where(~np.isnan(y_top))[0]
    if valid_x.size == 0:
        return front_mask, np.zeros(w, dtype=np.float32), np.full(w, float(y_base), dtype=np.float32), y_base, (0, w), core_is_granular

    x_span = (int(valid_x[0]), int(valid_x[-1]) + 1)

    h_px = np.zeros(w, dtype=np.float32)
    h_px[valid_x] = np.maximum(0.0, float(y_base) - y_top[valid_x])

    med_k = max(5, int(w * 0.015) | 1)
    h_med = median_filter(h_px, size=med_k)
    h_smooth = gaussian_filter1d(h_med, sigma=max(2.0, w * 0.008))
    h_smooth[h_px <= 0] = 0.0
    y_top_curve = np.clip(float(y_base) - h_smooth, 0, h - 1)

    return front_mask, h_smooth.astype(np.float32), y_top_curve.astype(np.float32), y_base, x_span, core_is_granular


def _extract_xy_points(
    raw_pts: Any,
    w_ref: int,
    h_ref: int,
    min_pts: int = 2,
    exact_pts: int | None = None,
) -> np.ndarray | None:
    """Parse normalized [0..1] or pixel coordinates into an (N, 2) float32 array."""
    if not isinstance(raw_pts, (list, tuple)):
        return None
    if exact_pts is not None and len(raw_pts) != exact_pts:
        return None
    if len(raw_pts) < min_pts:
        return None

    pts: list[list[float]] = []
    for pt in raw_pts:
        if isinstance(pt, dict):
            xv, yv = _parse_finite_float(pt.get("x")), _parse_finite_float(pt.get("y"))
        elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
            xv, yv = _parse_finite_float(pt[0]), _parse_finite_float(pt[1])
        else:
            return None
        if xv is None or yv is None:
            return None
        pts.append([xv, yv])

    arr = np.array(pts, dtype=np.float32)
    # Treat as normalized 0..1 when all coordinates fall within [-0.05, 1.05]
    if float(np.max(arr)) <= 1.05 and float(np.min(arr)) >= -0.05:
        arr[:, 0] *= float(w_ref)
        arr[:, 1] *= float(h_ref)
    return arr


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 (x, y) points consistently as [top-left, top-right, bottom-right, bottom-left]."""
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1).reshape(-1)
    tl = pts[int(np.argmin(s))]
    br = pts[int(np.argmax(s))]
    tr = pts[int(np.argmin(diff))]
    bl = pts[int(np.argmax(diff))]
    return np.array([tl, tr, br, bl], dtype=np.float32)


def _parse_homography_corners(raw_corners: Any, w_img: int, h_img: int) -> np.ndarray | None:
    """Parse 4 Top-View corner points (normalized 0..1 or pixels) into pixel coords (4, 2)."""
    arr = _extract_xy_points(raw_corners, w_img, h_img, min_pts=4, exact_pts=4)
    if arr is None:
        return None
    arr[:, 0] = np.clip(arr[:, 0], 0.0, max(float(w_img - 1), 1.0))
    arr[:, 1] = np.clip(arr[:, 1], 0.0, max(float(h_img - 1), 1.0))

    ordered = _order_quad_points(arr)
    area = float(cv2.contourArea(ordered))
    if area < 0.01 * float(w_img * h_img):
        return None
    return ordered


def _warp_top_view_homography(
    top_bgr: np.ndarray,
    corners_px: np.ndarray,
    max_dim: int = _MAX_PROC_DIM,
) -> tuple[np.ndarray, float, np.ndarray]:
    """Perspective-rectify Top View bay quad into an axis-aligned view and return (warped, ratio, matrix)."""
    tl, tr, br, bl = corners_px
    w_top = float(np.linalg.norm(tr - tl))
    w_bot = float(np.linalg.norm(br - bl))
    h_left = float(np.linalg.norm(bl - tl))
    h_right = float(np.linalg.norm(br - tr))

    raw_w = max(w_top, w_bot, 32.0)
    raw_h = max(h_left, h_right, 32.0)
    longest = max(raw_w, raw_h)
    scale = min(1.0, float(max_dim) / longest)
    dst_w = max(32, int(round(raw_w * scale)))
    dst_h = max(32, int(round(raw_h * scale)))

    dst_pts = np.array(
        [[0.0, 0.0], [dst_w - 1.0, 0.0], [dst_w - 1.0, dst_h - 1.0], [0.0, dst_h - 1.0]],
        dtype=np.float32,
    )
    mat = cv2.getPerspectiveTransform(corners_px, dst_pts)
    warped = cv2.warpPerspective(
        top_bgr,
        mat,
        (dst_w, dst_h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return warped, float(dst_w) / raw_w, mat


def _map_top_points_to_proc(
    pts_orig_px: np.ndarray,
    orig_hw: tuple[int, int],
    proc_hw: tuple[int, int],
    homography_mat: np.ndarray | None,
) -> np.ndarray:
    """Transform Top-View original image pixel coords into processed (warped or resized) coords."""
    if homography_mat is not None:
        warped = cv2.perspectiveTransform(
            pts_orig_px.reshape(-1, 1, 2).astype(np.float32),
            homography_mat,
        ).reshape(-1, 2)
        return warped.astype(np.float32)

    h_o, w_o = orig_hw
    h_p, w_p = proc_hw
    sx = float(w_p) / max(float(w_o), 1.0)
    sy = float(h_p) / max(float(h_o), 1.0)
    out = pts_orig_px.astype(np.float32).copy()
    out[:, 0] *= sx
    out[:, 1] *= sy
    return out


def _parse_top_pile_polygon(
    raw_poly: Any,
    orig_hw: tuple[int, int],
    proc_hw: tuple[int, int],
    homography_mat: np.ndarray | None,
) -> tuple[np.ndarray | None, np.ndarray | None]:
    """Parse >=3 Top-View polygon points, warp if homography active, and rasterize binary mask."""
    h_o, w_o = orig_hw
    h_p, w_p = proc_hw
    pts_orig = _extract_xy_points(raw_poly, w_o, h_o, min_pts=3)
    if pts_orig is None:
        return None, None
    pts_proc = _map_top_points_to_proc(pts_orig, orig_hw, proc_hw, homography_mat)
    if not np.all(np.isfinite(pts_proc)):
        return None, None

    mask = np.zeros((h_p, w_p), dtype=np.uint8)
    poly_int = np.round(pts_proc).astype(np.int32).reshape(-1, 1, 2)
    cv2.fillPoly(mask, [poly_int], 255)
    if np.count_nonzero(mask) < 16:
        return None, None
    return pts_proc, mask


def _parse_top_height_pins(
    raw_pins: Any,
    orig_hw: tuple[int, int],
    proc_hw: tuple[int, int],
    homography_mat: np.ndarray | None,
) -> list[dict[str, float]]:
    """Parse >=1 Top-View height pins {x, y, height_m} and map to processed coordinates."""
    if not isinstance(raw_pins, (list, tuple)) or len(raw_pins) == 0:
        return []
    h_o, w_o = orig_hw
    h_p, w_p = proc_hw

    coords: list[list[float]] = []
    heights: list[float] = []
    for item in raw_pins:
        if isinstance(item, dict):
            xv = _parse_finite_float(item.get("x"))
            yv = _parse_finite_float(item.get("y"))
            hv = _parse_pos_float(_get_first(item, "height_m", "height", "z_m", "z"))
        elif isinstance(item, (list, tuple)) and len(item) >= 3:
            xv = _parse_finite_float(item[0])
            yv = _parse_finite_float(item[1])
            hv = _parse_pos_float(item[2])
        else:
            continue
        if xv is None or yv is None or hv is None or not (0.05 <= hv <= 25.0):
            continue
        coords.append([xv, yv])
        heights.append(float(hv))

    if not coords:
        return []

    arr = np.array(coords, dtype=np.float32)
    # Detect normalized [0..1] strictly on (x, y) coords so height_m > 1.0 never skews detection.
    if float(np.max(arr)) <= 1.05 and float(np.min(arr)) >= -0.05:
        arr[:, 0] *= float(w_o)
        arr[:, 1] *= float(h_o)

    proc_pts = _map_top_points_to_proc(arr, orig_hw, proc_hw, homography_mat)
    resolved: list[dict[str, float]] = []
    for (px, py), hm in zip(proc_pts, heights):
        if not (math.isfinite(float(px)) and math.isfinite(float(py))):
            continue
        if -1.0 <= px <= float(w_p) and -1.0 <= py <= float(h_p):
            resolved.append(
                {
                    "x": round(float(max(0.0, min(float(w_p - 1), px))), 2),
                    "y": round(float(max(0.0, min(float(h_p - 1), py))), 2),
                    "height_m": round(float(hm), 4),
                }
            )
    return resolved


def _parse_front_polyline_points(
    raw_pts: Any,
    orig_hw: tuple[int, int],
    proc_hw: tuple[int, int],
    min_pts: int = 2,
) -> np.ndarray | None:
    """Parse >=min_pts Front-View points (0..1 or orig px) into sorted unique-x proc coords."""
    h_o, w_o = orig_hw
    h_p, w_p = proc_hw
    arr = _extract_xy_points(raw_pts, w_o, h_o, min_pts=min_pts)
    if arr is None:
        return None
    arr[:, 0] *= float(w_p) / max(float(w_o), 1.0)
    arr[:, 1] *= float(h_p) / max(float(h_o), 1.0)
    arr[:, 0] = np.clip(arr[:, 0], 0.0, max(float(w_p - 1), 1.0))
    arr[:, 1] = np.clip(arr[:, 1], 0.0, max(float(h_p - 1), 1.0))

    order = np.argsort(arr[:, 0])
    sorted_pts = arr[order]
    dedup_x: list[float] = []
    dedup_y: list[float] = []
    for xv, yv in sorted_pts:
        xf, yf = float(xv), float(yv)
        if dedup_x and abs(xf - dedup_x[-1]) < 0.5:
            dedup_y[-1] = 0.5 * (dedup_y[-1] + yf)
        else:
            dedup_x.append(xf)
            dedup_y.append(yf)

    if len(dedup_x) < min_pts or (dedup_x[-1] - dedup_x[0]) < 4.0:
        return None
    return np.column_stack([dedup_x, dedup_y]).astype(np.float32)


def _apply_front_annotations(
    front_mask: np.ndarray,
    front_h_px: np.ndarray,
    y_top_curve: np.ndarray,
    y_base: int,
    front_x_span: tuple[int, int],
    front_crest_pts: np.ndarray | None,
    front_floor_pts: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, tuple[int, int]]:
    """Apply user-drawn Front crest and/or floor lines onto the Front profile cleanly."""
    h_f, w_f = front_mask.shape[:2]
    xs_all = np.arange(w_f, dtype=np.float32)

    if front_floor_pts is not None:
        raw_base = np.interp(xs_all, front_floor_pts[:, 0], front_floor_pts[:, 1]).astype(np.float32)
        y_base_curve = gaussian_filter1d(raw_base, sigma=max(1.5, w_f * 0.005)).astype(np.float32)
        y_base_curve = np.clip(y_base_curve, 0.0, float(h_f - 1))
    else:
        y_base_curve = np.full(w_f, float(y_base), dtype=np.float32)

    if front_crest_pts is None and front_floor_pts is None:
        return front_mask, front_h_px, y_top_curve, y_base_curve, y_base, front_x_span

    out_mask = front_mask.copy()
    if front_crest_pts is not None:
        cx0 = int(max(0, min(w_f - 2, round(float(front_crest_pts[0, 0])))))
        cx1 = int(max(cx0 + 2, min(w_f, round(float(front_crest_pts[-1, 0])) + 1)))
        xs_c = np.arange(cx0, cx1, dtype=np.float32)
        raw_crest = np.interp(xs_c, front_crest_pts[:, 0], front_crest_pts[:, 1]).astype(np.float32)
        crest_smooth = gaussian_filter1d(raw_crest, sigma=max(1.5, w_f * 0.005)).astype(np.float32)
        crest_smooth = np.clip(crest_smooth, 0.0, float(h_f - 1))

        new_y_top = y_base_curve.copy()
        new_y_top[cx0:cx1] = np.minimum(crest_smooth, y_base_curve[cx0:cx1])
        new_span = (cx0, cx1)
    else:
        fx0, fx1 = front_x_span
        new_y_top = y_base_curve.copy()
        new_y_top[fx0:fx1] = np.minimum(y_top_curve[fx0:fx1], y_base_curve[fx0:fx1])
        new_span = front_x_span

    fx0, fx1 = new_span
    new_h_px = np.zeros(w_f, dtype=np.float32)
    new_h_px[fx0:fx1] = np.maximum(0.0, y_base_curve[fx0:fx1] - new_y_top[fx0:fx1])
    new_y_base = int(round(float(np.median(y_base_curve[fx0:fx1] if fx1 > fx0 else y_base_curve))))

    # Update binary front_mask cleanly to reflect user-traced crest/floor boundaries
    yy_col = np.arange(h_f, dtype=np.float32)[:, None]
    user_band = (yy_col >= new_y_top[None, :]) & (yy_col <= y_base_curve[None, :])
    user_band[:, :fx0] = False
    user_band[:, fx1:] = False
    if front_crest_pts is not None:
        out_mask = (user_band.astype(np.uint8) * 255)
    else:
        out_mask[yy_col > y_base_curve[None, :]] = 0

    return out_mask, new_h_px.astype(np.float32), new_y_top.astype(np.float32), y_base_curve, new_y_base, new_span


def _sample_pin_z_unit(
    pins: list[dict[str, float]],
    z_unit: np.ndarray,
    bay_rect: tuple[int, int, int, int],
) -> list[dict[str, float]]:
    """Sample normalized surface elevation z_unit at each Top-View height pin via bilinear lookup."""
    if not pins:
        return []
    ny, nx = z_unit.shape[:2]
    bx, by, bw, bh = bay_rect
    sampled: list[dict[str, float]] = []
    for p in pins:
        gx = ((p["x"] - float(bx)) / max(float(bw - 1), 1.0)) * float(nx - 1)
        gy = ((p["y"] - float(by)) / max(float(bh - 1), 1.0)) * float(ny - 1)
        if not (0.0 <= gx <= float(nx - 1) and 0.0 <= gy <= float(ny - 1)):
            continue
        x0 = int(math.floor(gx))
        y0 = int(math.floor(gy))
        x1 = min(nx - 1, x0 + 1)
        y1 = min(ny - 1, y0 + 1)
        wx = gx - float(x0)
        wy = gy - float(y0)
        zu = (
            (1.0 - wx) * (1.0 - wy) * float(z_unit[y0, x0])
            + wx * (1.0 - wy) * float(z_unit[y0, x1])
            + (1.0 - wx) * wy * float(z_unit[y1, x0])
            + wx * wy * float(z_unit[y1, x1])
        )
        sampled.append({**p, "z_unit": round(float(max(0.0, zu)), 6)})
    return sampled


def _parse_wall_ref_points(
    raw_pts: Any,
    w_img: int,
    h_img: int,
    w_orig: int | None = None,
    h_orig: int | None = None,
) -> dict[str, Any] | None:
    """Parse 2 Front-View wall height points (normalized 0..1 or pixels) into pixel span."""
    ref_w = w_orig if w_orig is not None else w_img
    ref_h = h_orig if h_orig is not None else h_img
    arr = _extract_xy_points(raw_pts, ref_w, ref_h, min_pts=2, exact_pts=2)
    if arr is None:
        return None
    if w_orig is not None and h_orig is not None:
        arr[:, 0] *= float(w_img) / max(float(w_orig), 1.0)
        arr[:, 1] *= float(h_img) / max(float(h_orig), 1.0)
    arr[:, 0] = np.clip(arr[:, 0], 0.0, max(float(w_img - 1), 1.0))
    arr[:, 1] = np.clip(arr[:, 1], 0.0, max(float(h_img - 1), 1.0))

    dy = abs(float(arr[1, 1] - arr[0, 1]))
    dist = float(np.linalg.norm(arr[1] - arr[0]))
    wall_h_px = max(dy, 0.85 * dist)
    if wall_h_px < max(8.0, 0.04 * float(h_img)):
        return None
    return {
        "wall_h_px": float(wall_h_px),
        "wall_top_y_px": int(round(min(float(arr[0, 1]), float(arr[1, 1])))),
        "wall_bot_y_px": int(round(max(float(arr[0, 1]), float(arr[1, 1])))),
        "p1": [round(float(arr[0, 0]), 1), round(float(arr[0, 1]), 1)],
        "p2": [round(float(arr[1, 0]), 1), round(float(arr[1, 1]), 1)],
    }


def _resolve_metric_calibration(
    calibration: dict[str, Any] | None,
    scale_factor: float,
    bay_rect: tuple[int, int, int, int],
    top_ratio: float,
    front_shape_hw: tuple[int, int],
    front_h_px: np.ndarray,
    front_x_span: tuple[int, int],
    y_base: int,
    shed_info_front: dict[str, Any],
    vlm_res: dict[str, Any],
    is_granular: bool,
    has_homography: bool = False,
    wall_ref_info: dict[str, Any] | None = None,
    pin_samples: list[dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Compute calibrated metric X/Y bay extents, Front px-to-m scale, and bounded Z scale."""
    cal = calibration if isinstance(calibration, dict) else {}

    bay_w_in = _parse_pos_float(_get_first(cal, "bay_width_m", "bay_width", "bayWidth"))
    bay_l_in = _parse_pos_float(_get_first(cal, "bay_length_m", "bay_length", "bayLength"))
    wall_h_in = _parse_pos_float(_get_first(cal, "wall_height_m", "wall_height", "wallHeight"))
    sf_override = _parse_pos_float(_get_first(cal, "scale_factor", "scaleFactor"))
    eff_scale_factor = sf_override if sf_override is not None else float(scale_factor)

    raw_mode = str(_get_first(cal, "mode", "calibration_mode", "calibrationMode") or "").strip().lower()
    if raw_mode in {"bay", "bay_dimensions", "dimensions", "bay_dims"}:
        use_bay_dims = (bay_w_in is not None) or (bay_l_in is not None)
    elif raw_mode in {"scale", "scale_factor", "manual"}:
        use_bay_dims = False
    else:
        use_bay_dims = (bay_w_in is not None) or (bay_l_in is not None)

    _, _, bw_proc, bh_proc = bay_rect
    bay_w_orig_px = max(float(bw_proc) / max(top_ratio, 1e-6), 8.0)
    bay_l_orig_px = max(float(bh_proc) / max(top_ratio, 1e-6), 8.0)

    if use_bay_dims:
        cal_mode = "bay_dimensions"
        if bay_w_in is not None and bay_l_in is not None:
            bay_width_m = bay_w_in
            bay_length_m = bay_l_in
        elif bay_w_in is not None:
            bay_width_m = bay_w_in
            bay_length_m = bay_w_in * (bay_l_orig_px / bay_w_orig_px)
        else:
            assert bay_l_in is not None
            bay_length_m = bay_l_in
            bay_width_m = bay_l_in * (bay_w_orig_px / bay_l_orig_px)
        top_px_to_m_x = bay_width_m / bay_w_orig_px
        top_px_to_m_y = bay_length_m / bay_l_orig_px
    else:
        cal_mode = "scale_factor"
        top_px_to_m_x = eff_scale_factor
        top_px_to_m_y = eff_scale_factor
        bay_width_m = bay_w_orig_px * top_px_to_m_x
        bay_length_m = bay_l_orig_px * top_px_to_m_y

    # Front view horizontal width in processed pixels (bounded by retaining walls when detected)
    h_front, w_front = front_shape_hw
    fx0, fx1 = front_x_span
    span_w_px = max(float(fx1 - fx0), 0.15 * float(w_front))
    x_wl = shed_info_front["x_wall_left"]
    x_wr = shed_info_front["x_wall_right"]
    if x_wl > 0 or x_wr < w_front:
        wall_span_px = max(float(x_wr - x_wl), 0.30 * float(w_front))
        front_bay_w_proc_px = max(span_w_px, 0.85 * wall_span_px)
    else:
        front_bay_w_proc_px = span_w_px

    front_px_to_m_width = bay_width_m / max(front_bay_w_proc_px, 8.0)

    raw_z_proc_px = max(float(np.max(front_h_px)), 0.0)
    raw_z_width_m = raw_z_proc_px * front_px_to_m_width

    # Oblique camera pitch & granular angle-of-repose perspective correction
    bay_ref_m = max(min(bay_width_m, bay_length_m), 1e-4)
    apply_repose = bool(is_granular or cal_mode == "bay_dimensions")
    if apply_repose:
        max_repose_ratio = 0.42 if wall_h_in is not None else 0.38
        raw_ratio = raw_z_width_m / bay_ref_m
        if raw_ratio > 0.28:
            corr_ratio = 0.28 + (max_repose_ratio - 0.28) * math.tanh((raw_ratio - 0.28) / 0.35)
            z_persp_m = corr_ratio * bay_ref_m
        else:
            z_persp_m = raw_z_width_m
    else:
        # Smooth non-granular reference object: allow taller vertical aspect up to 2.6x width
        raw_ratio = raw_z_width_m / bay_ref_m
        if raw_ratio > 2.6:
            z_persp_m = (2.6 + 0.6 * math.tanh((raw_ratio - 2.6) / 1.5)) * bay_ref_m
        else:
            z_persp_m = raw_z_width_m

    # Optional retaining wall reference height constraint & fusion
    front_px_to_m_wall: float | None = None
    z_calibrated_max_m = z_persp_m
    method_parts = []
    if has_homography:
        method_parts.append("homography_rectified")
    method_parts.append(f"front_width_matched ({bay_width_m:.2f}m / {front_bay_w_proc_px:.0f}px)")

    if wall_h_in is not None and raw_z_proc_px > 1.0:
        manual_wall_px = float(wall_ref_info["wall_h_px"]) if wall_ref_info else None
        wall_top_px = shed_info_front.get("wall_top_y_px")
        if wall_top_px is None:
            vlm_wy = vlm_res.get("front_wall_top_y_norm")
            if isinstance(vlm_wy, (int, float)) and 0.04 < float(vlm_wy) < 0.85:
                wall_top_px = int(round(float(vlm_wy) * h_front))

        vlm_summary = vlm_res.get("summary") or {}
        has_walls = bool(
            wall_ref_info is not None
            or shed_info_front.get("has_linear_trusses")
            or vlm_summary.get("concrete_walls_detected")
            or vlm_summary.get("shed_detected")
        )

        z_wall_est: float | None = None
        if manual_wall_px is not None:
            front_px_to_m_wall = wall_h_in / manual_wall_px
            hw_ratio_cv = max(0.10, min(2.4, raw_z_proc_px / manual_wall_px))
            z_wall_est = wall_h_in * hw_ratio_cv
        elif wall_top_px is not None:
            wall_h_px = float(y_base - wall_top_px)
            if 0.08 * h_front <= wall_h_px <= 0.88 * h_front:
                front_px_to_m_wall = wall_h_in / wall_h_px
                hw_ratio_cv = max(0.15, min(2.0, raw_z_proc_px / wall_h_px))
                z_wall_cv = wall_h_in * hw_ratio_cv

                vlm_hw = vlm_res.get("estimated_height_to_wall_ratio")
                if isinstance(vlm_hw, (int, float)) and 0.15 <= float(vlm_hw) <= 2.2:
                    z_wall_est = 0.65 * z_wall_cv + 0.35 * (wall_h_in * float(vlm_hw))
                else:
                    z_wall_est = z_wall_cv

        if z_wall_est is not None:
            w_wall = 0.72 if manual_wall_px is not None else (0.55 if has_walls else 0.40)
            z_fused = (1.0 - w_wall) * z_persp_m + w_wall * z_wall_est
            max_allowed = min(1.65 * wall_h_in, 0.45 * bay_ref_m)
            z_calibrated_max_m = min(z_fused, max_allowed)
            if manual_wall_px is not None:
                method_parts.append(f"manual_wall_ref (wall={wall_h_in:.2f}m, {manual_wall_px:.0f}px)")
            else:
                method_parts.append(f"wall_ref_fused (wall={wall_h_in:.2f}m)")
        else:
            max_allowed = min(1.75 * wall_h_in, 0.45 * bay_ref_m)
            z_calibrated_max_m = min(z_persp_m, max_allowed)
            method_parts.append(f"wall_capped (max={max_allowed:.2f}m)")
    else:
        method_parts.append("repose_perspective_bounded" if apply_repose else "aspect_bounded")

    # Optional Top-View elevation control pins calibration
    pin_peak_implied_m: float | None = None
    if pin_samples:
        valid_pins = [
            p for p in pin_samples
            if float(p.get("z_unit", 0.0)) > 0.08 and float(p.get("height_m", 0.0)) > 0.0
        ]
        if valid_pins:
            max_pin_h = max(float(p["height_m"]) for p in valid_pins)
            max_pin_cap = min(
                25.0,
                max(max_pin_h * 3.0, (0.65 if apply_repose else 2.8) * bay_ref_m),
            )
            implied_peaks = [
                min(float(p["height_m"]) / float(p["z_unit"]), max_pin_cap)
                for p in valid_pins
            ]
            pin_peak_implied_m = max(implied_peaks)
            z_calibrated_max_m = min(
                max_pin_cap,
                0.78 * pin_peak_implied_m + 0.22 * z_calibrated_max_m,
            )
            method_parts.append(f"height_pins_cal ({len(valid_pins)} pins, peak={pin_peak_implied_m:.2f}m)")

    z_scale_ratio = (z_calibrated_max_m / raw_z_width_m) if raw_z_width_m > 1e-6 else 1.0
    front_px_to_m_eff = front_px_to_m_width * z_scale_ratio

    return {
        "calibration_mode": cal_mode,
        "bay_width_m": float(bay_width_m),
        "bay_length_m": float(bay_length_m),
        "wall_height_m": wall_h_in,
        "top_px_to_m_x": float(top_px_to_m_x),
        "top_px_to_m_y": float(top_px_to_m_y),
        "front_px_to_m_width": float(front_px_to_m_width),
        "front_px_to_m_wall": float(front_px_to_m_wall) if front_px_to_m_wall is not None else None,
        "front_px_to_m_eff": float(front_px_to_m_eff),
        "front_bay_w_proc_px": float(front_bay_w_proc_px),
        "raw_z_proc_px": float(raw_z_proc_px),
        "raw_z_width_m": float(raw_z_width_m),
        "z_persp_m": float(z_persp_m),
        "z_calibrated_max_m": float(z_calibrated_max_m),
        "calibration_method": " + ".join(method_parts),
        "scale_factor_input": float(eff_scale_factor),
        "homography_applied": bool(has_homography),
        "wall_ref_applied": bool(wall_ref_info is not None and wall_h_in is not None),
        "pin_peak_implied_m": float(pin_peak_implied_m) if pin_peak_implied_m is not None else None,
    }


def _build_overlay_views(
    top_proc: np.ndarray,
    front_proc: np.ndarray,
    top_mask: np.ndarray,
    top_cnt: np.ndarray,
    bay_rect: tuple[int, int, int, int],
    ridge_top: np.ndarray,
    front_mask: np.ndarray,
    y_top_curve: np.ndarray,
    y_base: int,
    shed_info_front: dict[str, Any],
    cal_info: dict[str, Any],
    z_max_m: float,
    y_base_curve: np.ndarray | None = None,
    top_poly_pts: np.ndarray | None = None,
    top_pins: list[dict[str, float]] | None = None,
    front_crest_pts: np.ndarray | None = None,
    front_floor_pts: np.ndarray | None = None,
    wall_ref_info: dict[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Render Stage 6: Calibrated Bay, Crest & User Annotation Overlay for Top and Front views."""
    top_overlay = top_proc.copy()
    green_top = np.zeros_like(top_proc)
    green_top[top_mask > 0] = (0, 195, 75)
    top_overlay = cv2.addWeighted(top_overlay, 0.72, green_top, 0.28, 0)

    crest_overlay = (ridge_top > 0.56) & (top_mask > 0)
    top_overlay[crest_overlay] = (255, 220, 40)

    cv2.drawContours(top_overlay, [top_cnt], -1, (255, 255, 0), 2, cv2.LINE_AA)
    bx, by, bw, bh = bay_rect
    cv2.rectangle(top_overlay, (bx, by), (bx + bw, by + bh), (0, 210, 255), 3)

    if top_poly_pts is not None and len(top_poly_pts) >= 3:
        poly_int = np.round(top_poly_pts).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(top_overlay, [poly_int], isClosed=True, color=(50, 255, 80), thickness=2, lineType=cv2.LINE_AA)
        for px_f, py_f in top_poly_pts:
            cv2.circle(top_overlay, (int(round(px_f)), int(round(py_f))), 4, (50, 255, 80), -1, cv2.LINE_AA)

    if top_pins:
        for pin in top_pins:
            px_i, py_i = int(round(pin["x"])), int(round(pin["y"]))
            cv2.circle(top_overlay, (px_i, py_i), 7, (20, 24, 32), -1, cv2.LINE_AA)
            cv2.circle(top_overlay, (px_i, py_i), 6, (0, 210, 255), 2, cv2.LINE_AA)
            cv2.drawMarker(top_overlay, (px_i, py_i), (255, 255, 255), cv2.MARKER_CROSS, 10, 1, cv2.LINE_AA)
            lbl = f"{pin['height_m']:.2f}m"
            (tw, th), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
            tx = min(top_overlay.shape[1] - tw - 8, max(4, px_i + 8))
            ty = max(th + 8, py_i - 4)
            cv2.rectangle(top_overlay, (tx - 3, ty - th - 3), (tx + tw + 3, ty + 3), (18, 22, 28), -1)
            cv2.putText(top_overlay, lbl, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (80, 255, 160), 1, cv2.LINE_AA)

    bay_lbl = f"Calibrated Bay: {cal_info['bay_width_m']:.2f}m x {cal_info['bay_length_m']:.2f}m"
    cv2.putText(
        top_overlay,
        bay_lbl,
        (max(8, bx + 6), max(22, by - 8 if by > 28 else by + 22)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.50,
        (0, 220, 255),
        2,
        cv2.LINE_AA,
    )

    front_overlay = front_proc.copy()
    green_front = np.zeros_like(front_proc)
    green_front[front_mask > 0] = (0, 195, 75)
    front_overlay = cv2.addWeighted(front_overlay, 0.72, green_front, 0.28, 0)

    w_front, h_front = front_proc.shape[1], front_proc.shape[0]
    y_ceil = shed_info_front["y_ceiling"]
    if np.any(y_ceil > 6):
        ceil_pts = np.column_stack([np.arange(w_front), y_ceil]).reshape(-1, 1, 2)
        cv2.polylines(front_overlay, [ceil_pts], isClosed=False, color=(60, 120, 255), thickness=2, lineType=cv2.LINE_AA)
    x_wl, x_wr = shed_info_front["x_wall_left"], shed_info_front["x_wall_right"]
    if x_wl > 0:
        cv2.line(front_overlay, (x_wl, 0), (x_wl, h_front - 1), (0, 140, 255), 2, cv2.LINE_AA)
    if x_wr < w_front:
        cv2.line(front_overlay, (x_wr, 0), (x_wr, h_front - 1), (0, 140, 255), 2, cv2.LINE_AA)

    wall_top_px = shed_info_front.get("wall_top_y_px")
    if cal_info.get("wall_height_m") is not None and wall_top_px is not None and 4 < wall_top_px < y_base:
        for sx in range(0, w_front, 16):
            cv2.line(front_overlay, (sx, wall_top_px), (min(w_front - 1, sx + 8), wall_top_px), (80, 190, 255), 2)
        cv2.putText(
            front_overlay,
            f"Wall Ref: {cal_info['wall_height_m']:.2f}m",
            (10, max(20, wall_top_px - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            (95, 200, 255),
            1,
            cv2.LINE_AA,
        )

    if wall_ref_info is not None:
        p1 = tuple(int(round(v)) for v in wall_ref_info["p1"])
        p2 = tuple(int(round(v)) for v in wall_ref_info["p2"])
        cv2.line(front_overlay, p1, p2, (255, 100, 255), 3, cv2.LINE_AA)
        cv2.circle(front_overlay, p1, 5, (255, 100, 255), -1, cv2.LINE_AA)
        cv2.circle(front_overlay, p2, 5, (255, 100, 255), -1, cv2.LINE_AA)

    if y_base_curve is not None and y_base_curve.shape[0] == w_front:
        floor_line_pts = np.column_stack([np.arange(w_front), np.round(y_base_curve).astype(np.int32)]).reshape(-1, 1, 2)
        floor_col = (215, 225, 45) if front_floor_pts is not None else (0, 180, 255)
        cv2.polylines(front_overlay, [floor_line_pts], isClosed=False, color=floor_col, thickness=2, lineType=cv2.LINE_AA)
    else:
        cv2.line(front_overlay, (0, y_base), (w_front - 1, y_base), (0, 180, 255), 2, cv2.LINE_AA)

    if front_floor_pts is not None:
        for fx_p, fy_p in front_floor_pts:
            cv2.circle(front_overlay, (int(round(fx_p)), int(round(fy_p))), 4, (215, 225, 45), -1, cv2.LINE_AA)

    pts = np.column_stack([np.arange(w_front), np.round(y_top_curve).astype(np.int32)]).reshape(-1, 1, 2)
    crest_col = (235, 80, 255) if front_crest_pts is not None else (255, 255, 0)
    cv2.polylines(front_overlay, [pts], isClosed=False, color=crest_col, thickness=3, lineType=cv2.LINE_AA)
    if front_crest_pts is not None:
        for cx_p, cy_p in front_crest_pts:
            cv2.circle(front_overlay, (int(round(cx_p)), int(round(cy_p))), 4, (235, 80, 255), -1, cv2.LINE_AA)

    cv2.putText(
        front_overlay,
        f"Peak Z: {z_max_m:.2f}m ({cal_info['front_px_to_m_eff']*1000:.2f} mm/px)",
        (10, 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.50,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )

    return top_overlay, front_overlay


def _prepare_normalized_surface(
    top_mask: np.ndarray,
    bay_mask: np.ndarray,
    bay_rect: tuple[int, int, int, int],
    top_l: np.ndarray,
    ridge_top: np.ndarray,
    shading_delta_top: np.ndarray,
    front_h_px: np.ndarray,
    front_x_span: tuple[int, int],
    nx: int = _GRID_NX,
    ny: int = _GRID_NY,
) -> dict[str, Any]:
    """Compute calibration-independent normalized 2D wave elevation grid for <10 ms recalibration."""
    bx, by, bw, bh = bay_rect
    pile_crop = (top_mask[by : by + bh, bx : bx + bw] > 0).astype(np.float32)
    bay_crop = (bay_mask[by : by + bh, bx : bx + bw] > 0).astype(np.float32)
    l_crop = top_l[by : by + bh, bx : bx + bw].astype(np.float32)
    r_crop = ridge_top[by : by + bh, bx : bx + bw].astype(np.float32)
    sfs_crop = shading_delta_top[by : by + bh, bx : bx + bw].astype(np.float32)

    bay_grid = cv2.resize(bay_crop, (nx, ny), interpolation=cv2.INTER_NEAREST) > 0.5
    pile_grid = np.clip(cv2.resize(pile_crop, (nx, ny), interpolation=cv2.INTER_LINEAR), 0.0, 1.0)
    pile_grid[~bay_grid] = 0.0

    bay_area_cells = max(int(np.count_nonzero(bay_grid)), 1)
    fill_ratio = float(np.sum(pile_grid[bay_grid])) / float(bay_area_cells)

    cdy = max(2, ny // 7)
    cdx = max(2, nx // 7)
    corner_occ = float(
        np.mean(
            [
                np.mean(pile_grid[:cdy, :cdx]),
                np.mean(pile_grid[:cdy, -cdx:]),
                np.mean(pile_grid[-cdy:, :cdx]),
                np.mean(pile_grid[-cdy:, -cdx:]),
            ]
        )
    )

    full_bay_bed = (fill_ratio > 0.84) and (corner_occ > 0.55)
    src_crop = bay_crop if full_bay_bed else pile_crop
    dist_px = cv2.distanceTransform((src_crop > 0.5).astype(np.uint8), cv2.DIST_L2, 5)
    max_d = max(float(np.max(dist_px)), 1.0)
    dist_grid = cv2.resize(dist_px / max_d, (nx, ny), interpolation=cv2.INTER_AREA)

    if full_bay_bed:
        dome_env = np.clip(dist_grid / 0.14, 0.50, 1.0)
    else:
        dome_env = np.power(np.clip(dist_grid, 0.0, 1.0), 0.55) * pile_grid
    dome_env[~bay_grid] = 0.0

    l_grid = cv2.resize(l_crop, (nx, ny), interpolation=cv2.INTER_AREA)
    r_grid = cv2.resize(r_crop, (nx, ny), interpolation=cv2.INTER_AREA)
    sfs_grid = cv2.resize(sfs_crop, (nx, ny), interpolation=cv2.INTER_AREA)

    l_broad = gaussian_filter(l_grid, sigma=max(4.0, 0.12 * min(nx, ny)))
    l_wave_med = gaussian_filter(l_grid, sigma=1.4) - l_broad
    wave_raw = 0.65 * l_wave_med + 0.35 * (r_grid * 35.0)

    inside = bay_grid & (dome_env > 0.05)
    if np.any(inside):
        vals = wave_raw[inside]
        lo_v, hi_v = float(np.percentile(vals, 5)), float(np.percentile(vals, 95))
        scale_v = max(hi_v - lo_v, 1e-4)
        wave_norm = np.clip(2.0 * (wave_raw - 0.5 * (lo_v + hi_v)) / scale_v, -1.0, 1.0)
    else:
        wave_norm = np.zeros((ny, nx), dtype=np.float32)

    has_sfs = bool(np.any(inside) and float(np.std(sfs_grid[inside])) > 0.04)
    if has_sfs:
        wave_cue = 0.50 * wave_norm + 0.50 * np.clip(sfs_grid, -1.0, 1.0)
    else:
        wave_cue = wave_norm

    wave_strength = 0.28 if (np.any(inside) and np.std(wave_cue[inside]) > 0.22) else 0.14
    rel_elev = dome_env * np.clip(1.0 + wave_strength * wave_cue, 0.35, 1.35)
    rel_elev = gaussian_filter(rel_elev.astype(np.float64), sigma=0.9)
    rel_elev[~bay_grid] = 0.0

    fx0, fx1 = front_x_span
    front_active = front_h_px[fx0:fx1] if fx1 > fx0 else front_h_px
    gx_cols = np.where(np.any(bay_grid, axis=0))[0]
    front_interp_unit = np.zeros(nx, dtype=np.float64)
    if gx_cols.size > 0 and front_active.size > 0:
        gx0, gx1 = int(gx_cols[0]), int(gx_cols[-1]) + 1
        span_n = gx1 - gx0
        front_interp_unit[gx0:gx1] = np.interp(
            np.linspace(0, len(front_active) - 1, span_n),
            np.arange(len(front_active)),
            front_active,
        )

    col_peaks = np.max(rel_elev, axis=0)
    col_peaks_smooth = gaussian_filter1d(col_peaks, sigma=2.0)
    norm_factor = np.where(col_peaks_smooth > 0.15, 1.0 / np.maximum(col_peaks_smooth, 0.55), 0.0)
    rel_norm = np.clip(rel_elev * norm_factor[None, :], 0.0, 1.08)

    z_unit = rel_norm * front_interp_unit[None, :]
    z_unit = gaussian_filter(z_unit, sigma=0.75)
    z_unit[~bay_grid] = 0.0
    z_unit = np.maximum(z_unit, 0.0)
    z_unit_max = float(np.max(z_unit))
    if z_unit_max > 1e-8:
        z_unit = z_unit / z_unit_max

    return {
        "nx": nx,
        "ny": ny,
        "z_unit": z_unit,
        "fill_ratio": fill_ratio,
    }


def _scale_normalized_surface(
    norm_state: dict[str, Any],
    cal_info: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, tuple[float, float, float, float], float]:
    """Scale unit-height normalized surface grid to metric (X, Y, Z) and volume in <2 ms."""
    nx = int(norm_state["nx"])
    ny = int(norm_state["ny"])
    bay_w_m = cal_info["bay_width_m"]
    bay_l_m = cal_info["bay_length_m"]
    x_1d = np.linspace(0.0, bay_w_m, nx, dtype=np.float64)
    y_1d = np.linspace(0.0, bay_l_m, ny, dtype=np.float64)
    X, Y = np.meshgrid(x_1d, y_1d)
    bay_bounds_m = (0.0, float(bay_w_m), 0.0, float(bay_l_m))

    z_target_max = float(cal_info["z_calibrated_max_m"])
    Z = np.maximum(norm_state["z_unit"] * z_target_max, 0.0)
    dx = bay_w_m / float(nx)
    dy = bay_l_m / float(ny)
    volume = float(np.sum(Z) * dx * dy)
    return X, Y, Z, volume, bay_bounds_m, float(norm_state["fill_ratio"])


def _build_calibrated_surface_grid(
    top_mask: np.ndarray,
    bay_mask: np.ndarray,
    bay_rect: tuple[int, int, int, int],
    top_l: np.ndarray,
    ridge_top: np.ndarray,
    shading_delta_top: np.ndarray,
    front_h_px: np.ndarray,
    front_x_span: tuple[int, int],
    cal_info: dict[str, Any],
    nx: int = _GRID_NX,
    ny: int = _GRID_NY,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, tuple[float, float, float, float], float]:
    """Reconstruct calibrated 3D wave surface Z(X,Y) over the bay footprint [0,W] x [0,L]."""
    norm_state = _prepare_normalized_surface(
        top_mask=top_mask,
        bay_mask=bay_mask,
        bay_rect=bay_rect,
        top_l=top_l,
        ridge_top=ridge_top,
        shading_delta_top=shading_delta_top,
        front_h_px=front_h_px,
        front_x_span=front_x_span,
        nx=nx,
        ny=ny,
    )
    return _scale_normalized_surface(norm_state, cal_info)


def _build_stage6_heatmaps(
    top_proc: np.ndarray,
    front_proc: np.ndarray,
    Z: np.ndarray,
    bay_rect: tuple[int, int, int, int],
    y_top_curve: np.ndarray,
    y_base: int,
    y_base_curve: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Render Stage 7: 2D Wave Elevation Heatmap for Top and Front views."""
    h_t, w_t = top_proc.shape[:2]
    z_max = max(float(np.max(Z)), 1e-6)
    z_norm = np.clip(Z / z_max, 0.0, 1.0).astype(np.float32)

    bx, by, bw, bh = bay_rect
    z_bay_up = cv2.resize(z_norm, (bw, bh), interpolation=cv2.INTER_CUBIC)
    z_bay_up = np.clip(z_bay_up, 0.0, 1.0)

    z_up = np.zeros((h_t, w_t), dtype=np.float32)
    z_up[by : by + bh, bx : bx + bw] = z_bay_up
    heat_top = cv2.applyColorMap((z_up * 255.0).astype(np.uint8), cv2.COLORMAP_TURBO)

    bg_gray = cv2.cvtColor(cv2.cvtColor(top_proc, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    bg_dark = (bg_gray.astype(np.float32) * 0.45).astype(np.uint8)

    bay_mask = np.zeros((h_t, w_t), dtype=bool)
    bay_mask[by : by + bh, bx : bx + bw] = True
    active = bay_mask & (z_up > 0.02)

    top_hm = bg_dark.copy()
    blended_bay = cv2.addWeighted(top_proc, 0.28, heat_top, 0.72, 0)
    top_hm[active] = blended_bay[active]

    for lvl in np.linspace(0.18, 0.88, 6):
        iso_bin = ((z_up >= lvl) & bay_mask).astype(np.uint8) * 255
        cnts, _ = cv2.findContours(iso_bin, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(top_hm, cnts, -1, (245, 245, 245), 1, cv2.LINE_AA)

    cv2.rectangle(top_hm, (bx, by), (bx + bw, by + bh), (0, 215, 255), 3)

    py, px = np.unravel_index(np.argmax(z_up * bay_mask), z_up.shape)
    cv2.drawMarker(top_hm, (int(px), int(py)), (255, 255, 255), cv2.MARKER_CROSS, 16, 2, cv2.LINE_AA)
    cv2.putText(
        top_hm,
        f"Peak Z: {z_max:.2f} m",
        (max(8, bx + 6), max(22, by + 22)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )

    bar_w = max(14, int(0.025 * w_t))
    bar_h = max(80, int(0.32 * h_t))
    bx_bar = max(4, w_t - bar_w - 12)
    by_bar = 14
    grad_col = np.linspace(255, 0, bar_h, dtype=np.uint8)[:, None]
    bar_img = cv2.applyColorMap(np.repeat(grad_col, bar_w, axis=1), cv2.COLORMAP_TURBO)
    top_hm[by_bar : by_bar + bar_h, bx_bar : bx_bar + bar_w] = bar_img
    cv2.rectangle(top_hm, (bx_bar, by_bar), (bx_bar + bar_w, by_bar + bar_h), (240, 240, 240), 1)

    h_f, w_f = front_proc.shape[:2]
    front_hm = (front_proc.astype(np.float32) * 0.45).astype(np.uint8)
    y_grid = np.arange(h_f, dtype=np.float32)[:, None]
    y_base_arr = (
        y_base_curve[None, :]
        if (y_base_curve is not None and y_base_curve.shape[0] == w_f)
        else np.full((1, w_f), float(y_base), dtype=np.float32)
    )
    h_col = np.maximum(0.0, y_base_arr - y_top_curve[None, :])
    h_max_px = max(float(np.max(h_col)), 1.0)
    fill_mask = (y_grid >= y_top_curve[None, :]) & (y_grid <= y_base_arr) & (h_col > 1.0)

    rel_z_front = np.clip((y_base_arr - y_grid) / h_max_px, 0.0, 1.0).astype(np.float32)
    front_heat = cv2.applyColorMap((rel_z_front * 255.0).astype(np.uint8), cv2.COLORMAP_TURBO)
    front_blend = cv2.addWeighted(front_proc, 0.25, front_heat, 0.75, 0)
    front_hm[fill_mask] = front_blend[fill_mask]

    if y_base_curve is not None and y_base_curve.shape[0] == w_f:
        base_pts = np.column_stack([np.arange(w_f), np.round(y_base_curve).astype(np.int32)]).reshape(-1, 1, 2)
        cv2.polylines(front_hm, [base_pts], isClosed=False, color=(0, 200, 255), thickness=2, lineType=cv2.LINE_AA)
    else:
        cv2.line(front_hm, (0, y_base), (w_f - 1, y_base), (0, 200, 255), 2, cv2.LINE_AA)
    pts = np.column_stack([np.arange(w_f), np.round(y_top_curve).astype(np.int32)]).reshape(-1, 1, 2)
    cv2.polylines(front_hm, [pts], isClosed=False, color=(255, 255, 255), thickness=2, lineType=cv2.LINE_AA)
    cv2.putText(
        front_hm,
        f"Crest Profile (Max {z_max:.2f} m)",
        (12, 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )

    return top_hm, front_hm


def _render_3d_surface_plot(
    X: np.ndarray,
    Y: np.ndarray,
    Z: np.ndarray,
    volume: float,
    bay_bounds_m: tuple[float, float, float, float],
    cal_info: dict[str, Any],
) -> str:
    """Render a true 1:1:1 metric-proportioned hillshaded 3D wave-surface plot."""
    fig = plt.figure(figsize=(8.2, 6.2), dpi=135)
    try:
        ax = fig.add_subplot(111, projection="3d")
        bx0, bx1, by0, by1 = bay_bounds_m
        bay_w = max(bx1 - bx0, 1e-3)
        bay_l = max(by1 - by0, 1e-3)
        z_peak = float(np.max(Z))
        pos_z = Z[Z > 0]
        z_mean = float(np.mean(pos_z)) if pos_z.size > 0 else 0.0
        wall_h_ref = cal_info.get("wall_height_m")

        z_lim = max(
            z_peak * 1.24,
            (float(wall_h_ref) * 1.12) if wall_h_ref is not None else 0.0,
            0.12 * max(bay_w, bay_l),
            1e-3,
        )

        cmap = plt.get_cmap("terrain")
        norm = Normalize(vmin=0.0, vmax=max(z_peak, 1e-4))
        ls = LightSource(azdeg=315, altdeg=40)
        shaded_rgb = ls.shade(Z, cmap=cmap, norm=norm, vert_exag=1.0, blend_mode="soft")

        ax.plot_surface(
            X,
            Y,
            Z,
            facecolors=shaded_rgb,
            rstride=1,
            cstride=1,
            linewidth=0.12,
            edgecolor=(0.15, 0.18, 0.22, 0.18),
            antialiased=True,
            shade=False,
        )

        if z_peak > 1e-5:
            levels = np.linspace(0.12 * z_peak, 0.92 * z_peak, 7)
            ax.contour(X, Y, Z, levels=levels, zdir="z", offset=0.0, cmap="viridis", linewidths=0.85, alpha=0.8)

        sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
        sm.set_array([])
        fig.colorbar(sm, ax=ax, shrink=0.52, aspect=14, pad=0.16, label="Height Z (m)")

        floor = [[[bx0, by0, 0.0], [bx1, by0, 0.0], [bx1, by1, 0.0], [bx0, by1, 0.0]]]
        ax.add_collection3d(Poly3DCollection(floor, alpha=0.22, facecolor="#475569", edgecolor="#1e293b", linewidths=1.4))

        wall_h = float(wall_h_ref) if wall_h_ref is not None else (z_lim * 0.85)
        walls = [
            [[bx0, by1, 0.0], [bx1, by1, 0.0], [bx1, by1, wall_h], [bx0, by1, wall_h]],
            [[bx0, by0, 0.0], [bx0, by1, 0.0], [bx0, by1, wall_h], [bx0, by0, wall_h]],
            [[bx1, by0, 0.0], [bx1, by1, 0.0], [bx1, by1, wall_h], [bx1, by0, wall_h]],
        ]
        ax.add_collection3d(
            Poly3DCollection(walls, alpha=0.10, facecolor="#94a3b8", edgecolor="#334155", linewidths=1.1)
        )
        ax.plot([bx0, bx1], [by0, by0], [0.0, 0.0], color="#f59e0b", linewidth=2.0)
        ax.plot([bx0, bx0, bx1, bx1], [by0, by1, by1, by0], [wall_h] * 4, color="#eab308", linewidth=1.6, alpha=0.85)

        pad_x = bay_w * 0.06
        pad_y = bay_l * 0.06
        ax.set_xlim(bx0 - pad_x, bx1 + pad_x)
        ax.set_ylim(by0 - pad_y, by1 + pad_y)
        ax.set_zlim(0.0, z_lim)

        span_x = bay_w + 2.0 * pad_x
        span_y = bay_l + 2.0 * pad_y
        # True 1:1:1 physical metric aspect (with mild minimum Z visibility guard for ultra-flat inputs)
        aspect_z = max(z_lim, 0.16 * max(span_x, span_y))
        ax.set_box_aspect((span_x, span_y, aspect_z))

        ax.set_xlabel("X (m)", labelpad=8)
        ax.set_ylabel("Y (m)", labelpad=8)
        ax.set_zlabel("Z (m)", labelpad=8)
        wall_note = f"  |  Wall: {float(wall_h_ref):.2f}m" if wall_h_ref is not None else ""
        ax.set_title(
            f"Calibrated 1:1:1 3D Wave Surface | Volume: {volume:.2f} m³\n"
            f"Bay: {bay_w:.2f}m × {bay_l:.2f}m{wall_note}  |  Peak Z: {z_peak:.2f}m  |  Mean Z: {z_mean:.2f}m",
            fontsize=10.2,
            fontweight="bold",
            pad=12,
        )
        ax.view_init(elev=28, azim=-48)

        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", pad_inches=0.18, dpi=135)
        buf.seek(0)
        encoded = base64.b64encode(buf.read()).decode("ascii")
        return f"data:image/png;base64,{encoded}"
    finally:
        plt.close(fig)


def _export_surface_mesh(
    X: np.ndarray,
    Y: np.ndarray,
    Z: np.ndarray,
    nx_mesh: int = _MESH_NX,
    ny_mesh: int = _MESH_NY,
) -> dict[str, list[list[float]]]:
    """Downsample (X, Y, Z) to a compact finite 40x40 float grid for interactive UI rendering."""
    x_ds = cv2.resize(X.astype(np.float64), (nx_mesh, ny_mesh), interpolation=cv2.INTER_AREA)
    y_ds = cv2.resize(Y.astype(np.float64), (nx_mesh, ny_mesh), interpolation=cv2.INTER_AREA)
    z_ds = cv2.resize(Z.astype(np.float64), (nx_mesh, ny_mesh), interpolation=cv2.INTER_AREA)
    z_ds = np.maximum(np.nan_to_num(z_ds, nan=0.0, posinf=0.0, neginf=0.0), 0.0)
    x_ds = np.nan_to_num(x_ds, nan=0.0, posinf=0.0, neginf=0.0)
    y_ds = np.nan_to_num(y_ds, nan=0.0, posinf=0.0, neginf=0.0)

    return {
        "x": [[round(float(v), 4) for v in row] for row in x_ds],
        "y": [[round(float(v), 4) for v in row] for row in y_ds],
        "z": [[round(float(v), 4) for v in row] for row in z_ds],
    }


def _build_calibration_metrics(
    cal_info: dict[str, Any],
    z_max_m: float,
    z_mean_m: float,
    pile_fill_fraction: float,
    is_granular: bool,
    annotations_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble JSON-safe calibration_metrics dict from resolved calibration state."""
    ann_out = dict(annotations_summary) if isinstance(annotations_summary, dict) else {
        "homography_corners_count": 4 if cal_info.get("homography_applied") else 0,
        "wall_ref_points_count": 2 if cal_info.get("wall_ref_applied") else 0,
        "top_pile_polygon_points": 0,
        "top_height_pins_count": 0,
        "front_crest_points_count": 0,
        "front_floor_points_count": 0,
        "has_user_annotations": bool(cal_info.get("homography_applied") or cal_info.get("wall_ref_applied")),
    }
    ann_out["pin_peak_implied_m"] = (
        round(cal_info["pin_peak_implied_m"], 4) if cal_info.get("pin_peak_implied_m") is not None else None
    )
    return {
        "calibration_mode": cal_info["calibration_mode"],
        "bay_width_m": round(cal_info["bay_width_m"], 4),
        "bay_length_m": round(cal_info["bay_length_m"], 4),
        "bay_area_m2": round(cal_info["bay_width_m"] * cal_info["bay_length_m"], 4),
        "wall_height_m": round(cal_info["wall_height_m"], 4) if cal_info["wall_height_m"] is not None else None,
        "z_max_m": round(z_max_m, 4),
        "z_mean_m": round(z_mean_m, 4),
        "pile_fill_fraction": round(pile_fill_fraction, 4),
        "top_px_to_m_x": round(cal_info["top_px_to_m_x"], 6),
        "top_px_to_m_y": round(cal_info["top_px_to_m_y"], 6),
        "front_px_to_m": round(cal_info["front_px_to_m_eff"], 6),
        "front_px_to_m_width": round(cal_info["front_px_to_m_width"], 6),
        "front_px_to_m_wall": round(cal_info["front_px_to_m_wall"], 6) if cal_info["front_px_to_m_wall"] is not None else None,
        "front_bay_width_px": int(round(cal_info["front_bay_w_proc_px"])),
        "raw_front_peak_px": int(round(cal_info["raw_z_proc_px"])),
        "raw_unbounded_z_m": round(cal_info["raw_z_width_m"], 4),
        "perspective_corrected_z_m": round(cal_info["z_persp_m"], 4),
        "aspect_ratio_z_over_bay": round(z_max_m / max(min(cal_info["bay_width_m"], cal_info["bay_length_m"]), 1e-6), 4),
        "calibration_method": cal_info["calibration_method"],
        "is_granular_pile": bool(is_granular),
        "scale_factor_input": round(cal_info["scale_factor_input"], 6),
        "homography_applied": bool(cal_info.get("homography_applied")),
        "wall_ref_applied": bool(cal_info.get("wall_ref_applied")),
        "annotations_summary": ann_out,
    }


def _build_surface_cache_key(
    top_proc: np.ndarray,
    front_proc: np.ndarray,
    solar_ctx_cv: dict[str, Any] | None,
    homography_corners_top: Any,
    wall_ref_points_front: Any,
    vlm_provider: str,
    vlm_model: str | None,
    has_api_key: bool,
    cv_cfg: dict[str, Any] | None = None,
    top_poly_pts: Any = None,
    top_pins: Any = None,
    front_crest_pts: Any = None,
    front_floor_pts: Any = None,
) -> str:
    """Compute a stable SHA256 cache key for intermediate CV/VLM surface state."""
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(top_proc).tobytes())
    h.update(str(top_proc.shape).encode("utf-8"))
    h.update(np.ascontiguousarray(front_proc).tobytes())
    h.update(str(front_proc.shape).encode("utf-8"))
    payload = {
        "solar": solar_ctx_cv if isinstance(solar_ctx_cv, dict) else None,
        "homography": homography_corners_top,
        "wall_ref": wall_ref_points_front,
        "vlm_provider": vlm_provider,
        "vlm_model": vlm_model,
        "has_api_key": has_api_key,
        "cv_cfg": cv_cfg,
        "top_poly": top_poly_pts,
        "top_pins": top_pins,
        "front_crest": front_crest_pts,
        "front_floor": front_floor_pts,
    }
    h.update(json.dumps(payload, sort_keys=True, default=str).encode("utf-8"))
    return h.hexdigest()[:24]


def _calibration_signature(calibration: dict[str, Any] | None, scale_factor: float) -> str:
    """Stable signature of metric calibration inputs for lazy render memoization."""
    cal = calibration if isinstance(calibration, dict) else {}
    return json.dumps({"sf": round(float(scale_factor), 8), "cal": cal}, sort_keys=True, default=str)


def recalibrate_cached_surface(
    cache_key: str,
    calibration: dict[str, Any] | None = None,
    scale_factor: float = 0.01,
) -> dict[str, Any]:
    """Recompute metric volume, surface_mesh, and calibration_metrics in <10 ms from cached CV/VLM state."""
    sf_val = float(scale_factor)
    if not math.isfinite(sf_val) or sf_val <= 0.0:
        raise ValueError("scale_factor must be a finite number greater than 0.")
    cal_cfg = calibration if isinstance(calibration, dict) else {}
    sf_override = _parse_pos_float(_get_first(cal_cfg, "scale_factor", "scaleFactor"))
    eff_sf = sf_override if sf_override is not None else sf_val

    with _SURFACE_CACHE_LOCK:
        entry = _SURFACE_CACHE.get(cache_key)
        if entry is None:
            raise KeyError(f"Calibration cache key '{cache_key}' not found or expired.")
        _SURFACE_CACHE.move_to_end(cache_key)
        snap = dict(entry)

    cal_info = _resolve_metric_calibration(
        calibration=cal_cfg,
        scale_factor=eff_sf,
        bay_rect=snap["bay_rect"],
        top_ratio=snap["top_ratio"],
        front_shape_hw=snap["front_shape_hw"],
        front_h_px=snap["front_h_px"],
        front_x_span=snap["front_x_span"],
        y_base=snap["y_base"],
        shed_info_front=snap["shed_info_front"],
        vlm_res=snap["vlm_res"],
        is_granular=snap["is_granular"],
        has_homography=snap["has_homography"],
        wall_ref_info=snap["wall_ref_info"],
        pin_samples=snap.get("pin_samples"),
    )

    X, Y, Z, volume, bay_bounds_m, pile_fill_fraction = _scale_normalized_surface(
        snap["norm_surface"],
        cal_info,
    )
    z_max_m = float(np.max(Z))
    pos_z = Z[Z > 0]
    z_mean_m = float(np.mean(pos_z)) if pos_z.size > 0 else 0.0

    surface_mesh = _export_surface_mesh(X, Y, Z, nx_mesh=_MESH_NX, ny_mesh=_MESH_NY)
    calibration_metrics = _build_calibration_metrics(
        cal_info=cal_info,
        z_max_m=z_max_m,
        z_mean_m=z_mean_m,
        pile_fill_fraction=pile_fill_fraction,
        is_granular=snap["is_granular"],
        annotations_summary=snap.get("annotations_summary"),
    )

    cal_sig = _calibration_signature(cal_cfg, eff_sf)
    with _SURFACE_CACHE_LOCK:
        if cache_key in _SURFACE_CACHE:
            _SURFACE_CACHE[cache_key]["latest_render_state"] = {
                "X": X,
                "Y": Y,
                "Z": Z,
                "volume": float(volume),
                "bay_bounds_m": bay_bounds_m,
                "cal_info": cal_info,
                "cal_sig": cal_sig,
                "render_png": None,
            }

    return {
        "cache_key": cache_key,
        "volume": float(volume),
        "scale_factor": eff_sf,
        "surface_mesh": surface_mesh,
        "calibration_metrics": calibration_metrics,
        "grid_shape": [_GRID_NY, _GRID_NX],
    }


def render_surface_3d_png(
    cache_key: str | None = None,
    surface_mesh: dict[str, Any] | None = None,
    calibration_metrics: dict[str, Any] | None = None,
    volume: float | None = None,
) -> str:
    """Lazily render the Matplotlib 3D hillshaded surface PNG from cached state or mesh."""
    if cache_key:
        with _SURFACE_CACHE_LOCK:
            entry = _SURFACE_CACHE.get(cache_key)
            render_state = dict(entry["latest_render_state"]) if (entry and entry.get("latest_render_state")) else None
        if render_state is not None:
            if render_state.get("render_png"):
                return str(render_state["render_png"])
            png_uri = _render_3d_surface_plot(
                render_state["X"],
                render_state["Y"],
                render_state["Z"],
                render_state["volume"],
                render_state["bay_bounds_m"],
                render_state["cal_info"],
            )
            with _SURFACE_CACHE_LOCK:
                if cache_key in _SURFACE_CACHE and _SURFACE_CACHE[cache_key].get("latest_render_state"):
                    if _SURFACE_CACHE[cache_key]["latest_render_state"].get("cal_sig") == render_state.get("cal_sig"):
                        _SURFACE_CACHE[cache_key]["latest_render_state"]["render_png"] = png_uri
            return png_uri

    if isinstance(surface_mesh, dict) and all(k in surface_mesh for k in ("x", "y", "z")):
        X = np.asarray(surface_mesh["x"], dtype=np.float64)
        Y = np.asarray(surface_mesh["y"], dtype=np.float64)
        Z = np.asarray(surface_mesh["z"], dtype=np.float64)
        if X.ndim != 2 or Y.shape != X.shape or Z.shape != X.shape:
            raise ValueError("Invalid surface_mesh grid dimensions.")
        bx0, bx1 = float(np.min(X)), float(np.max(X))
        by0, by1 = float(np.min(Y)), float(np.max(Y))
        cm = calibration_metrics if isinstance(calibration_metrics, dict) else {}
        bay_w = float(cm.get("bay_width_m") or max(bx1 - bx0, 1e-3))
        bay_l = float(cm.get("bay_length_m") or max(by1 - by0, 1e-3))
        wall_h = _parse_pos_float(cm.get("wall_height_m"))
        if volume is None:
            dx = bay_w / max(X.shape[1], 1)
            dy = bay_l / max(X.shape[0], 1)
            vol_val = float(np.sum(np.maximum(Z, 0.0)) * dx * dy)
        else:
            vol_val = float(volume)
        return _render_3d_surface_plot(
            X,
            Y,
            Z,
            vol_val,
            (0.0, bay_w, 0.0, bay_l),
            {"wall_height_m": wall_h},
        )

    raise KeyError("Provide a valid cache_key or surface_mesh to render 3D PNG.")


def process_pile_with_layers(
    top_img: np.ndarray,
    front_img: np.ndarray,
    scale_factor: float = 0.01,
    calibration: dict[str, Any] | None = None,
    geospatial: dict[str, Any] | None = None,
    vlm_config: dict[str, Any] | None = None,
    homography_corners_top: Any = None,
    wall_ref_points_front: Any = None,
    render_3d_png: bool = False,
    cv_config: dict[str, Any] | None = None,
    top_pile_polygon: Any = None,
    top_height_pins: Any = None,
    front_crest_points: Any = None,
    front_floor_points: Any = None,
) -> dict[str, Any]:
    """Run the 7-stage VLM + solar-aware CV pipeline and metric 3D surface reconstruction.

    Args:
        top_img: Top-view BGR image array of the pile/bay.
        front_img: Front-view BGR image array of the pile/bay.
        scale_factor: Fallback meters per top-view pixel (must be finite and > 0).
        calibration: Optional dict with ``mode`` (``"bay_dimensions"`` | ``"scale_factor"``),
            ``bay_width_m``, ``bay_length_m``, ``wall_height_m``, and/or ``scale_factor``.
        geospatial: Optional dict with ``latitude``, ``longitude``, ``capture_time`` /
            ``timestamp_iso``, ``bay_azimuth_deg``, or a precomputed ``solar_context`` dict.
        vlm_config: Optional dict with ``provider``, ``model``, and ``api_key``.
        homography_corners_top: Optional 4-point Top View bay quad (0..1 or px) for perspective warp.
        wall_ref_points_front: Optional 2-point Front View retaining wall reference line (0..1 or px).
        render_3d_png: If True, also render the Matplotlib 3D PNG eagerly (default False for speed).
        cv_config: Optional dict with ``otsu_bias`` (-50..+50) and ``canny_scale`` (0.3..2.5).
        top_pile_polygon: Optional >=3 Top View [x, y] polygon points (0..1 or px) tracing pile footprint.
        top_height_pins: Optional >=1 Top View height control pins {x, y, height_m} or [x, y, height_m].
        front_crest_points: Optional >=2 Front View [x, y] points tracing visible ridge peaks/valleys.
        front_floor_points: Optional >=2 Front View [x, y] points tracing bay concrete floor / toe line.

    Returns:
        Dictionary with keys: ``volume``, ``layers`` (7 WebP/JPEG stages), ``visualization_image``
        (None unless ``render_3d_png=True``), ``grid_shape``, ``surface_mesh``,
        ``calibration_metrics``, ``edge_analysis``, ``solar_context``, ``vlm_analysis``, and ``cache_key``.
    """
    sf_val = float(scale_factor)
    if not math.isfinite(sf_val) or sf_val <= 0.0:
        raise ValueError("scale_factor must be a finite number greater than 0.")

    top_bgr_orig = _ensure_bgr(top_img, "top_img")
    front_bgr_orig = _ensure_bgr(front_img, "front_img")
    cv_cfg = _parse_cv_config(cv_config)

    # Optional 4-corner Top View homography rectification
    corners_px = _parse_homography_corners(homography_corners_top, top_bgr_orig.shape[1], top_bgr_orig.shape[0])
    has_homography = corners_px is not None
    homography_mat: np.ndarray | None = None
    if corners_px is not None:
        top_proc, top_ratio, homography_mat = _warp_top_view_homography(top_bgr_orig, corners_px)
    else:
        top_proc, top_ratio = _resize_for_processing(top_bgr_orig)

    front_proc, _ = _resize_for_processing(front_bgr_orig)
    wall_ref_info = _parse_wall_ref_points(
        wall_ref_points_front,
        front_proc.shape[1],
        front_proc.shape[0],
        w_orig=front_bgr_orig.shape[1],
        h_orig=front_bgr_orig.shape[0],
    )

    top_poly_pts, user_top_poly_mask = _parse_top_pile_polygon(
        top_pile_polygon,
        top_bgr_orig.shape[:2],
        top_proc.shape[:2],
        homography_mat,
    )
    top_pins = _parse_top_height_pins(
        top_height_pins,
        top_bgr_orig.shape[:2],
        top_proc.shape[:2],
        homography_mat,
    )
    front_crest_pts = _parse_front_polyline_points(
        front_crest_points,
        front_bgr_orig.shape[:2],
        front_proc.shape[:2],
        min_pts=2,
    )
    front_floor_pts = _parse_front_polyline_points(
        front_floor_points,
        front_bgr_orig.shape[:2],
        front_proc.shape[:2],
        min_pts=2,
    )

    # 1) Geospatial Solar Ephemeris
    solar_ctx_cv, solar_context_out = _resolve_solar_context(geospatial)

    # 2) VLM / Semantic Scene Analysis (Stage 2)
    vlm_cfg = vlm_config if isinstance(vlm_config, dict) else {}
    vlm_provider = str(_get_first(vlm_cfg, "provider", "vlm_provider", "vlmProvider") or "auto")
    vlm_model_raw = _get_first(vlm_cfg, "model", "vlm_model", "vlmModel")
    vlm_model = str(vlm_model_raw).strip() if vlm_model_raw else None
    vlm_key_raw = _get_first(vlm_cfg, "api_key", "vlm_api_key", "vlmApiKey")
    vlm_api_key = str(vlm_key_raw).strip() if vlm_key_raw else None

    cache_key = _build_surface_cache_key(
        top_proc,
        front_proc,
        solar_ctx_cv,
        corners_px.round(2).tolist() if corners_px is not None else None,
        wall_ref_info,
        vlm_provider,
        vlm_model,
        bool(vlm_api_key),
        cv_cfg=cv_cfg,
        top_poly_pts=top_poly_pts.round(2).tolist() if top_poly_pts is not None else None,
        top_pins=top_pins,
        front_crest_pts=front_crest_pts.round(2).tolist() if front_crest_pts is not None else None,
        front_floor_pts=front_floor_pts.round(2).tolist() if front_floor_pts is not None else None,
    )

    with _SURFACE_CACHE_LOCK:
        cached_snap = _SURFACE_CACHE.get(cache_key)
        if cached_snap is not None:
            _SURFACE_CACHE.move_to_end(cache_key)
            cached_snap = dict(cached_snap)

    if cached_snap is not None:
        recal = recalibrate_cached_surface(cache_key, calibration=calibration, scale_factor=sf_val)
        viz_uri = render_surface_3d_png(cache_key=cache_key) if render_3d_png else None
        vlm_summary = dict(cached_snap["vlm_summary"])
        vlm_summary["cache_hit"] = True
        return {
            "volume": recal["volume"],
            "layers": cached_snap["layers"],
            "visualization_image": viz_uri,
            "grid_shape": recal["grid_shape"],
            "surface_mesh": recal["surface_mesh"],
            "calibration_metrics": recal["calibration_metrics"],
            "edge_analysis": cached_snap["edge_analysis"],
            "solar_context": cached_snap["solar_context"],
            "vlm_analysis": vlm_summary,
            "cache_key": cache_key,
            "cache_hit": True,
        }

    vlm_res = vlm_analyzer.analyze_scene_with_vlm(
        top_proc,
        front_proc,
        solar_ctx=solar_ctx_cv,
        provider=vlm_provider,
        model=vlm_model,
        api_key=vlm_api_key,
    )
    vlm_summary = dict(vlm_res.get("summary") or {})
    vlm_shed_present = bool(vlm_summary.get("shed_detected"))

    # 3) Solar-Aware Shadow & Shed Compensation (Stage 3)
    shed_top, shed_info_top = _detect_shed_and_sky_regions(
        top_proc,
        is_front=False,
        vlm_shed_mask=vlm_res.get("top_shed_mask"),
        vlm_sand_mask=vlm_res.get("top_sand_mask"),
    )
    shed_front, shed_info_front = _detect_shed_and_sky_regions(
        front_proc,
        is_front=True,
        vlm_shed_mask=vlm_res.get("front_shed_mask"),
        vlm_sand_mask=vlm_res.get("front_sand_mask"),
        vlm_wall_top_y_norm=vlm_res.get("front_wall_top_y_norm"),
        vlm_shed_present=vlm_shed_present,
    )

    top_comp, top_l, top_stage3_vis = _apply_shadow_and_shed_compensation(
        top_proc,
        shed_top,
        vlm_sand_mask=vlm_res.get("top_sand_mask"),
        vlm_shadow_mask=vlm_res.get("top_shadow_mask"),
        solar_ctx=solar_ctx_cv,
        is_front=False,
    )
    front_comp, front_l, front_stage3_vis = _apply_shadow_and_shed_compensation(
        front_proc,
        shed_front,
        vlm_sand_mask=vlm_res.get("front_sand_mask"),
        vlm_shadow_mask=vlm_res.get("front_shadow_mask"),
        solar_ctx=solar_ctx_cv,
        is_front=True,
    )

    # 4) Valid-Region Bilateral Otsu Sand Threshold & Adaptive Canny Edges (Stage 4)
    top_edge_res = _compute_sand_otsu_and_canny(
        top_proc,
        top_comp,
        shed_top,
        shadow_mask=vlm_res.get("top_shadow_mask"),
        is_front=False,
        otsu_bias=cv_cfg["otsu_bias"],
        canny_scale=cv_cfg["canny_scale"],
    )
    front_edge_res = _compute_sand_otsu_and_canny(
        front_proc,
        front_comp,
        shed_front,
        shadow_mask=vlm_res.get("front_shadow_mask"),
        is_front=True,
        otsu_bias=cv_cfg["otsu_bias"],
        canny_scale=cv_cfg["canny_scale"],
    )
    edge_analysis = {
        "otsu_bias": cv_cfg["otsu_bias"],
        "canny_scale": cv_cfg["canny_scale"],
        "top_otsu_threshold": top_edge_res["otsu_threshold"],
        "top_canny_low": top_edge_res["canny_low"],
        "top_canny_high": top_edge_res["canny_high"],
        "top_otsu_sand_pct": top_edge_res["otsu_sand_pct"],
        "top_edge_density_pct": top_edge_res["edge_density_pct"],
        "front_otsu_threshold": front_edge_res["otsu_threshold"],
        "front_canny_low": front_edge_res["canny_low"],
        "front_canny_high": front_edge_res["canny_high"],
        "front_otsu_sand_pct": front_edge_res["otsu_sand_pct"],
        "front_edge_density_pct": front_edge_res["edge_density_pct"],
    }

    # Initial gradient for top-view segmentation
    _, grad_top, _ = _compute_wave_ridge_and_gradient(top_l, shed_top)

    # Segment Top Bay & Front Wave Crest Profile (auxiliary Otsu/Canny cues + user polygon/crest/floor)
    top_mask, top_cnt, bay_rect, bay_mask, top_is_granular = _segment_top_bay_and_pile(
        top_comp,
        top_proc,
        shed_top,
        shed_info_top,
        grad_top,
        vlm_sand_mask=vlm_res.get("top_sand_mask"),
        vlm_shadow_mask=vlm_res.get("top_shadow_mask"),
        vlm_bbox=vlm_res.get("top_pile_bbox"),
        otsu_mask=top_edge_res["otsu_mask"],
        canny_edges=top_edge_res["canny_edges"],
        cv_cfg=cv_cfg,
    )
    h_tp, w_tp = top_proc.shape[:2]
    if has_homography:
        bay_rect = (0, 0, w_tp, h_tp)
        bay_mask = np.full((h_tp, w_tp), 255, dtype=np.uint8)
        if np.count_nonzero(top_mask) < 0.05 * float(h_tp * w_tp):
            top_mask = bay_mask.copy()

    if user_top_poly_mask is not None:
        if not has_homography:
            px_u, py_u, pw_u, ph_u = cv2.boundingRect(user_top_poly_mask)
            bx0, by0, bw0, bh0 = bay_rect
            ux0 = max(0, min(bx0, px_u))
            uy0 = max(0, min(by0, py_u))
            ux1 = min(w_tp, max(bx0 + bw0, px_u + pw_u))
            uy1 = min(h_tp, max(by0 + bh0, py_u + ph_u))
            bay_rect = (ux0, uy0, max(8, ux1 - ux0), max(8, uy1 - uy0))
            bay_mask = np.zeros((h_tp, w_tp), dtype=np.uint8)
            bay_mask[uy0 : uy0 + bay_rect[3], ux0 : ux0 + bay_rect[2]] = 255
        poly_clipped = cv2.bitwise_and(user_top_poly_mask, bay_mask)
        if np.count_nonzero(poly_clipped) >= 16:
            top_mask = poly_clipped
            poly_cnts, _ = cv2.findContours(top_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if poly_cnts:
                top_cnt = max(poly_cnts, key=cv2.contourArea)

    front_mask, front_h_px, y_top_curve, y_base, front_x_span, front_is_granular = _segment_front_pile_and_crest(
        front_comp,
        front_proc,
        shed_front,
        shed_info_front,
        vlm_sand_mask=vlm_res.get("front_sand_mask"),
        vlm_shadow_mask=vlm_res.get("front_shadow_mask"),
        vlm_bbox=vlm_res.get("front_pile_bbox"),
        otsu_mask=front_edge_res["otsu_mask"],
        canny_edges=front_edge_res["canny_edges"],
        cv_cfg=cv_cfg,
    )
    front_mask, front_h_px, y_top_curve, y_base_curve, y_base, front_x_span = _apply_front_annotations(
        front_mask=front_mask,
        front_h_px=front_h_px,
        y_top_curve=y_top_curve,
        y_base=y_base,
        front_x_span=front_x_span,
        front_crest_pts=front_crest_pts,
        front_floor_pts=front_floor_pts,
    )
    is_granular = bool(top_is_granular or front_is_granular)

    # 5) Directional Shape-from-Shading Wave Height Cue & Stage 5 Map
    shading_delta_top = geospatial_solar.estimate_shading_height_delta(
        top_l,
        top_mask,
        solar_ctx_cv,
    )
    top_stage5_wave_vis, grad_top, ridge_top = _compute_wave_ridge_and_gradient(
        top_l,
        shed_top,
        shading_delta=shading_delta_top,
    )
    front_stage5_wave_vis, _, _ = _compute_wave_ridge_and_gradient(front_l, shed_front)

    # 6) Normalized Surface Preparation, Pin Sampling, & Metric 3D Calibration
    norm_surface = _prepare_normalized_surface(
        top_mask=top_mask,
        bay_mask=bay_mask,
        bay_rect=bay_rect,
        top_l=top_l,
        ridge_top=ridge_top,
        shading_delta_top=shading_delta_top,
        front_h_px=front_h_px,
        front_x_span=front_x_span,
        nx=_GRID_NX,
        ny=_GRID_NY,
    )
    pin_samples = _sample_pin_z_unit(top_pins, norm_surface["z_unit"], bay_rect)

    cal_info = _resolve_metric_calibration(
        calibration=calibration,
        scale_factor=sf_val,
        bay_rect=bay_rect,
        top_ratio=top_ratio,
        front_shape_hw=front_proc.shape[:2],
        front_h_px=front_h_px,
        front_x_span=front_x_span,
        y_base=y_base,
        shed_info_front=shed_info_front,
        vlm_res=vlm_res,
        is_granular=is_granular,
        has_homography=has_homography,
        wall_ref_info=wall_ref_info,
        pin_samples=pin_samples,
    )
    X, Y, Z, volume, bay_bounds_m, pile_fill_fraction = _scale_normalized_surface(
        norm_surface,
        cal_info,
    )

    z_max_m = float(np.max(Z))
    pos_z = Z[Z > 0]
    z_mean_m = float(np.mean(pos_z)) if pos_z.size > 0 else 0.0

    # Stage 6: Calibrated Bay, Crest & User Annotations Overlay
    top_stage6_vis, front_stage6_vis = _build_overlay_views(
        top_proc=top_proc,
        front_proc=front_proc,
        top_mask=top_mask,
        top_cnt=top_cnt,
        bay_rect=bay_rect,
        ridge_top=ridge_top,
        front_mask=front_mask,
        y_top_curve=y_top_curve,
        y_base=y_base,
        shed_info_front=shed_info_front,
        cal_info=cal_info,
        z_max_m=z_max_m,
        y_base_curve=y_base_curve,
        top_poly_pts=top_poly_pts,
        top_pins=top_pins,
        front_crest_pts=front_crest_pts,
        front_floor_pts=front_floor_pts,
        wall_ref_info=wall_ref_info,
    )

    # Stage 7: 2D Wave Elevation Heatmap
    top_stage7_vis, front_stage7_vis = _build_stage6_heatmaps(
        top_proc=top_proc,
        front_proc=front_proc,
        Z=Z,
        bay_rect=bay_rect,
        y_top_curve=y_top_curve,
        y_base=y_base,
        y_base_curve=y_base_curve,
    )

    top_sem_vis = vlm_res["top_overlay"]
    front_sem_vis = vlm_res["front_overlay"]
    vlm_desc = (
        f"{vlm_summary.get('mode', 'semantic_cv').upper()} ({vlm_summary.get('provider_used', 'semantic_cv')}) "
        f"classified '{vlm_summary.get('pile_material', 'granular')}' vs cast shadows "
        f"({float(vlm_summary.get('shadow_fraction_top', 0.0))*100:.1f}% top) and shed/wall boundaries."
    )
    solar_desc = (
        f"Bilateral Retinex + CLAHE shadow compensation guided by solar context "
        f"({solar_context_out.get('lighting_condition')}, elev {solar_context_out.get('solar_elevation_deg')}°)."
        if solar_context_out.get("available")
        else "Bilateral Retinex + CLAHE shadow compensation with shed truss/sky suppression."
    )
    edge_desc = (
        f"Non-shed bilateral Otsu threshold (Top T={edge_analysis['top_otsu_threshold']}, "
        f"Front T={edge_analysis['front_otsu_threshold']}, bias={cv_cfg['otsu_bias']:+d}) and adaptive Canny edges "
        f"(Top [{edge_analysis['top_canny_low']},{edge_analysis['top_canny_high']}], scale={cv_cfg['canny_scale']:.2f})."
    )

    layers = [
        {
            "name": "Stage 1: Original" + (" (Homography Rectified)" if has_homography else ""),
            "description": "Original captured Top and Front views of the shed bay and stockpile.",
            "top_image": _encode_preview_data_uri(top_proc),
            "front_image": _encode_preview_data_uri(front_proc),
        },
        {
            "name": "Stage 2: VLM / Semantic Class Map (Sand vs Shadow vs Shed)",
            "description": vlm_desc,
            "top_image": _encode_preview_data_uri(top_sem_vis),
            "front_image": _encode_preview_data_uri(front_sem_vis),
        },
        {
            "name": "Stage 3: Solar-Aware Shadow & Shed Compensation",
            "description": solar_desc,
            "top_image": _encode_preview_data_uri(top_stage3_vis),
            "front_image": _encode_preview_data_uri(front_stage3_vis),
        },
        {
            "name": "Stage 4: Canny Edges & Otsu Sand Threshold",
            "description": edge_desc,
            "top_image": _encode_preview_data_uri(top_edge_res["edge_vis"]),
            "front_image": _encode_preview_data_uri(front_edge_res["edge_vis"]),
        },
        {
            "name": "Stage 5: Wave-Ridge & Sun-Slope Gradient",
            "description": "Multi-scale Sobel gradient, DoG wave crests, and directional solar shape-from-shading slopes.",
            "top_image": _encode_preview_data_uri(top_stage5_wave_vis),
            "front_image": _encode_preview_data_uri(front_stage5_wave_vis),
        },
        {
            "name": "Stage 6: Calibrated Bay & Crest Overlay",
            "description": (
                f"Metric bay footprint ({cal_info['bay_width_m']:.2f}m × {cal_info['bay_length_m']:.2f}m) "
                f"and calibrated front wave crest profile (Peak Z: {z_max_m:.2f}m)."
            ),
            "top_image": _encode_preview_data_uri(top_stage6_vis),
            "front_image": _encode_preview_data_uri(front_stage6_vis),
        },
        {
            "name": "Stage 7: 2D Wave Elevation Heatmap",
            "description": "Color-mapped metric wave elevation Z(X,Y) with iso-contours inside the calibrated rectangular bay.",
            "top_image": _encode_preview_data_uri(top_stage7_vis),
            "front_image": _encode_preview_data_uri(front_stage7_vis),
        },
    ]

    annotations_summary = {
        "homography_corners_count": 4 if has_homography else 0,
        "wall_ref_points_count": 2 if wall_ref_info is not None else 0,
        "top_pile_polygon_points": int(len(top_poly_pts)) if top_poly_pts is not None else 0,
        "top_height_pins_count": len(top_pins),
        "front_crest_points_count": int(len(front_crest_pts)) if front_crest_pts is not None else 0,
        "front_floor_points_count": int(len(front_floor_pts)) if front_floor_pts is not None else 0,
        "has_user_annotations": bool(
            has_homography
            or wall_ref_info is not None
            or top_poly_pts is not None
            or len(top_pins) > 0
            or front_crest_pts is not None
            or front_floor_pts is not None
        ),
    }

    viz_uri = _render_3d_surface_plot(X, Y, Z, volume, bay_bounds_m, cal_info) if render_3d_png else None
    surface_mesh = _export_surface_mesh(X, Y, Z, nx_mesh=_MESH_NX, ny_mesh=_MESH_NY)
    calibration_metrics = _build_calibration_metrics(
        cal_info=cal_info,
        z_max_m=z_max_m,
        z_mean_m=z_mean_m,
        pile_fill_fraction=pile_fill_fraction,
        is_granular=is_granular,
        annotations_summary=annotations_summary,
    )

    cal_sig = _calibration_signature(calibration, sf_val)
    with _SURFACE_CACHE_LOCK:
        _SURFACE_CACHE[cache_key] = {
            "bay_rect": bay_rect,
            "top_ratio": top_ratio,
            "front_shape_hw": front_proc.shape[:2],
            "front_h_px": front_h_px,
            "front_x_span": front_x_span,
            "y_base": y_base,
            "shed_info_front": shed_info_front,
            "vlm_res": vlm_res,
            "is_granular": is_granular,
            "has_homography": has_homography,
            "wall_ref_info": wall_ref_info,
            "pin_samples": pin_samples,
            "annotations_summary": dict(annotations_summary),
            "edge_analysis": dict(edge_analysis),
            "norm_surface": norm_surface,
            "layers": layers,
            "solar_context": solar_context_out,
            "vlm_summary": vlm_summary,
            "latest_render_state": {
                "X": X,
                "Y": Y,
                "Z": Z,
                "volume": float(volume),
                "bay_bounds_m": bay_bounds_m,
                "cal_info": cal_info,
                "cal_sig": cal_sig,
                "render_png": viz_uri,
            },
        }
        _SURFACE_CACHE.move_to_end(cache_key)
        while len(_SURFACE_CACHE) > _SURFACE_CACHE_MAX:
            _SURFACE_CACHE.popitem(last=False)

    return {
        "volume": float(volume),
        "layers": layers,
        "visualization_image": viz_uri,
        "grid_shape": [_GRID_NY, _GRID_NX],
        "surface_mesh": surface_mesh,
        "calibration_metrics": calibration_metrics,
        "edge_analysis": edge_analysis,
        "solar_context": solar_context_out,
        "vlm_analysis": vlm_summary,
        "cache_key": cache_key,
        "cache_hit": False,
    }
