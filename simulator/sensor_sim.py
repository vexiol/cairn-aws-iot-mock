"""100-sensor deterministic mTLS MQTT telemetry simulator.

Publishes deterministic synthetic industrial IoT JSON telemetry for sensors
``sensor-001`` through ``sensor-100`` over MQTT with mutual TLS (port 8883).
The broker hostname is DNS-configurable (``IOT_BROKER_HOST``) and sensors can
be split into ``wave1`` (1..50) and ``wave2`` (51..100) for Week 3 cutover.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import ssl
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import paho.mqtt.client as mqtt

from simulator.config import SimulatorConfig

_BASE_EPOCH = datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC)
_PLANTS = ("plant-guj-01", "plant-guj-02", "plant-mh-01", "plant-mh-02")


def build_telemetry_payload(
    *,
    sensor_index: int,
    seq_id: int,
    seed: int,
    timestamp_utc: datetime | None = None,
) -> dict[str, Any]:
    """Generate one 100% deterministic synthetic telemetry message."""

    rng = random.Random(f"{seed}:{sensor_index}:{seq_id}")
    sensor_id = f"sensor-{sensor_index:03d}"
    plant_id = _PLANTS[(sensor_index - 1) % len(_PLANTS)]

    # Inject a deterministic anomaly every 20th sequence on every 10th sensor
    # so the IoT Core -> SQS -> Lambda -> S3 alert rule is always exercised.
    is_anomaly = (seq_id % 20 == 0) and (sensor_index % 10 == 0)
    if is_anomaly:
        temperature_c = round(rng.uniform(84.0, 96.0), 2)
        vibration_mm_s = round(rng.uniform(7.8, 10.5), 2)
        status = "alert"
    else:
        temperature_c = round(rng.uniform(42.0, 74.0), 2)
        vibration_mm_s = round(rng.uniform(1.2, 5.8), 2)
        status = "ok"

    ts = timestamp_utc or (_BASE_EPOCH + timedelta(seconds=seq_id * 5 + sensor_index))
    body: dict[str, Any] = {
        "sensor_id": sensor_id,
        "plant_id": plant_id,
        "wave": "wave-1" if sensor_index <= 50 else "wave-2",
        "seq_id": seq_id,
        "timestamp_utc": ts.isoformat(),
        "temperature_c": temperature_c,
        "vibration_mm_s": vibration_mm_s,
        "pressure_bar": round(rng.uniform(4.5, 9.2), 2),
        "rpm": rng.randint(1150, 2950),
        "status": status,
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    body["payload_sha256"] = hashlib.sha256(canonical).hexdigest()
    return body


def publish_batch(
    config: SimulatorConfig,
    *,
    start_seq: int,
    messages_per_sensor: int,
    interval_seconds: float,
    dry_run: bool = False,
) -> int:
    """Publish ``messages_per_sensor`` telemetry messages for every sensor in ``config.wave``."""

    indices = list(config.sensor_indices())
    total = 0

    if dry_run:
        for seq_id in range(start_seq, start_seq + messages_per_sensor):
            for idx in indices:
                payload = build_telemetry_payload(
                    sensor_index=idx, seq_id=seq_id, seed=config.seed
                )
                total += 1
                if total <= 3:
                    print(f"[dry-run] {config.topic_prefix}/{payload['sensor_id']} -> {json.dumps(payload)}")
        print(f"[dry-run] generated {total} deterministic messages across {len(indices)} sensors (wave={config.wave})")
        return total

    if not config.broker_host:
        raise ValueError("IOT_BROKER_HOST is required when not running with --dry-run")

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sensor-sim-{config.wave}-{int(time.time())}",
        protocol=mqtt.MQTTv311,
    )
    client.tls_set(
        ca_certs=config.ca_cert_path,
        certfile=config.client_cert_path,
        keyfile=config.client_key_path,
        tls_version=ssl.PROTOCOL_TLS_CLIENT,
    )
    client.connect(config.broker_host, config.broker_port, keepalive=60)
    client.loop_start()

    try:
        for seq_id in range(start_seq, start_seq + messages_per_sensor):
            for idx in indices:
                payload = build_telemetry_payload(
                    sensor_index=idx,
                    seq_id=seq_id,
                    seed=config.seed,
                    timestamp_utc=datetime.now(UTC),
                )
                topic = f"{config.topic_prefix}/{payload['sensor_id']}"
                info = client.publish(topic, json.dumps(payload), qos=1)
                info.wait_for_publish(timeout=10)
                total += 1
            if interval_seconds > 0 and seq_id < start_seq + messages_per_sensor - 1:
                time.sleep(interval_seconds)
    finally:
        client.loop_stop()
        client.disconnect()

    print(
        f"Published {total} messages to {config.broker_host}:{config.broker_port} "
        f"(wave={config.wave}, sensors={len(indices)}, seq={start_seq}..{start_seq + messages_per_sensor - 1})"
    )
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Dezoko synthetic 100-sensor mTLS MQTT simulator")
    parser.add_argument("--wave", choices=["all", "wave1", "wave2"], default=None)
    parser.add_argument("--start-seq", type=int, default=1)
    parser.add_argument("--messages-per-sensor", type=int, default=5)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    config = SimulatorConfig.from_env(wave_override=args.wave)
    publish_batch(
        config,
        start_seq=args.start_seq,
        messages_per_sensor=args.messages_per_sensor,
        interval_seconds=args.interval,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
