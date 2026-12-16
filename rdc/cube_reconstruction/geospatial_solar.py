"""Geospatial EXIF extraction, astronomical solar context, and directional shape-from-shading cues.

Provides three cohesive capabilities for aggregate/sand pile 3D reconstruction:
1. ``extract_image_metadata``: Extract EXIF GPS coordinates (decimal degrees),
   capture timestamp, camera focal length (mm and 35mm equivalent), oriented
   dimensions, and camera make/model from raw image bytes using ``PIL.ExifTags``.
2. ``compute_solar_context``: Compute NOAA solar declination, equation of time,
   hour angle, solar elevation & compass azimuth, relative sun-to-bay angle,
   unit 2D sun and shadow-cast vectors in top-view image coordinates, and
   lighting condition classification.
3. ``estimate_shading_height_delta``: Compute a zero-mean normalized directional
   wave-undulation height cue in ``[-1.0, 1.0]`` along the sun-to-shadow vector
   via edge-aware shadow-step suppression and padded 2D Fourier shape-from-shading
   integration so sunlit vs. shadowed slopes map to wave ridges rather than holes.
"""

from __future__ import annotations

import calendar
import io
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import cv2
import numpy as np
from PIL import ExifTags, Image, UnidentifiedImageError


_LIGHTING_HARSH = "harsh_direct_sun"
_LIGHTING_MODERATE = "moderate_angled_sun"
_LIGHTING_LOW = "low_angle_long_shadows"
_LIGHTING_DIFFUSE = "diffuse_or_night"

_ORIENTATION_SWAP_WH = {5, 6, 7, 8}
_EXIF_DATETIME_RE = re.compile(
    r"^(\d{4})[:\-](\d{2})[:\-](\d{2})[T\s](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?(.*)$"
)


def _to_clean_str(val: Any) -> str | None:
    """Decode bytes/scalar EXIF values into a stripped non-empty string, or None."""
    if val is None:
        return None
    if isinstance(val, bytes):
        text = val.decode("utf-8", errors="ignore")
    else:
        text = str(val)
    text = text.replace("\x00", "").strip()
    return text if text else None


def _rational_to_float(val: Any) -> float | None:
    """Safely convert EXIF rational/numeric representations to finite float."""
    if val is None:
        return None
    try:
        if isinstance(val, (tuple, list)):
            if len(val) != 2:
                return None
            num = float(val[0])
            den = float(val[1])
            if den == 0.0:
                return None
            out = num / den
        else:
            out = float(val)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _dms_to_decimal(dms: Any, ref: str | None) -> float | None:
    """Convert EXIF (degrees, minutes, seconds) sequence and N/S/E/W ref to decimal degrees."""
    if not isinstance(dms, (tuple, list)) or len(dms) != 3:
        return None
    deg = _rational_to_float(dms[0])
    minutes = _rational_to_float(dms[1])
    seconds = _rational_to_float(dms[2])
    if deg is None or minutes is None or seconds is None:
        return None
    if deg < 0 or minutes < 0 or seconds < 0:
        return None
    decimal = deg + minutes / 60.0 + seconds / 3600.0
    if not math.isfinite(decimal):
        return None
    ref_clean = (ref or "").strip().upper()
    if ref_clean in {"S", "W"}:
        decimal = -decimal
    return decimal


def _normalize_offset_str(offset_str: str | None) -> str | None:
    """Normalize an EXIF timezone offset such as '+05:30' or '+0530' or 'Z'."""
    if not offset_str:
        return None
    s = offset_str.strip().upper()
    if not s:
        return None
    if s in {"Z", "UTC", "GMT"}:
        return "Z"
    m = re.match(r"^([+-])(\d{2}):?(\d{2})$", s)
    if not m:
        return None
    sign, hh, mm = m.groups()
    if int(hh) > 23 or int(mm) > 59:
        return None
    return f"{sign}{hh}:{mm}"


