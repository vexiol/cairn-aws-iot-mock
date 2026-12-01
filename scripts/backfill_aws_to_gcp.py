"""Deterministic backfill utility: AWS (DynamoDB, RDS, S3) -> GCP (Bigtable, Cloud SQL, Cloud Storage)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3
import psycopg

from scripts.seed_rds import _DDL

_TELEMETRY_FIELDS = (
    "sensor_id",
    "plant_id",
    "seq_id",
    "timestamp_utc",
    "temperature_c",
    "vibration_mm_s",
    "pressure_bar",
    "rpm",
    "status",
)


def normalize_ddb_item(item: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in _TELEMETRY_FIELDS:
        val = item.get(field)
        if isinstance(val, Decimal):
            out[field] = str(int(val) if val % 1 == 0 else float(val))
        elif val is not None:
            out[field] = str(val)
    return out


def backfill_dynamodb_to_bigtable() -> int:
    from google.cloud import bigtable

    region = os.environ.get("AWS_REGION", "ap-southeast-2")
    table_name = os.environ["DYNAMODB_TABLE_NAME"]
    gcp_project = os.environ["GCP_PROJECT_ID"]
    bt_instance = os.environ["BIGTABLE_INSTANCE_ID"]
    bt_table_id = os.environ.get("BIGTABLE_TABLE_ID", "device-telemetry")

    ddb_table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    items: list[dict[str, Any]] = []
    scan_kwargs: dict[str, Any] = {}
    while True:
        resp = ddb_table.scan(**scan_kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

    bt_client = bigtable.Client(project=gcp_project, admin=False)
    bt_table = bt_client.instance(bt_instance).table(bt_table_id)
    ts = datetime.now(UTC)

    written = 0
    for raw in items:
        norm = normalize_ddb_item(raw)
        row_key = f"{norm['sensor_id']}#{int(norm['seq_id']):08d}".encode()
        row = bt_table.direct_row(row_key)
        for k, v in norm.items():
            row.set_cell("telemetry", k.encode("utf-8"), v.encode("utf-8"), timestamp=ts)
        row.commit()
        written += 1
    return written


def backfill_rds_to_cloudsql() -> dict[str, int]:
    aws_conninfo = (
        f"host={os.environ['RDS_HOST']} port={os.environ.get('RDS_PORT', '5432')} "
        f"dbname={os.environ.get('RDS_DB', 'iot_metadata')} user={os.environ.get('RDS_USER', 'iot_admin')} "
        f"password={os.environ['RDS_PASSWORD']} sslmode=require"
    )
    gcp_conninfo = (
        f"host={os.environ['CLOUDSQL_HOST']} port={os.environ.get('CLOUDSQL_PORT', '5432')} "
        f"dbname={os.environ.get('CLOUDSQL_DB', 'iot_metadata')} user={os.environ.get('CLOUDSQL_USER', 'iot_admin')} "
        f"password={os.environ['CLOUDSQL_PASSWORD']}"
    )

    counts: dict[str, int] = {}
    with psycopg.connect(aws_conninfo) as src, psycopg.connect(gcp_conninfo) as dst:
        with dst.cursor() as dcur:
            dcur.execute(_DDL)

        with src.cursor() as scur, dst.cursor() as dcur:
            scur.execute("SELECT plant_id, name, region_label, cloud_region FROM plants ORDER BY plant_id")
            plants = scur.fetchall()
            dcur.executemany(
                "INSERT INTO plants (plant_id, name, region_label, cloud_region) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (plant_id) DO NOTHING",
                plants,
            )
            counts["plants"] = len(plants)

            scur.execute(
                "SELECT sensor_id, plant_id, wave, firmware_version, installed_at FROM devices ORDER BY sensor_id"
            )
            devices = scur.fetchall()
            dcur.executemany(
                "INSERT INTO devices (sensor_id, plant_id, wave, firmware_version, installed_at) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (sensor_id) DO NOTHING",
                devices,
            )
            counts["devices"] = len(devices)

            scur.execute(
                "SELECT log_id, sensor_id, severity, summary, recorded_at FROM maintenance_logs ORDER BY log_id"
            )
            logs = scur.fetchall()
            dcur.executemany(
                "INSERT INTO maintenance_logs (log_id, sensor_id, severity, summary, recorded_at) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (log_id) DO NOTHING",
                logs,
            )
            counts["maintenance_logs"] = len(logs)
        dst.commit()
    return counts


def backfill_s3_to_gcs() -> int:
    from google.cloud import storage

    region = os.environ.get("AWS_REGION", "ap-southeast-2")
    s3_bucket = os.environ["S3_BUCKET_NAME"]
    gcp_project = os.environ["GCP_PROJECT_ID"]
    gcs_bucket_name = os.environ["GCS_BUCKET_NAME"]

    s3 = boto3.client("s3", region_name=region)
    gcs_bucket = storage.Client(project=gcp_project).bucket(gcs_bucket_name)

    copied = 0
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=s3_bucket):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            resp = s3.get_object(Bucket=s3_bucket, Key=key)
            body = resp["Body"].read()
            content_type = resp.get("ContentType", "application/octet-stream")
            gcs_bucket.blob(key).upload_from_string(body, content_type=content_type)
            copied += 1
    return copied


def main() -> None:
    summary = {
        "dynamodb_to_bigtable_rows": backfill_dynamodb_to_bigtable(),
        "rds_to_cloudsql_rows": backfill_rds_to_cloudsql(),
        "s3_to_gcs_objects": backfill_s3_to_gcs(),
    }
    print(json.dumps({"backfill_summary": summary}, indent=2))


if __name__ == "__main__":
    main()
