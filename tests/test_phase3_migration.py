"""Offline unit tests for Phase 3 cutover waves, backfill normalization, and SHA-256 reconciliation."""

from __future__ import annotations

from decimal import Decimal

from scripts.backfill_aws_to_gcp import normalize_ddb_item
from scripts.cutover_waves import build_cutover_plan
from scripts.reconcile_aws_gcp import compare_store


def test_two_wave_cutover_plan_transitions_cleanly() -> None:
    pre = build_cutover_plan("pre_cutover", aws_broker="aws.local", gcp_broker="gcp.local")
    assert pre.wave1_broker == "aws.local" and pre.wave2_broker == "aws.local"

    w1 = build_cutover_plan("wave1_gcp", aws_broker="aws.local", gcp_broker="gcp.local")
    assert w1.wave1_broker == "gcp.local" and w1.wave2_broker == "aws.local"

    w2 = build_cutover_plan("wave2_gcp_complete", aws_broker="aws.local", gcp_broker="gcp.local")
    assert w2.wave1_broker == "gcp.local" and w2.wave2_broker == "gcp.local"


def test_normalize_ddb_item_converts_decimals_deterministically() -> None:
    raw = {
        "sensor_id": "sensor-001",
        "plant_id": "plant-guj-01",
        "seq_id": Decimal(20),
        "timestamp_utc": "2026-12-01T00:00:00+00:00",
        "temperature_c": Decimal("62.5"),
        "vibration_mm_s": Decimal("2.1"),
        "pressure_bar": Decimal("6.0"),
        "rpm": Decimal(1800),
        "status": "ok",
        "ingested_at_utc": "2026-12-01T00:00:02+00:00",
    }
    norm = normalize_ddb_item(raw)
    assert norm["seq_id"] == "20"
    assert norm["temperature_c"] == "62.5"
    assert "ingested_at_utc" not in norm


def test_reconcile_compare_store_passes_on_identical_and_fails_on_drift() -> None:
    aws_rows = [{"sensor_id": "sensor-001", "seq_id": "1", "temperature_c": "55.2"}]
    gcp_rows = [{"sensor_id": "sensor-001", "seq_id": "1", "temperature_c": "55.2"}]
    ok = compare_store("telemetry", aws_rows, gcp_rows)
    assert ok["status"] == "PASS"
    assert ok["aws_sha256"] == ok["gcp_sha256"]

    drifted = compare_store("telemetry", aws_rows, [{"sensor_id": "sensor-001", "seq_id": "1", "temperature_c": "55.3"}])
    assert drifted["status"] == "FAIL"
    assert drifted["aws_sha256"] != drifted["gcp_sha256"]