def _parse_exif_timestamp(
    raw_ts: str | None,
    offset_str: str | None = None,
) -> tuple[str | None, str | None]:
    """Convert EXIF DateTime string into (iso_with_optional_offset, local_iso_no_offset)."""
    if not raw_ts:
        return None, None
    cleaned = raw_ts.strip()
    m = _EXIF_DATETIME_RE.match(cleaned)
    if not m:
        return None, None
    year_s, mon_s, day_s, hour_s, min_s, sec_s, _frac, tail = m.groups()
    sec_val = sec_s or "00"
    try:
        dt = datetime(
            int(year_s),
            int(mon_s),
            int(day_s),
            int(hour_s),
            int(min_s),
            int(sec_val),
        )
    except ValueError:
        return None, None

    local_iso = dt.strftime("%Y-%m-%dT%H:%M:%S")
    norm_off = _normalize_offset_str(tail) or _normalize_offset_str(offset_str)
    full_iso = f"{local_iso}{norm_off}" if norm_off else local_iso
    return full_iso, local_iso


def extract_image_metadata(image_bytes: bytes) -> dict[str, Any]:
    """Extract EXIF GPS, capture timestamp, focal length, dimensions, and camera model.

    Gracefully handles images without EXIF metadata (e.g. PNG or stripped JPEG)
    and invalid/empty byte buffers without raising exceptions.

    Args:
        image_bytes: Raw encoded image bytes (JPEG, PNG, TIFF, etc.).

    Returns:
        JSON-serializable dictionary with keys including ``has_exif``, ``has_gps``,
        ``latitude``, ``longitude``, ``altitude_m``, ``gps_direction_deg``,
        ``timestamp``, ``timestamp_local``, ``timestamp_raw``,
        ``focal_length_mm``, ``focal_length_35mm``, ``width``, ``height``,
        ``dimensions``, ``raw_dimensions``, ``orientation``, ``camera_make``,
        ``camera_model``, ``format``, and ``error``.
    """
    base_result: dict[str, Any] = {
        "has_exif": False,
        "has_gps": False,
        "latitude": None,
        "longitude": None,
        "altitude_m": None,
        "gps_direction_deg": None,
        "timestamp": None,
        "timestamp_local": None,
        "timestamp_raw": None,
        "focal_length_mm": None,
        "focal_length_35mm": None,
        "width": None,
        "height": None,
        "dimensions": None,
        "raw_dimensions": None,
        "orientation": None,
        "camera_make": None,
        "camera_model": None,
        "format": None,
        "error": None,
    }

    if not image_bytes or not isinstance(image_bytes, (bytes, bytearray, memoryview)):
        base_result["error"] = "Empty or invalid image_bytes."
        return base_result

    raw_bytes = bytes(image_bytes)
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            raw_w, raw_h = img.size
            img_format = img.format
            base_result["format"] = img_format
            base_result["raw_dimensions"] = {"width": int(raw_w), "height": int(raw_h)}

            exif = img.getexif()
            if not exif or len(exif) == 0:
                base_result["width"] = int(raw_w)
                base_result["height"] = int(raw_h)
                base_result["dimensions"] = {"width": int(raw_w), "height": int(raw_h)}
                return base_result

            base_result["has_exif"] = True

            ifd0: dict[str, Any] = {}
            for tag_id, val in exif.items():
                tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                ifd0[tag_name] = val

            exif_sub: dict[str, Any] = {}
            try:
                exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
                if exif_ifd:
                    for tag_id, val in exif_ifd.items():
                        tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                        exif_sub[tag_name] = val
            except Exception:
                pass

            gps_sub: dict[str, Any] = {}
            try:
                gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
                if gps_ifd:
                    for tag_id, val in gps_ifd.items():
                        tag_name = ExifTags.GPSTAGS.get(tag_id, str(tag_id))
                        gps_sub[tag_name] = val
            except Exception:
                pass

            if not gps_sub and isinstance(ifd0.get("GPSInfo"), dict):
                for tag_id, val in ifd0["GPSInfo"].items():
                    tag_name = ExifTags.GPSTAGS.get(tag_id, str(tag_id))
                    gps_sub[tag_name] = val

            orientation_raw = ifd0.get("Orientation")
            orientation: int | None = None
            if orientation_raw is not None:
                try:
                    orientation = int(orientation_raw)
                except (TypeError, ValueError):
                    orientation = None
            base_result["orientation"] = orientation

            if orientation in _ORIENTATION_SWAP_WH:
                eff_w, eff_h = int(raw_h), int(raw_w)
            else:
                eff_w, eff_h = int(raw_w), int(raw_h)
            base_result["width"] = eff_w
            base_result["height"] = eff_h
            base_result["dimensions"] = {"width": eff_w, "height": eff_h}

            # Camera make & model
            base_result["camera_make"] = _to_clean_str(ifd0.get("Make"))
            base_result["camera_model"] = _to_clean_str(ifd0.get("Model"))

            # Timestamp priority: DateTimeOriginal > DateTimeDigitized > DateTime
            ts_raw = (
                _to_clean_str(exif_sub.get("DateTimeOriginal"))
                or _to_clean_str(exif_sub.get("DateTimeDigitized"))
                or _to_clean_str(ifd0.get("DateTimeOriginal"))
                or _to_clean_str(ifd0.get("DateTime"))
            )
            offset_raw = (
                _to_clean_str(exif_sub.get("OffsetTimeOriginal"))
                or _to_clean_str(exif_sub.get("OffsetTimeDigitized"))
                or _to_clean_str(exif_sub.get("OffsetTime"))
            )
            ts_iso, ts_local = _parse_exif_timestamp(ts_raw, offset_raw)
            base_result["timestamp_raw"] = ts_raw
            base_result["timestamp"] = ts_iso
            base_result["timestamp_local"] = ts_local

            # Focal length (actual mm and 35mm equivalent)
            fl_mm = _rational_to_float(exif_sub.get("FocalLength") or ifd0.get("FocalLength"))
            if fl_mm is not None and fl_mm > 0.0:
                base_result["focal_length_mm"] = round(fl_mm, 3)

            fl_35 = _rational_to_float(
                exif_sub.get("FocalLengthIn35mmFilm") or ifd0.get("FocalLengthIn35mmFilm")
            )
            if fl_35 is not None and fl_35 > 0.0:
                base_result["focal_length_35mm"] = int(round(fl_35)) if abs(fl_35 - round(fl_35)) < 1e-4 else round(fl_35, 2)

            # GPS latitude, longitude, altitude, direction
            lat_ref = _to_clean_str(gps_sub.get("GPSLatitudeRef"))
            lon_ref = _to_clean_str(gps_sub.get("GPSLongitudeRef"))
            lat_val = _dms_to_decimal(gps_sub.get("GPSLatitude"), lat_ref)
            lon_val = _dms_to_decimal(gps_sub.get("GPSLongitude"), lon_ref)

            if (
                lat_val is not None
                and lon_val is not None
                and abs(lat_val) <= 90.0
                and abs(lon_val) <= 180.0
                and not (lat_val == 0.0 and lon_val == 0.0 and not lat_ref and not lon_ref)
            ):
                base_result["latitude"] = round(lat_val, 7)
                base_result["longitude"] = round(lon_val, 7)
                base_result["has_gps"] = True

            alt_val = _rational_to_float(gps_sub.get("GPSAltitude"))
            if alt_val is not None:
                alt_ref = gps_sub.get("GPSAltitudeRef")
                if alt_ref in (1, b"\x01"):
                    alt_val = -alt_val
                base_result["altitude_m"] = round(alt_val, 2)

            img_dir = _rational_to_float(gps_sub.get("GPSImgDirection"))
            if img_dir is not None and 0.0 <= img_dir <= 360.0:
                base_result["gps_direction_deg"] = round(img_dir % 360.0, 2)

            return base_result
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        base_result["error"] = f"Failed to decode image metadata: {exc}"
        return base_result


