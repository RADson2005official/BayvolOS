"""Persistence helpers for Bay Presets and Measurement History.

Supports two storage backends transparently via the same public API:
- Amazon DynamoDB single-table storage when ``APP_DYNAMODB_TABLE`` is set.
- Local SQLite (``db.sqlite3``) when ``APP_DYNAMODB_TABLE`` is unset, keeping
  any pre-existing tables intact.
"""

from __future__ import annotations

from contextlib import contextmanager
import csv
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid


_DYNAMO_LOCK = threading.Lock()
_DYNAMO_TABLE_CACHE: dict[tuple[int, str, str | None], Any] = {}


def get_dynamodb_table_name() -> str | None:
    """Return configured DynamoDB table name from APP_DYNAMODB_TABLE, or None."""
    raw = os.environ.get("APP_DYNAMODB_TABLE", "")
    name = raw.strip()
    return name if name else None


def get_storage_backend() -> str:
    """Return active storage backend identifier ('dynamodb' or 'sqlite')."""
    return "dynamodb" if get_dynamodb_table_name() else "sqlite"


def reset_dynamo_cache() -> None:
    """Clear cached DynamoDB Table instances (useful in tests)."""
    with _DYNAMO_LOCK:
        _DYNAMO_TABLE_CACHE.clear()


def _get_dynamo_table() -> Any:
    """Return a cached thread-safe boto3 DynamoDB Table resource."""
    table_name = get_dynamodb_table_name()
    if not table_name:
        raise RuntimeError("APP_DYNAMODB_TABLE is not configured.")

    import boto3

    region = (
        os.environ.get("AWS_REGION")
        or os.environ.get("AWS_DEFAULT_REGION")
        or None
    )
    cache_key = (id(boto3.resource), table_name, region)
    with _DYNAMO_LOCK:
        table = _DYNAMO_TABLE_CACHE.get(cache_key)
        if table is None:
            kwargs: dict[str, Any] = {}
            if region:
                kwargs["region_name"] = region
            resource = boto3.resource("dynamodb", **kwargs)
            table = resource.Table(table_name)
            _DYNAMO_TABLE_CACHE[cache_key] = table
        return table


def _to_dynamo_value(value: Any) -> Any:
    """Recursively convert Python values (especially floats) to DynamoDB-safe types."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return Decimal(str(value)) if math.isfinite(value) else None
    if isinstance(value, (list, tuple)):
        return [_to_dynamo_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _to_dynamo_value(v) for k, v in value.items()}
    return str(value)


def _from_dynamo_value(value: Any) -> Any:
    """Recursively convert DynamoDB Decimal values into standard JSON-safe Python numbers."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, list):
        return [_from_dynamo_value(item) for item in value]
    if isinstance(value, dict):
        return {k: _from_dynamo_value(v) for k, v in value.items()}
    return value


def _opt_float(value: Any) -> float | None:
    """Convert non-None numeric values to float."""
    if value is None:
        return None
    num = float(value)
    return num if math.isfinite(num) else None


def _safe_json_loads(raw_json: str | None) -> Any:
    """Safely parse optional JSON string, returning None if empty or invalid."""
    if not raw_json:
        return None
    try:
        return json.loads(raw_json)
    except Exception:
        return None


@contextmanager
def _connect(db_path: str | Path):
    """Open a thread-safe SQLite connection, commit/rollback, and always close it."""
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | Path) -> None:
    """Create SQLite tables when using SQLite; skip filesystem writes in DynamoDB mode."""
    if get_dynamodb_table_name():
        return
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bay_presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                calibration_mode TEXT NOT NULL DEFAULT 'bay_dimensions',
                bay_width_m REAL,
                bay_length_m REAL,
                wall_height_m REAL,
                scale_factor REAL DEFAULT 0.01,
                bay_azimuth_deg REAL DEFAULT 0.0,
                homography_corners_json TEXT,
                wall_ref_points_json TEXT,
                top_pile_polygon_json TEXT,
                front_floor_points_json TEXT,
                updated_at TEXT NOT NULL
            )
            """
        )
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(bay_presets)").fetchall()
        }
        for col_name in ("top_pile_polygon_json", "front_floor_points_json"):
            if col_name not in existing_cols:
                try:
                    conn.execute(f"ALTER TABLE bay_presets ADD COLUMN {col_name} TEXT")
                except sqlite3.OperationalError as exc:
                    if "readonly" not in str(exc).lower():
                        raise
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS measurement_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                top_name TEXT,
                front_name TEXT,
                volume_m3 REAL NOT NULL,
                z_max_m REAL,
                bay_width_m REAL,
                bay_length_m REAL,
                wall_height_m REAL,
                scale_factor REAL,
                calibration_mode TEXT,
                calibration_method TEXT,
                vlm_provider TEXT,
                pile_material TEXT,
                solar_lighting TEXT,
                notes TEXT
            )
            """
        )
        conn.commit()


