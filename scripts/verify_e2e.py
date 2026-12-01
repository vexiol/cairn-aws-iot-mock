"""End-to-end verification for the mock AWS IoT estate.

Confirms live data flows across every layer:
Sensors (mTLS MQTT) -> IoT Core -> Kinesis/SQS -> Lambda -> DynamoDB/RDS/S3 -> EC2 API.
"""

from __future__ import annotations

import json
import os
import sys
import time

import boto3
import psycopg
import requests

from simulator.config import SimulatorConfig
from simulator.sensor_sim import publish_batch


def verify_e2e() -> int:
    region = os.environ.get("AWS_REGION", "eu-west-2")
    table_name = os.environ["DYNAMODB_TABLE_NAME"]
    bucket_name = os.environ["S3_BUCKET_NAME"]
    api_base = os.environ["API_BASE_URL"].rstrip("/")

    print("1/5 Publishing synthetic verification burst (seq 19..20, triggers SQS anomaly rule)...")
    sim_cfg = SimulatorConfig.from_env(wave_override="all")
    published = publish_batch(sim_cfg, start_seq=19, messages_per_sensor=2, interval_seconds=0.2)
    assert published == 200, f"expected 200 published messages, got {published}"

    print("2/5 Waiting for Kinesis/SQS -> Lambda -> DynamoDB ingestion...")
    ddb = boto3.resource("dynamodb", region_name=region).Table(table_name)
    ddb_count = 0
    for _ in range(15):
        ddb_count = ddb.scan(Select="COUNT")["Count"]
        if ddb_count >= 100:
            break
        time.sleep(2)
    assert ddb_count >= 100, f"DynamoDB expected >=100 items, found {ddb_count}"
    print(f"    DynamoDB OK: {ddb_count} records present in {table_name}")

    print("3/5 Checking S3 seeded objects + Lambda-archived SQS alerts...")
    s3 = boto3.client("s3", region_name=region)
    all_objs = s3.list_objects_v2(Bucket=bucket_name).get("Contents", [])
    alert_objs = [o["Key"] for o in all_objs if o["Key"].startswith("alerts/")]
    assert len(all_objs) >= 7, f"Expected seeded S3 objects, found {len(all_objs)}"
    assert len(alert_objs) >= 1, "Expected at least 1 SQS->Lambda archived alert under alerts/"
    print(f"    S3 OK: {len(all_objs)} total objects ({len(alert_objs)} archived alerts)")

    print("4/5 Checking RDS PostgreSQL relational metadata...")
    conninfo = (
        f"host={os.environ['RDS_HOST']} "
        f"port={os.environ.get('RDS_PORT', '5432')} "
        f"dbname={os.environ.get('RDS_DB', 'iot_metadata')} "
        f"user={os.environ.get('RDS_USER', 'iot_admin')} "
        f"password={os.environ['RDS_PASSWORD']} "
        "sslmode=require"
    )
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM plants")
        plants_n = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM devices")
        devices_n = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM maintenance_logs")
        logs_n = cur.fetchone()[0]
    assert plants_n == 4 and devices_n == 100 and logs_n == 200
    print(f"    RDS OK: plants={plants_n}, devices={devices_n}, maintenance_logs={logs_n}")

    print("5/5 Checking EC2 Status API (/health, /devices, /devices/sensor-010)...")
    health = requests.get(f"{api_base}/health", timeout=10)
    health.raise_for_status()
    devices = requests.get(f"{api_base}/devices", timeout=10)
    devices.raise_for_status()
    sensor10 = requests.get(f"{api_base}/devices/sensor-010", timeout=10)
    sensor10.raise_for_status()
    assert len(sensor10.json().get("records", [])) >= 1, "Expected telemetry for sensor-010"
    print(
        "    EC2 API OK:",
        json.dumps(
            {
                "health": health.json(),
                "unique_sensors": devices.json().get("unique_sensors"),
                "sensor_010_records": len(sensor10.json().get("records", [])),
            }
        ),
    )
    print("\nE2E VERIFICATION PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(verify_e2e())