def _infer_local_utc_offset_hours(latitude: float, longitude: float) -> float:
    """Estimate local standard UTC offset (hours) for naive local timestamps."""
    # Coarse polygons for major non-integer-hour / wide national time zones
    if 26.3 <= latitude <= 30.5 and 80.0 <= longitude <= 88.2:
        return 5.75  # Nepal
    if 5.5 <= latitude <= 37.5 and 68.0 <= longitude <= 97.5:
        return 5.5  # India & Sri Lanka
    if 25.0 <= latitude <= 40.0 and 44.0 <= longitude <= 63.5:
        return 3.5  # Iran
    if 29.0 <= latitude <= 38.5 and 60.5 <= longitude <= 75.0 and longitude < 68.0:
        return 4.5  # Afghanistan
    if 9.5 <= latitude <= 28.5 and 92.2 <= longitude <= 101.2:
        return 6.5  # Myanmar
    if -38.5 <= latitude <= -11.0 and 129.0 <= longitude <= 141.0:
        return 9.5  # Central Australia
    if 18.0 <= latitude <= 54.0 and 97.5 < longitude <= 135.0:
        return 8.0  # China
    return float(round(longitude / 15.0))


def _parse_timestamp_to_utc(
    timestamp_iso: str,
    latitude: float,
    longitude: float,
) -> tuple[datetime, float]:
    """Parse an ISO/EXIF timestamp string into (dt_utc, offset_hours_used)."""
    if not isinstance(timestamp_iso, str) or not timestamp_iso.strip():
        raise ValueError("timestamp_iso must be a non-empty ISO 8601 string.")

    text = timestamp_iso.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"

    # Normalize EXIF date separators 'YYYY:MM:DD HH:MM:SS' -> 'YYYY-MM-DD HH:MM:SS'
    exif_date_match = re.match(r"^(\d{4}):(\d{2}):(\d{2})(.*)$", text)
    if exif_date_match:
        text = f"{exif_date_match.group(1)}-{exif_date_match.group(2)}-{exif_date_match.group(3)}{exif_date_match.group(4)}"

    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Unrecognized timestamp_iso format: {timestamp_iso!r}") from exc

    if dt.tzinfo is not None:
        offset = dt.utcoffset()
        offset_hours = (offset.total_seconds() / 3600.0) if offset is not None else 0.0
        return dt.astimezone(timezone.utc), offset_hours

    inferred_hours = _infer_local_utc_offset_hours(latitude, longitude)
    dt_local = dt.replace(tzinfo=timezone(timedelta(hours=inferred_hours)))
    return dt_local.astimezone(timezone.utc), inferred_hours


