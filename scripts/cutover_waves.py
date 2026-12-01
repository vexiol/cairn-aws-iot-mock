"""Two-wave DNS sensor cutover controller (AWS IoT Core -> HiveMQ/EMQX Cloud / GCP Pub/Sub).

Splits the 100-sensor fleet into:
  - wave1: sensor-001..sensor-050 (first 50% cutover)
  - wave2: sensor-051..sensor-100 (final 50% cutover; AWS receives 0 traffic after wave2)
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from simulator.config import SimulatorConfig
from simulator.sensor_sim import build_telemetry_payload, publish_batch


@dataclass(frozen=True, slots=True)
class CutoverPlan:
    stage: str
    wave1_broker: str
    wave2_broker: str
    wave1_sensors: str
    wave2_sensors: str
    generated_at_utc: str


def build_cutover_plan(stage: str, *, aws_broker: str, gcp_broker: str) -> CutoverPlan:
    if stage == "pre_cutover":
        w1, w2 = aws_broker, aws_broker
    elif stage == "wave1_gcp":
        w1, w2 = gcp_broker, aws_broker
    elif stage == "wave2_gcp_complete":
        w1, w2 = gcp_broker, gcp_broker
    else:
        raise ValueError(f"Unsupported cutover stage: {stage!r}")
    return CutoverPlan(
        stage=stage,
        wave1_broker=w1,
        wave2_broker=w2,
        wave1_sensors="sensor-001..sensor-050",
        wave2_sensors="sensor-051..sensor-100",
        generated_at_utc=datetime.now(UTC).isoformat(),
    )


def publish_to_pubsub(
    *,
    project_id: str,
    topic_name: str,
    wave: str,
    start_seq: int,
    messages_per_sensor: int,
    seed: int,
    dry_run: bool = False,
) -> int:
    """Publish wave telemetry directly to GCP Pub/Sub (for HiveMQ/EMQX bridge verification)."""

    cfg = SimulatorConfig.from_env(wave_override=wave)
    indices = list(cfg.sensor_indices())
    total = 0

    if dry_run:
        for seq_id in range(start_seq, start_seq + messages_per_sensor):
            for idx in indices:
                _ = build_telemetry_payload(sensor_index=idx, seq_id=seq_id, seed=seed)
                total += 1
        print(f"[dry-run] would publish {total} messages to pubsub://{project_id}/{topic_name} (wave={wave})")
        return total

    from google.cloud import pubsub_v1

    publisher = pubsub_v1.PublisherClient()
    topic_path = publisher.topic_path(project_id, topic_name)
    futures = []
    for seq_id in range(start_seq, start_seq + messages_per_sensor):
        for idx in indices:
            payload = build_telemetry_payload(
                sensor_index=idx, seq_id=seq_id, seed=seed, timestamp_utc=datetime.now(UTC)
            )
            futures.append(publisher.publish(topic_path, json.dumps(payload).encode("utf-8")))
            total += 1
    for fut in futures:
        fut.result(timeout=15)
    print(f"Published {total} messages to {topic_path} (wave={wave})")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Two-wave DNS cutover controller for 100 virtual sensors")
    parser.add_argument(
        "--stage",
        choices=["pre_cutover", "wave1_gcp", "wave2_gcp_complete"],
        required=True,
    )
    parser.add_argument("--start-seq", type=int, default=21)
    parser.add_argument("--messages-per-sensor", type=int, default=2)
    parser.add_argument("--mode", choices=["mqtt", "pubsub"], default="mqtt")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    aws_broker = os.environ.get("AWS_IOT_BROKER_HOST", os.environ.get("IOT_BROKER_HOST", "aws-iot.example.internal"))
    gcp_broker = os.environ.get("GCP_MQTT_BROKER_HOST", "hivemq-gcp.example.internal")

    plan = build_cutover_plan(args.stage, aws_broker=aws_broker, gcp_broker=gcp_broker)
    print(json.dumps({"cutover_plan": asdict(plan)}, indent=2))

    if args.mode == "pubsub":
        project_id = os.environ.get("GCP_PROJECT_ID", "local-dry-run")
        topic_name = os.environ.get("GCP_PUBSUB_TELEMETRY_TOPIC", "dezoko-iot-mock-telemetry")
        seed = int(os.environ.get("IOT_SIM_SEED", "20261201"))
        if args.stage in {"wave1_gcp", "wave2_gcp_complete"}:
            publish_to_pubsub(
                project_id=project_id,
                topic_name=topic_name,
                wave="wave1",
                start_seq=args.start_seq,
                messages_per_sensor=args.messages_per_sensor,
                seed=seed,
                dry_run=args.dry_run,
            )
        if args.stage == "wave2_gcp_complete":
            publish_to_pubsub(
                project_id=project_id,
                topic_name=topic_name,
                wave="wave2",
                start_seq=args.start_seq,
                messages_per_sensor=args.messages_per_sensor,
                seed=seed,
                dry_run=args.dry_run,
            )
        return

    for wave, broker in (("wave1", plan.wave1_broker), ("wave2", plan.wave2_broker)):
        os.environ["IOT_BROKER_HOST"] = broker
        cfg = SimulatorConfig.from_env(wave_override=wave)
        publish_batch(
            cfg,
            start_seq=args.start_seq,
            messages_per_sensor=args.messages_per_sensor,
            interval_seconds=0.1,
            dry_run=args.dry_run,
        )


if __name__ == "__main__":
    main()
