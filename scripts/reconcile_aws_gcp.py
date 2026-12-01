"""AWS vs. GCP Reconciliation Script — exact row/object counts + SHA-256 checksums.

Compares:
  1. DynamoDB vs. Cloud Bigtable (telemetry rows)
  2. RDS PostgreSQL vs. Cloud SQL PostgreSQL (plants, devices, maintenance_logs)
  3. S3 vs. Cloud Storage (object keys and exact byte SHA-256 hashes)

Writes a signed/timestamped JSON report to `cairn-outputs/reconciliation_report.json`
and exits non-zero if any count or SHA-256 checksum diverges.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import psycopg

from scripts.backfill_aws_to_gcp import normalize_ddb_item


def sha256_canonical(data: Any) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def compare_store(name: str, aws_rows: Any, gcp_rows: Any) -> dict[str, Any]:
    aws_count = len(aws_rows)
    gcp_count = len(gcp_rows)
    aws_hash = sha256_canonical(aws_rows)
    gcp_hash = sha256_canonical(gcp_rows)
    matched = (aws_count == gcp_count) and (aws_hash == gcp_hash)
    return {
        "store": name,
        "aws_count": aws_count,
        "gcp_count": gcp_count,
        "aws_sha256": aws_hash,
        "gcp_sha256": gcp_hash,
        "status": "PASS" if matched else "FAIL",
    }


def _fetch_ddb_rows() -> list[dict[str, str]]:
    region = os.environ.get("AWS_REGION", "ap-southeast-2")
    table = boto3.resource("dynamodb", region_name=region).Table(os.environ["DYNAMODB_TABLE_NAME"])
    items: list[dict[str, Any]] = []
    scan_kwargs: dict[str, Any] = {}
    while True:
        resp = table.scan(**scan_kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    normalized = [normalize_ddb_item(i) for i in items]
    return sorted(normalized, key=lambda r: (r["sensor_id"], int(r["seq_id"])))


def _fetch_bigtable_rows() -> list[dict[str, str]]:
    from google.cloud import bigtable

    client = bigtable.Client(project=os.environ["GCP_PROJECT_ID"], admin=False)
    table = client.instance(os.environ["BIGTABLE_INSTANCE_ID"]).table(
        os.environ.get("BIGTABLE_TABLE_ID", "device-telemetry")
    )
    rows: list[dict[str, str]] = []
    for row in table.read_rows():
        fam = row.cells.get("telemetry", {})
        rec: dict[str, str] = {}
        for col_bytes, cells in fam.items():
            col = col_bytes.decode("utf-8")
            if col != "ingested_at_utc" and cells:
                rec[col] = cells[0].value.decode("utf-8")
        if "sensor_id" in rec and "seq_id" in rec:
            rows.append(rec)
    return sorted(rows, key=lambda r: (r["sensor_id"], int(r["seq_id"])))


def _fetch_pg_table(conninfo: str, table: str, order_col: str) -> list[list[str]]:
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {table} ORDER BY {order_col}")
        return [[str(v) for v in row] for row in cur.fetchall()]


def _fetch_s3_hashes() -> dict[str, str]:
    s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION", "ap-southeast-2"))
    bucket = os.environ["S3_BUCKET_NAME"]
    hashes: dict[str, str] = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            hashes[key] = hashlib.sha256(body).hexdigest()
    return dict(sorted(hashes.items()))


def _fetch_gcs_hashes() -> dict[str, str]:
    from google.cloud import storage

    bucket = storage.Client(project=os.environ["GCP_PROJECT_ID"]).bucket(os.environ["GCS_BUCKET_NAME"])
    hashes: dict[str, str] = {}
    for blob in bucket.list_blobs():
        hashes[blob.name] = hashlib.sha256(blob.download_as_bytes()).hexdigest()
    return dict(sorted(hashes.items()))


def run_reconciliation(out_path: Path) -> dict[str, Any]:
    aws_pg = (
        f"host={os.environ['RDS_HOST']} port={os.environ.get('RDS_PORT', '5432')} "
        f"dbname={os.environ.get('RDS_DB', 'iot_metadata')} user={os.environ.get('RDS_USER', 'iot_admin')} "
        f"password={os.environ['RDS_PASSWORD']} sslmode=require"
    )
    gcp_pg = (
        f"host={os.environ['CLOUDSQL_HOST']} port={os.environ.get('CLOUDSQL_PORT', '5432')} "
        f"dbname={os.environ.get('CLOUDSQL_DB', 'iot_metadata')} user={os.environ.get('CLOUDSQL_USER', 'iot_admin')} "
        f"password={os.environ['CLOUDSQL_PASSWORD']}"
    )

    checks = [
        compare_store("device_telemetry (DynamoDB vs Bigtable)", _fetch_ddb_rows(), _fetch_bigtable_rows()),
        compare_store("relational.plants (RDS vs Cloud SQL)", _fetch_pg_table(aws_pg, "plants", "plant_id"), _fetch_pg_table(gcp_pg, "plants", "plant_id")),
        compare_store("relational.devices (RDS vs Cloud SQL)", _fetch_pg_table(aws_pg, "devices", "sensor_id"), _fetch_pg_table(gcp_pg, "devices", "sensor_id")),
        compare_store("relational.maintenance_logs (RDS vs Cloud SQL)", _fetch_pg_table(aws_pg, "maintenance_logs", "log_id"), _fetch_pg_table(gcp_pg, "maintenance_logs", "log_id")),
        compare_store("object_storage (S3 vs Cloud Storage)", _fetch_s3_hashes(), _fetch_gcs_hashes()),
    ]
    overall = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"
    report = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "overall_status": overall,
        "checks": checks,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main() -> None:
    report = run_reconciliation(Path("cairn-outputs/reconciliation_report.json"))
    sys.exit(0 if report["overall_status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