def _classify_lighting(solar_elevation_deg: float) -> str:
    """Classify sunlight regime based on solar elevation above the horizon."""
    if solar_elevation_deg <= 2.0:
        return _LIGHTING_DIFFUSE
    if solar_elevation_deg < 20.0:
        return _LIGHTING_LOW
    if solar_elevation_deg < 50.0:
        return _LIGHTING_MODERATE
    return _LIGHTING_HARSH


def compute_solar_context(
    latitude: float,
    longitude: float,
    timestamp_iso: str,
    bay_azimuth_deg: float = 0.0,
) -> dict[str, Any]:
    """Compute solar geometry, image-plane sun/shadow vectors, and lighting regime.

    Args:
        latitude: Geographic latitude in decimal degrees ``[-90, 90]``.
        longitude: Geographic longitude in decimal degrees ``[-180, 180]``.
        timestamp_iso: Capture timestamp in ISO 8601 (or EXIF ``YYYY:MM:DD HH:MM:SS``).
            Timezone-aware strings use their explicit offset; naive timestamps are
            interpreted as local wall-clock time at ``(latitude, longitude)``.
        bay_azimuth_deg: Compass bearing (degrees clockwise from True North,
            ``0=N, 90=E, 180=S, 270=W``) of the Top-View image's upward (``-y``) axis.

    Returns:
        JSON-serializable dictionary containing ``solar_declination_deg``,
        ``equation_of_time_min``, ``hour_angle_deg``, ``solar_elevation_deg``,
        ``solar_zenith_deg``, ``solar_azimuth_deg``, ``relative_sun_angle_deg``,
        ``relative_sun_angle_signed_deg``, ``sun_dx``, ``sun_dy``,
        ``sun_direction_2d``, ``shadow_dx``, ``shadow_dy``,
        ``shadow_direction_2d``, ``lighting_condition``, ``is_daylight``,
        ``shadow_stretch_ratio``, and normalized metadata fields.
    """
    lat = float(latitude)
    lon = float(longitude)
    bay_az = float(bay_azimuth_deg)

    if not math.isfinite(lat) or lat < -90.0 or lat > 90.0:
        raise ValueError(f"latitude must be finite and within [-90, 90], got {latitude!r}.")
    if not math.isfinite(lon) or lon < -180.0 or lon > 180.0:
        raise ValueError(f"longitude must be finite and within [-180, 180], got {longitude!r}.")
    if not math.isfinite(bay_az):
        raise ValueError(f"bay_azimuth_deg must be finite, got {bay_azimuth_deg!r}.")

    dt_utc, offset_hours = _parse_timestamp_to_utc(timestamp_iso, lat, lon)

    # NOAA Solar Calculator ephemeris (accurate to ~0.01 deg using Julian Century from J2000.0)
    j2000 = datetime(2000, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    days_since_j2000 = (dt_utc - j2000).total_seconds() / 86400.0
    jc = days_since_j2000 / 36525.0

    geom_mean_long = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360.0
    geom_mean_anom = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    eccentricity = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)

    anom_rad = math.radians(geom_mean_anom)
    long_rad = math.radians(geom_mean_long)

    sun_eq_center = (
        math.sin(anom_rad) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
        + math.sin(2.0 * anom_rad) * (0.019993 - 0.000101 * jc)
        + math.sin(3.0 * anom_rad) * 0.000289
    )
    sun_true_long = geom_mean_long + sun_eq_center
    omega_rad = math.radians(125.04 - 1934.136 * jc)
    sun_app_long_rad = math.radians(sun_true_long - 0.00569 - 0.00478 * math.sin(omega_rad))

    mean_obliq_deg = (
        23.0 + (26.0 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60.0) / 60.0
    )
    obliq_corr_rad = math.radians(mean_obliq_deg + 0.00256 * math.cos(omega_rad))

    decl_rad = math.asin(max(-1.0, min(1.0, math.sin(obliq_corr_rad) * math.sin(sun_app_long_rad))))
    decl_deg = math.degrees(decl_rad)

    var_y = math.tan(obliq_corr_rad / 2.0) ** 2
    eot_min = 4.0 * math.degrees(
        var_y * math.sin(2.0 * long_rad)
        - 2.0 * eccentricity * math.sin(anom_rad)
        + 4.0 * eccentricity * var_y * math.sin(anom_rad) * math.cos(2.0 * long_rad)
        - 0.5 * (var_y ** 2) * math.sin(4.0 * long_rad)
        - 1.25 * (eccentricity ** 2) * math.sin(2.0 * anom_rad)
    )

    utc_minutes = (
        dt_utc.hour * 60.0
        + dt_utc.minute
        + dt_utc.second / 60.0
        + dt_utc.microsecond / 60_000_000.0
    )
    true_solar_time_min = (utc_minutes + eot_min + 4.0 * lon) % 1440.0
    hour_angle_deg = true_solar_time_min / 4.0 - 180.0
    hour_angle_rad = math.radians(hour_angle_deg)

    lat_rad = math.radians(lat)
    sin_elev = (
        math.sin(lat_rad) * math.sin(decl_rad)
        + math.cos(lat_rad) * math.cos(decl_rad) * math.cos(hour_angle_rad)
    )
    sin_elev = max(-1.0, min(1.0, sin_elev))
    zenith_deg = math.degrees(math.acos(sin_elev))
    elev_deg = 90.0 - zenith_deg

    # North-East horizontal sun components (completely robust at zenith/poles)
    sun_north = (
        math.cos(lat_rad) * math.sin(decl_rad)
        - math.sin(lat_rad) * math.cos(decl_rad) * math.cos(hour_angle_rad)
    )
    sun_east = -math.cos(decl_rad) * math.sin(hour_angle_rad)
    if abs(sun_north) < 1e-12 and abs(sun_east) < 1e-12:
        azimuth_deg = 180.0 if lat >= decl_deg else 0.0
    else:
        azimuth_deg = math.degrees(math.atan2(sun_east, sun_north)) % 360.0

    bay_az_norm = bay_az % 360.0
    rel_angle_deg = (azimuth_deg - bay_az_norm) % 360.0
    rel_angle_signed_deg = ((rel_angle_deg + 180.0) % 360.0) - 180.0
    rel_rad = math.radians(rel_angle_deg)

    # Top-View image coordinates: +x right, +y down (0 deg = top/-y, 90 deg = right/+x)
    sun_dx = math.sin(rel_rad)
    sun_dy = -math.cos(rel_rad)
    norm_2d = math.hypot(sun_dx, sun_dy)
    if norm_2d > 0.0:
        sun_dx /= norm_2d
        sun_dy /= norm_2d
    shadow_dx = -sun_dx
    shadow_dy = -sun_dy

    lighting = _classify_lighting(elev_deg)
    is_daylight = elev_deg > 0.0
    shadow_stretch = (1.0 / math.tan(math.radians(max(elev_deg, 5.0)))) if is_daylight else 0.0

    # Extra clean rounding without breaking unit norm
    sun_dx_r = round(sun_dx, 6)
    sun_dy_r = round(sun_dy, 6)
    shadow_dx_r = round(shadow_dx, 6)
    shadow_dy_r = round(shadow_dy, 6)

    return {
        "latitude": round(lat, 7),
        "longitude": round(lon, 7),
        "timestamp_iso": timestamp_iso.strip(),
        "timestamp_utc": dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inferred_timezone_offset_hours": round(offset_hours, 2),
        "bay_azimuth_deg": round(bay_az_norm, 2),
        "solar_declination_deg": round(decl_deg, 4),
        "equation_of_time_min": round(eot_min, 3),
        "hour_angle_deg": round(hour_angle_deg, 4),
        "solar_elevation_deg": round(elev_deg, 4),
        "solar_zenith_deg": round(zenith_deg, 4),
        "solar_azimuth_deg": round(azimuth_deg, 4),
        "relative_sun_angle_deg": round(rel_angle_deg, 4),
        "relative_sun_angle_signed_deg": round(rel_angle_signed_deg, 4),
        "sun_dx": sun_dx_r,
        "sun_dy": sun_dy_r,
        "sun_direction_2d": [sun_dx_r, sun_dy_r],
        "shadow_dx": shadow_dx_r,
        "shadow_dy": shadow_dy_r,
        "shadow_direction_2d": [shadow_dx_r, shadow_dy_r],
        "lighting_condition": lighting,
        "is_daylight": is_daylight,
        "shadow_stretch_ratio": round(shadow_stretch, 4),
    }


