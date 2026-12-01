"""Offline unit tests for deterministic simulator, seed payloads, and Lambda handler."""

from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock

from scripts.seed_rds import build_seed_rows
from scripts.seed_s3 import build_synthetic_s3_objects
from simulator.config import SimulatorConfig
from simulator.sensor_sim import build_telemetry_payload


def test_simulator_payload_is_deterministic_and_injects_anomalies() -> None:
    p1 = build_telemetry_payload(sensor_index=10, seq_id=20, seed=20261201)
    p2 = build_telemetry_payload(sensor_index=10, seq_id=20, seed=20261201)
    assert p1 == p2
    assert p1["sensor_id"] == "sensor-010"
    assert p1["status"] == "alert"
    assert p1["temperature_c"] > 80.0
    assert p1["vibration_mm_s"] > 7.5


def test_simulator_waves_partition_100_sensors_cleanly() -> None:
    w1 = list(SimulatorConfig.from_env(wave_override="wave1").sensor_indices())
    w2 = list(SimulatorConfig.from_env(wave_override="wave2").sensor_indices())
    all_sensors = list(SimulatorConfig.from_env(wave_override="all").sensor_indices())
    assert len(w1) == 50 and w1[0] == 1 and w1[-1] == 50
    assert len(w2) == 50 and w2[0] == 51 and w2[-1] == 100
    assert w1 + w2 == all_sensors


def test_seed_builders_are_deterministic() -> None:
    plants, devices, logs = build_seed_rows()
    assert len(plants) == 4
    assert len(devices) == 100
    assert len(logs) == 200

    objs = build_synthetic_s3_objects()
    assert len(objs) == 7
    assert "exports/baseline-calibration-2026-12-01.csv" in objs


def test_lambda_handler_processes_kinesis_and_sqs(monkeypatch) -> None:
    monkeypatch.setenv("DYNAMODB_TABLE_NAME", "test-table")
    monkeypatch.setenv("S3_BUCKET_NAME", "test-bucket")

    fake_table = MagicMock()
    fake_ddb = MagicMock()
    fake_ddb.Table.return_value = fake_table
    fake_s3 = MagicMock()

    import boto3

    monkeypatch.setattr(boto3, "resource", lambda *_a, **_kw: fake_ddb)
    monkeypatch.setattr(boto3, "client", lambda *_a, **_kw: fake_s3)

    handler_path = (
        Path(__file__).resolve().parents[1]
        / "infra/aws/modules/processing/lambda_src/handler.py"
    )
    spec = importlib.util.spec_from_file_location("mock_lambda_handler", handler_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    payload = build_telemetry_payload(sensor_index=10, seq_id=20, seed=20261201)
    event = {
        "Records": [
            {
                "eventSource": "aws:kinesis",
                "kinesis": {"data": base64.b64encode(json.dumps(payload).encode()).decode()},
            },
            {
                "eventSource": "aws:sqs",
                "body": json.dumps(payload),
            },
        ]
    }
    res = mod.handler(event, None)
    assert res == {"processed": 1, "alerts_archived": 1}
    fake_table.put_item.assert_called_once()
    fake_s3.put_object.assert_called_once()