def _row_to_preset(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite bay_presets row into a JSON-serializable dict."""
    row_keys = set(row.keys())
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "calibration_mode": row["calibration_mode"],
        "bay_width_m": row["bay_width_m"],
        "bay_length_m": row["bay_length_m"],
        "wall_height_m": row["wall_height_m"],
        "scale_factor": row["scale_factor"],
        "bay_azimuth_deg": row["bay_azimuth_deg"],
        "homography_corners": _safe_json_loads(row["homography_corners_json"]),
        "wall_ref_points": _safe_json_loads(row["wall_ref_points_json"]),
        "top_pile_polygon": _safe_json_loads(row["top_pile_polygon_json"]) if "top_pile_polygon_json" in row_keys else None,
        "front_floor_points": _safe_json_loads(row["front_floor_points_json"]) if "front_floor_points_json" in row_keys else None,
        "updated_at": row["updated_at"],
    }


def _dynamo_item_to_preset(item: dict[str, Any]) -> dict[str, Any]:
    """Convert a DynamoDB preset item into the canonical API preset dict."""
    clean = _from_dynamo_value(item)
    homography = clean.get("homography_corners")
    if homography is None:
        homography = _safe_json_loads(clean.get("homography_corners_json"))
    wall_ref = clean.get("wall_ref_points")
    if wall_ref is None:
        wall_ref = _safe_json_loads(clean.get("wall_ref_points_json"))
    top_poly = clean.get("top_pile_polygon")
    if top_poly is None:
        top_poly = _safe_json_loads(clean.get("top_pile_polygon_json"))
    front_floor = clean.get("front_floor_points")
    if front_floor is None:
        front_floor = _safe_json_loads(clean.get("front_floor_points_json"))
    raw_id = clean.get("id")
    return {
        "id": raw_id if raw_id is not None else clean.get("name"),
        "name": clean.get("name"),
        "calibration_mode": clean.get("calibration_mode") or "bay_dimensions",
        "bay_width_m": _opt_float(clean.get("bay_width_m")),
        "bay_length_m": _opt_float(clean.get("bay_length_m")),
        "wall_height_m": _opt_float(clean.get("wall_height_m")),
        "scale_factor": _opt_float(clean.get("scale_factor")),
        "bay_azimuth_deg": _opt_float(clean.get("bay_azimuth_deg")),
        "homography_corners": homography,
        "wall_ref_points": wall_ref,
        "top_pile_polygon": top_poly,
        "front_floor_points": front_floor,
        "updated_at": clean.get("updated_at"),
    }


def _query_all_by_pk(table: Any, pk_value: str, **extra_kwargs: Any) -> list[dict[str, Any]]:
    """Query all DynamoDB items under a partition key, following LastEvaluatedKey pagination."""
    from boto3.dynamodb.conditions import Key

    items: list[dict[str, Any]] = []
    query_kwargs: dict[str, Any] = {
        "KeyConditionExpression": Key("PK").eq(pk_value),
        **extra_kwargs,
    }
    max_items = query_kwargs.pop("_max_items", None)
    while True:
        resp = table.query(**query_kwargs)
        batch = resp.get("Items") or []
        items.extend(batch)
        if max_items is not None and len(items) >= max_items:
            return items[:max_items]
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        query_kwargs["ExclusiveStartKey"] = last_key
    return items


def list_bay_presets(db_path: str | Path) -> list[dict[str, Any]]:
    """Return all saved bay presets ordered alphabetically by name."""
    if get_dynamodb_table_name():
        table = _get_dynamo_table()
        items = _query_all_by_pk(table, "PRESET")
        presets = [_dynamo_item_to_preset(it) for it in items]
        presets.sort(key=lambda p: str(p.get("name") or "").lower())
        return presets

    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM bay_presets ORDER BY LOWER(name) ASC").fetchall()
    return [_row_to_preset(r) for r in rows]


def save_bay_preset(db_path: str | Path, preset: dict[str, Any]) -> dict[str, Any]:
    """Insert or update a bay preset by unique name."""
    name = str(preset.get("name") or "").strip()
    if not name:
        raise ValueError("Preset name is required.")

    cal_mode = str(preset.get("calibration_mode") or "bay_dimensions").strip()
    bay_w = preset.get("bay_width_m")
    bay_l = preset.get("bay_length_m")
    wall_h = preset.get("wall_height_m")
    sf = preset.get("scale_factor", 0.01)
    az = preset.get("bay_azimuth_deg", 0.0)
    homo = preset.get("homography_corners")
    wall_ref = preset.get("wall_ref_points")
    top_poly = preset.get("top_pile_polygon")
    front_floor = preset.get("front_floor_points")
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if get_dynamodb_table_name():
        table = _get_dynamo_table()
        preset_id = int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:10], 16)
        item = {
            "PK": "PRESET",
            "SK": f"NAME#{name}",
            "entity_type": "bay_preset",
            "id": preset_id,
            "name": name,
            "calibration_mode": cal_mode,
            "bay_width_m": _to_dynamo_value(bay_w),
            "bay_length_m": _to_dynamo_value(bay_l),
            "wall_height_m": _to_dynamo_value(wall_h),
            "scale_factor": _to_dynamo_value(sf),
            "bay_azimuth_deg": _to_dynamo_value(az),
            "homography_corners": _to_dynamo_value(homo),
            "wall_ref_points": _to_dynamo_value(wall_ref),
            "top_pile_polygon": _to_dynamo_value(top_poly),
            "front_floor_points": _to_dynamo_value(front_floor),
            "updated_at": now_iso,
        }
        table.put_item(Item=item)
        return _dynamo_item_to_preset(item)

    init_db(db_path)
    homo_json = json.dumps(homo) if homo is not None else None
    wall_json = json.dumps(wall_ref) if wall_ref is not None else None
    poly_json = json.dumps(top_poly) if top_poly is not None else None
    floor_json = json.dumps(front_floor) if front_floor is not None else None

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO bay_presets (
                name, calibration_mode, bay_width_m, bay_length_m, wall_height_m,
                scale_factor, bay_azimuth_deg, homography_corners_json, wall_ref_points_json,
                top_pile_polygon_json, front_floor_points_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                calibration_mode = excluded.calibration_mode,
                bay_width_m = excluded.bay_width_m,
                bay_length_m = excluded.bay_length_m,
                wall_height_m = excluded.wall_height_m,
                scale_factor = excluded.scale_factor,
                bay_azimuth_deg = excluded.bay_azimuth_deg,
                homography_corners_json = excluded.homography_corners_json,
                wall_ref_points_json = excluded.wall_ref_points_json,
                top_pile_polygon_json = excluded.top_pile_polygon_json,
                front_floor_points_json = excluded.front_floor_points_json,
                updated_at = excluded.updated_at
            """,
            (name, cal_mode, bay_w, bay_l, wall_h, sf, az, homo_json, wall_json, poly_json, floor_json, now_iso),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM bay_presets WHERE name = ?", (name,)).fetchone()
    assert row is not None
    return _row_to_preset(row)


def delete_bay_preset(
    db_path: str | Path,
    preset_id: int | str | None = None,
    name: str | None = None,
) -> bool:
    """Delete a bay preset by id or name. Returns True if an item was deleted."""
    if get_dynamodb_table_name():
        table = _get_dynamo_table()
        if name and str(name).strip():
            clean_name = str(name).strip()
            resp = table.delete_item(
                Key={"PK": "PRESET", "SK": f"NAME#{clean_name}"},
                ReturnValues="ALL_OLD",
            )
            return bool(resp.get("Attributes"))
        if preset_id is not None:
            target = str(preset_id).strip()
            items = _query_all_by_pk(table, "PRESET", ProjectionExpression="PK, SK, id")
            for item in items:
                if str(_from_dynamo_value(item.get("id"))) == target:
                    resp = table.delete_item(
                        Key={"PK": item["PK"], "SK": item["SK"]},
                        ReturnValues="ALL_OLD",
                    )
                    return bool(resp.get("Attributes"))
        return False

    init_db(db_path)
    with _connect(db_path) as conn:
        if preset_id is not None:
            try:
                pid_int = int(preset_id)
            except (TypeError, ValueError):
                return False
            cur = conn.execute("DELETE FROM bay_presets WHERE id = ?", (pid_int,))
        elif name:
            cur = conn.execute("DELETE FROM bay_presets WHERE name = ?", (str(name).strip(),))
        else:
            return False
        conn.commit()
        return cur.rowcount > 0


def _row_to_history(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite measurement_history row into a JSON-serializable dict."""
    return {
        "id": int(row["id"]),
        "created_at": row["created_at"],
        "top_name": row["top_name"],
        "front_name": row["front_name"],
        "volume_m3": row["volume_m3"],
        "z_max_m": row["z_max_m"],
        "bay_width_m": row["bay_width_m"],
        "bay_length_m": row["bay_length_m"],
        "wall_height_m": row["wall_height_m"],
        "scale_factor": row["scale_factor"],
        "calibration_mode": row["calibration_mode"],
        "calibration_method": row["calibration_method"],
        "vlm_provider": row["vlm_provider"],
        "pile_material": row["pile_material"],
        "solar_lighting": row["solar_lighting"],
        "notes": row["notes"],
    }


def _dynamo_item_to_history(item: dict[str, Any]) -> dict[str, Any]:
    """Convert a DynamoDB history item into the canonical API history dict."""
    clean = _from_dynamo_value(item)
    created_at = clean.get("created_at") or clean.get("timestamp")
    return {
        "id": clean.get("id") if clean.get("id") is not None else clean.get("SK"),
        "created_at": created_at,
        "top_name": clean.get("top_name"),
        "front_name": clean.get("front_name"),
        "volume_m3": _opt_float(clean.get("volume_m3")),
        "z_max_m": _opt_float(clean.get("z_max_m")),
        "bay_width_m": _opt_float(clean.get("bay_width_m")),
        "bay_length_m": _opt_float(clean.get("bay_length_m")),
        "wall_height_m": _opt_float(clean.get("wall_height_m")),
        "scale_factor": _opt_float(clean.get("scale_factor")),
        "calibration_mode": clean.get("calibration_mode"),
        "calibration_method": clean.get("calibration_method"),
        "vlm_provider": clean.get("vlm_provider"),
        "pile_material": clean.get("pile_material"),
        "solar_lighting": clean.get("solar_lighting"),
        "notes": clean.get("notes"),
    }


def list_history(db_path: str | Path, limit: int = 100) -> list[dict[str, Any]]:
    """Return measurement history entries, newest first."""
    lim = max(1, min(int(limit), 1000))
    if get_dynamodb_table_name():
        table = _get_dynamo_table()
        items = _query_all_by_pk(
            table,
            "HISTORY",
            ScanIndexForward=False,
            Limit=lim,
            _max_items=lim,
        )
        return [_dynamo_item_to_history(it) for it in items]

    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM measurement_history ORDER BY id DESC LIMIT ?",
            (lim,),
        ).fetchall()
    return [_row_to_history(r) for r in rows]


def add_history_entry(db_path: str | Path, entry: dict[str, Any]) -> dict[str, Any]:
    """Insert a measurement history entry and return the persisted record."""
    now_dt = datetime.now(timezone.utc)
    default_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    created_at = str(entry.get("created_at") or entry.get("timestamp") or default_iso)
    vol = float(entry["volume_m3"])
    if not math.isfinite(vol):
        raise ValueError("volume_m3 must be a finite number.")

    if get_dynamodb_table_name():
        table = _get_dynamo_table()
        sort_ts = (
            str(entry["created_at"])
            if entry.get("created_at")
            else now_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        )
        id_hex = uuid.uuid4().hex[:12]
        item = {
            "PK": "HISTORY",
            "SK": f"TS#{sort_ts}#{id_hex}",
            "entity_type": "measurement_history",
            "id": id_hex,
            "created_at": created_at,
            "timestamp": created_at,
            "top_name": entry.get("top_name"),
            "front_name": entry.get("front_name"),
            "volume_m3": _to_dynamo_value(vol),
            "z_max_m": _to_dynamo_value(entry.get("z_max_m")),
            "bay_width_m": _to_dynamo_value(entry.get("bay_width_m")),
            "bay_length_m": _to_dynamo_value(entry.get("bay_length_m")),
            "wall_height_m": _to_dynamo_value(entry.get("wall_height_m")),
            "scale_factor": _to_dynamo_value(entry.get("scale_factor")),
            "calibration_mode": entry.get("calibration_mode"),
            "calibration_method": entry.get("calibration_method"),
            "vlm_provider": entry.get("vlm_provider"),
            "pile_material": entry.get("pile_material"),
            "solar_lighting": entry.get("solar_lighting"),
            "notes": entry.get("notes"),
        }
        table.put_item(Item=item)
        return _dynamo_item_to_history(item)

    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO measurement_history (
                created_at, top_name, front_name, volume_m3, z_max_m,
                bay_width_m, bay_length_m, wall_height_m, scale_factor,
                calibration_mode, calibration_method, vlm_provider,
                pile_material, solar_lighting, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                entry.get("top_name"),
                entry.get("front_name"),
                vol,
                entry.get("z_max_m"),
                entry.get("bay_width_m"),
                entry.get("bay_length_m"),
                entry.get("wall_height_m"),
                entry.get("scale_factor"),
                entry.get("calibration_mode"),
                entry.get("calibration_method"),
                entry.get("vlm_provider"),
                entry.get("pile_material"),
                entry.get("solar_lighting"),
                entry.get("notes"),
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM measurement_history WHERE id = ?", (cur.lastrowid,)).fetchone()
    assert row is not None
    return _row_to_history(row)


def delete_history_entry(
    db_path: str | Path,
    entry_id: int | str | None = None,
    delete_all: bool = False,
) -> int:
    """Delete one measurement history row by id or clear all rows. Returns deleted count."""
    if get_dynamodb_table_name():
        table = _get_dynamo_table()
        if delete_all:
            items = _query_all_by_pk(table, "HISTORY", ProjectionExpression="PK, SK")
            if not items:
                return 0
            with table.batch_writer() as batch:
                for item in items:
                    batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
            return len(items)
        if entry_id is not None:
            target = str(entry_id).strip()
            items = _query_all_by_pk(table, "HISTORY", ProjectionExpression="PK, SK, id")
            deleted = 0
            for item in items:
                if str(item.get("id")) == target or item.get("SK") == target:
                    resp = table.delete_item(
                        Key={"PK": item["PK"], "SK": item["SK"]},
                        ReturnValues="ALL_OLD",
                    )
                    if resp.get("Attributes"):
                        deleted += 1
            return deleted
        return 0

    init_db(db_path)
    with _connect(db_path) as conn:
        if delete_all:
            cur = conn.execute("DELETE FROM measurement_history")
        elif entry_id is not None:
            try:
                eid_int = int(entry_id)
            except (TypeError, ValueError):
                return 0
            cur = conn.execute("DELETE FROM measurement_history WHERE id = ?", (eid_int,))
        else:
            return 0
        conn.commit()
        return int(cur.rowcount)


def export_history_csv(db_path: str | Path, limit: int = 1000) -> str:
    """Export measurement history as CSV text."""
    rows = list_history(db_path, limit=limit)
    fieldnames = [
        "id",
        "created_at",
        "top_name",
        "front_name",
        "volume_m3",
        "z_max_m",
        "bay_width_m",
        "bay_length_m",
        "wall_height_m",
        "scale_factor",
        "calibration_mode",
        "calibration_method",
        "vlm_provider",
        "pile_material",
        "solar_lighting",
        "notes",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k) for k in fieldnames})
    return buf.getvalue()