def _extract_sun_vector(solar_ctx: dict[str, Any] | None) -> tuple[float, float, bool]:
    """Extract unit 2D sun-direction vector and whether directional sunlight applies."""
    if not solar_ctx or not isinstance(solar_ctx, dict):
        return 0.0, 0.0, False

    lighting = solar_ctx.get("lighting_condition")
    if lighting == _LIGHTING_DIFFUSE or solar_ctx.get("is_daylight") is False:
        return 0.0, 0.0, False

    elev = solar_ctx.get("solar_elevation_deg")
    if elev is not None:
        try:
            if not math.isfinite(float(elev)) or float(elev) <= 1.5:
                return 0.0, 0.0, False
        except (TypeError, ValueError):
            return 0.0, 0.0, False

    sx = solar_ctx.get("sun_dx")
    sy = solar_ctx.get("sun_dy")
    if sx is None or sy is None:
        vec = solar_ctx.get("sun_direction_2d")
        if isinstance(vec, (tuple, list)) and len(vec) >= 2:
            sx, sy = vec[0], vec[1]

    if sx is None or sy is None:
        return 0.0, 0.0, False

    try:
        sx_f = float(sx)
        sy_f = float(sy)
    except (TypeError, ValueError):
        return 0.0, 0.0, False

    if not (math.isfinite(sx_f) and math.isfinite(sy_f)):
        return 0.0, 0.0, False

    norm = math.hypot(sx_f, sy_f)
    if norm < 1e-8:
        return 0.0, 0.0, False
    return sx_f / norm, sy_f / norm, True


