"""Cloud Run Function (2nd gen) triggered by Pub/Sub to ingest telemetry into Bigtable and archive alerts to GCS."""

from __future__ import annotations

import base64
import json
import os
from datetime import UTC, datetime
from typing import Any

import functions_framework
from google.cloud import bigtable, storage

_PROJECT_ID = os.environ["GCP_PROJECT_ID"]
_BT_INSTANCE = os.environ.get("BIGTABLE_INSTANCE_ID", "")
_BT_TABLE = os.environ.get("BIGTABLE_TABLE_ID", "device-telemetry")
_GCS_BUCKET = os.environ["GCS_BUCKET_NAME"]

_storage_client = storage.Client(project=_PROJECT_ID)
_bt_client = bigtable.Client(project=_PROJECT_ID, admin=False) if _BT_INSTANCE else None


def _write_bigtable(payload: dict[str, Any]) -> None:
    if _bt_client is None or not _BT_INSTANCE:
        return
    instance = _bt_client.instance(_BT_INSTANCE)
    table = instance.table(_BT_TABLE)
    sensor_id = str(payload["sensor_id"])
    seq_id = int(payload["seq_id"])
    row_key = f"{sensor_id}#{seq_id:08d}".encode("utf-8")
    row = table.direct_row(row_key)
    ts = datetime.now(UTC)
    for field in (
        "sensor_id",
        "plant_id",
        "wave",
        "seq_id",
        "timestamp_utc",
        "temperature_c",
        "vibration_mm_s",
        "pressure_bar",
        "rpm",
        "status",
    ):
        if field in payload:
            row.set_cell("telemetry", field.encode("utf-8"), str(payload[field]).encode("utf-8"), timestamp=ts)
    row.set_cell("telemetry", b"ingested_at_utc", ts.isoformat().encode("utf-8"), timestamp=ts)
    row.commit()


def _archive_alert(payload: dict[str, Any]) -> None:
    sensor_id = str(payload.get("sensor_id", "unknown"))
    seq_id = int(payload.get("seq_id", 0))
    key = f"alerts/{sensor_id}/seq-{seq_id:08d}.json"
    bucket = _storage_client.bucket(_GCS_BUCKET)
    bucket.blob(key).upload_from_string(
        json.dumps(payload, sort_keys=True),
        content_type="application/json",
    )


@functions_framework.cloud_event
def handle_pubsub(cloud_event: Any) -> None:
    data = cloud_event.data["message"]["data"]
    payload = json.loads(base64.b64decode(data).decode("utf-8"))
    _write_bigtable(payload)
    if float(payload.get("temperature_c", 0)) > 80.0 or float(payload.get("vibration_mm_s", 0)) > 7.5:
        _archive_alert(payload)
