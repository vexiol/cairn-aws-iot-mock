"""AWS Lambda handler for synthetic IoT telemetry (Kinesis) and alerts (SQS)."""

from __future__ import annotations

import base64
import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3

_DDB_TABLE = os.environ["DYNAMODB_TABLE_NAME"]
_S3_BUCKET = os.environ["S3_BUCKET_NAME"]

_dynamodb = boto3.resource("dynamodb")
_s3 = boto3.client("s3")
_table = _dynamodb.Table(_DDB_TABLE)


def _to_decimal(obj: Any) -> Any:
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_decimal(v) for v in obj]
    return obj


def _process_telemetry(payload: dict[str, Any]) -> None:
    item = _to_decimal(
        {
            "sensor_id": str(payload["sensor_id"]),
            "seq_id": int(payload["seq_id"]),
            "plant_id": str(payload.get("plant_id", "plant-01")),
            "timestamp_utc": str(payload["timestamp_utc"]),
            "temperature_c": payload["temperature_c"],
            "vibration_mm_s": payload["vibration_mm_s"],
            "pressure_bar": payload["pressure_bar"],
            "rpm": payload["rpm"],
            "status": str(payload.get("status", "ok")),
            "ingested_at_utc": datetime.now(UTC).isoformat(),
        }
    )
    _table.put_item(Item=item)


def _archive_alert(payload: dict[str, Any]) -> None:
    sensor_id = str(payload.get("sensor_id", "unknown"))
    seq_id = int(payload.get("seq_id", 0))
    key = f"alerts/{sensor_id}/seq-{seq_id:08d}.json"
    _s3.put_object(
        Bucket=_S3_BUCKET,
        Key=key,
        Body=json.dumps(payload, sort_keys=True).encode("utf-8"),
        ContentType="application/json",
    )


def handler(event: dict[str, Any], _context: Any) -> dict[str, int]:
    processed = 0
    alerts_archived = 0
    for record in event.get("Records", []):
        source = record.get("eventSource", "")
        if source == "aws:kinesis":
            raw = base64.b64decode(record["kinesis"]["data"]).decode("utf-8")
            payload = json.loads(raw)
            _process_telemetry(payload)
            processed += 1
        elif source == "aws:sqs":
            payload = json.loads(record["body"])
            source_arn = str(record.get("eventSourceARN", ""))
            if "telemetry-queue" in source_arn:
                _process_telemetry(payload)
                processed += 1
            else:
                _archive_alert(payload)
                alerts_archived += 1
    return {"processed": processed, "alerts_archived": alerts_archived}