def estimate_shading_height_delta(
    l_chan: np.ndarray,
    pile_mask: np.ndarray,
    solar_ctx: dict[str, Any] | None,
) -> np.ndarray:
    """Estimate a zero-mean normalized directional wave-height cue via shape-from-shading.

    Uses edge-aware bilateral macro illumination decomposition (to prevent hard cast
    shadows from dominating) followed by padded 2D Fourier directional integration along
    the sun-to-shadow vector ``(-sun_dx, -sun_dy)``. Sun-facing slopes (positive shading
    residual) rise toward ridge crests while shaded back-slopes (negative residual)
    descend symmetrically, so ridges map to peaks rather than treating shadows as pits.

    Args:
        l_chan: 2D luminance/L-channel image (uint8 or float). If a 3-channel image is
            supplied, its LAB L-channel is extracted automatically.
        pile_mask: Binary/boolean mask of the active pile or bay footprint.
        solar_ctx: Solar context dict returned by ``compute_solar_context`` (must contain
            ``sun_dx``/``sun_dy`` or ``sun_direction_2d``).

    Returns:
        ``np.ndarray`` of shape ``(H, W)`` and dtype ``np.float32`` with values strictly
        in ``[-1.0, 1.0]`` inside ``pile_mask``, exact zero mean over ``pile_mask``, and
        ``0.0`` outside ``pile_mask``.
    """
    if l_chan is None or not isinstance(l_chan, np.ndarray) or l_chan.size == 0:
        raise ValueError("l_chan must be a non-empty numpy array.")
    if pile_mask is None or not isinstance(pile_mask, np.ndarray) or pile_mask.size == 0:
        raise ValueError("pile_mask must be a non-empty numpy array.")

    if l_chan.ndim == 3:
        if l_chan.shape[2] >= 3:
            bgr_u8 = np.clip(l_chan[:, :, :3], 0, 255).astype(np.uint8)
            l_2d = cv2.cvtColor(bgr_u8, cv2.COLOR_BGR2LAB)[:, :, 0].astype(np.float32)
        else:
            l_2d = l_chan[:, :, 0].astype(np.float32)
    elif l_chan.ndim == 2:
        l_2d = l_chan.astype(np.float32)
    else:
        raise ValueError(f"Unsupported l_chan dimensions: {l_chan.shape}")

    h, w = l_2d.shape
    l_2d = np.nan_to_num(l_2d, nan=0.0, posinf=0.0, neginf=0.0)

    mask_arr = pile_mask[:, :, 0] if pile_mask.ndim == 3 else pile_mask
    if mask_arr.shape[:2] != (h, w):
        mask_resized = cv2.resize(
            (mask_arr > 0).astype(np.uint8),
            (w, h),
            interpolation=cv2.INTER_NEAREST,
        )
        mask = mask_resized > 0
    else:
        mask = mask_arr > 0

    if not np.any(mask):
        return np.zeros((h, w), dtype=np.float32)

    sun_dx, sun_dy, has_sun = _extract_sun_vector(solar_ctx)
    if not has_sun:
        return np.zeros((h, w), dtype=np.float32)

    l_in = l_2d[mask]
    if l_in.size < 9 or float(np.std(l_in)) < 1e-5:
        return np.zeros((h, w), dtype=np.float32)

    # Cap working grid at 512 px for O(1) ~30-100ms runtime on 4K mobile photos
    max_work = 512
    scale_ds = min(1.0, max_work / float(max(h, w)))
    wh = max(16, int(round(h * scale_ds)))
    ww = max(16, int(round(w * scale_ds)))
    if scale_ds < 1.0:
        l_w = cv2.resize(l_2d, (ww, wh), interpolation=cv2.INTER_AREA)
        m_w = cv2.resize(mask.astype(np.float32), (ww, wh), interpolation=cv2.INTER_AREA) > 0.35
    else:
        l_w = l_2d.copy()
        m_w = mask

    if not np.any(m_w):
        return np.zeros((h, w), dtype=np.float32)

    mf = m_w.astype(np.float32)
    min_dim = min(wh, ww)

    # Fine normalized convolution removes single-grain speckle without border bleeding
    sigma_fine = max(1.0, 0.005 * min_dim)
    w_fine = np.maximum(cv2.GaussianBlur(mf, (0, 0), sigma_fine), 1e-4)
    l_fine = cv2.GaussianBlur(l_w * mf, (0, 0), sigma_fine) / w_fine

    l_w_in = l_fine[m_w]
    med_in = float(np.median(l_w_in))
    l_ext = np.where(m_w, l_fine, med_in).astype(np.float32)

    val_range = max(float(np.percentile(l_w_in, 98) - np.percentile(l_w_in, 2)), 1e-4)

    # Edge-aware bilateral illumination estimation keeps hard cast shadows out of wave slopes
    bilat_scale = min(0.5, 128.0 / float(max(wh, ww)))
    ds_w = max(12, int(round(ww * bilat_scale)))
    ds_h = max(12, int(round(wh * bilat_scale)))
    l_ds = cv2.resize(l_ext, (ds_w, ds_h), interpolation=cv2.INTER_AREA)
    sigma_c = max(0.32 * val_range, 1e-3)
    sigma_s = max(3.0, 0.07 * min(ds_h, ds_w))
    il_ds = cv2.bilateralFilter(l_ds, d=-1, sigmaColor=sigma_c, sigmaSpace=sigma_s)
    l_macro = cv2.resize(il_ds, (ww, wh), interpolation=cv2.INTER_LINEAR)

    # Multiplicative shading contrast when positive luminance; additive fallback otherwise
    if float(np.min(l_w_in)) >= 0.0 and med_in > 0.1 * val_range:
        denom_l = np.maximum(l_macro, max(0.25 * med_in, 1e-4))
        residual = ((l_fine - l_macro) / denom_l) * mf
    else:
        residual = ((l_fine - l_macro) / val_range) * mf

    r_in = residual[m_w]
    if r_in.size == 0 or float(np.std(r_in)) < 1e-6:
        return np.zeros((h, w), dtype=np.float32)

    residual[m_w] -= float(np.mean(r_in))
    r_med = float(np.median(residual[m_w]))
    mad = 1.4826 * float(np.median(np.abs(residual[m_w] - r_med)))
    if mad > 1e-5:
        clip_r = 3.0 * mad
        residual = clip_r * np.tanh(residual / clip_r)
        residual[~m_w] = 0.0

    # Directional SfS integration along sun-to-shadow vector u = (-sun_dx, -sun_dy)
    ux, uy = -sun_dx, -sun_dy
    pad = max(16, min_dim // 8)
    hp, wp = wh + 2 * pad, ww + 2 * pad
    r_pad = np.pad(residual, pad, mode="constant", constant_values=0.0)

    ky = 2.0 * np.pi * np.fft.fftfreq(hp)[:, None]
    kx = 2.0 * np.pi * np.fft.rfftfreq(wp)[None, :]
    ku = kx * ux + ky * uy
    kp = -kx * uy + ky * ux
    k_hp = 2.0 * np.pi / max(12.0, 0.35 * min_dim)

    denom = (ku ** 2) + 0.12 * (kp ** 2) + (k_hp ** 2)
    h_hat = (-1j * ku / denom) * np.fft.rfft2(r_pad)
    h_rec = np.fft.irfft2(h_hat, s=(hp, wp))[pad : pad + wh, pad : pad + ww].astype(np.float32)

    if scale_ds < 1.0:
        h_rec = cv2.resize(h_rec, (w, h), interpolation=cv2.INTER_CUBIC)

    h_rec[~mask] = 0.0
    h_in = h_rec[mask]
    if h_in.size == 0 or float(np.std(h_in)) < 1e-7:
        return np.zeros((h, w), dtype=np.float32)

    h_rec[mask] -= float(np.mean(h_in))
    norm_scale = max(float(np.percentile(np.abs(h_rec[mask]), 98)), 1e-6)
    out = np.clip(h_rec / norm_scale, -1.0, 1.0).astype(np.float32)
    out[mask] -= float(np.mean(out[mask]))
    max_abs = float(np.max(np.abs(out[mask])))
    if max_abs > 1.0:
        out[mask] /= max_abs
    out[~mask] = 0.0
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)
