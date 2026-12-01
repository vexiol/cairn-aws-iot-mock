"""Deterministic synthetic seed script for RDS PostgreSQL (plants, devices, maintenance_logs)."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta

import psycopg

_PLANTS = [
    ("plant-guj-01", "Synthetic Turbine Plant A", "Gujarat", "eu-west-2"),
    ("plant-guj-02", "Synthetic Pharma Line B", "Gujarat", "eu-west-2"),
    ("plant-mh-01", "Synthetic Chemical Unit C", "Maharashtra", "eu-west-2"),
    ("plant-mh-02", "Synthetic Energy Substation D", "Maharashtra", "eu-west-2"),
]

_BASE_TS = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)

_DDL = """
CREATE TABLE IF NOT EXISTS plants (
    plant_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    region_label TEXT NOT NULL,
    cloud_region TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS devices (
    sensor_id TEXT PRIMARY KEY,
    plant_id TEXT NOT NULL REFERENCES plants(plant_id),
    wave TEXT NOT NULL,
    firmware_version TEXT NOT NULL,
    installed_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS maintenance_logs (
    log_id INTEGER PRIMARY KEY,
    sensor_id TEXT NOT NULL REFERENCES devices(sensor_id),
    severity TEXT NOT NULL,
    summary TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL
);
"""


def build_seed_rows() -> tuple[list[tuple], list[tuple], list[tuple]]:
    devices = []
    for i in range(1, 101):
        sensor_id = f"sensor-{i:03d}"
        plant_id = _PLANTS[(i - 1) % len(_PLANTS)][0]
        wave = "wave-1" if i <= 50 else "wave-2"
        fw = "v2.4.1" if i % 2 == 0 else "v2.4.0"
        installed_at = _BASE_TS + timedelta(hours=i)
        devices.append((sensor_id, plant_id, wave, fw, installed_at))

    logs = []
    severities = ("INFO", "WARN", "ALERT")
    for idx in range(1, 201):
        sensor_idx = ((idx - 1) % 100) + 1
        sensor_id = f"sensor-{sensor_idx:03d}"
        severity = severities[idx % len(severities)]
        summary = f"Synthetic inspection #{idx:03d} for {sensor_id} ({severity})"
        recorded_at = _BASE_TS + timedelta(days=10, minutes=idx * 15)
        logs.append((idx, sensor_id, severity, summary, recorded_at))

    return list(_PLANTS), devices, logs


def seed_rds() -> dict[str, object]:
    conninfo = (
        f"host={os.environ['RDS_HOST']} "
        f"port={os.environ.get('RDS_PORT', '5432')} "
        f"dbname={os.environ.get('RDS_DB', 'iot_metadata')} "
        f"user={os.environ.get('RDS_USER', 'iot_admin')} "
        f"password={os.environ['RDS_PASSWORD']} "
        "sslmode=require"
    )
    plants, devices, logs = build_seed_rows()

    with psycopg.connect(conninfo) as conn:
        with conn.cursor() as cur:
            cur.execute(_DDL)
            cur.executemany(
                "INSERT INTO plants (plant_id, name, region_label, cloud_region) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (plant_id) DO NOTHING",
                plants,
            )
            cur.executemany(
                "INSERT INTO devices (sensor_id, plant_id, wave, firmware_version, installed_at) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (sensor_id) DO NOTHING",
                devices,
            )
            cur.executemany(
                "INSERT INTO maintenance_logs (log_id, sensor_id, severity, summary, recorded_at) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (log_id) DO NOTHING",
                logs,
            )
        conn.commit()

        summary: dict[str, object] = {}
        with conn.cursor() as cur:
            for table, order_col in (
                ("plants", "plant_id"),
                ("devices", "sensor_id"),
                ("maintenance_logs", "log_id"),
            ):
                cur.execute(f"SELECT * FROM {table} ORDER BY {order_col}")
                rows = [[str(v) for v in row] for row in cur.fetchall()]
                digest = hashlib.sha256(
                    json.dumps(rows, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                summary[table] = {"count": len(rows), "sha256": digest}

    print(json.dumps({"rds_seed": summary}, indent=2))
    return summary


if __name__ == "__main__":
    seed_rds()
