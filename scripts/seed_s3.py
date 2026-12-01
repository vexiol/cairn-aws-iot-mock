"""Deterministic synthetic seed script for S3 (firmware manifests, configs, exports)."""

from __future__ import annotations

import hashlib
import json
import os

import boto3


def build_synthetic_s3_objects() -> dict[str, bytes]:
    objects: dict[str, bytes] = {}

    for version in ("v2.4.0", "v2.4.1"):
        manifest = {
            "firmware_version": version,
            "synthetic": True,
            "checksum_alg": "sha256",
            "build_date": "2026-12-01",
            "image_bytes": 1048576,
        }
        objects[f"firmware/{version}/manifest.json"] = json.dumps(
            manifest, sort_keys=True, indent=2
        ).encode("utf-8")

    for plant in ("plant-guj-01", "plant-guj-02", "plant-mh-01", "plant-mh-02"):
        cfg = {
            "plant_id": plant,
            "telemetry_interval_seconds": 5,
            "alert_thresholds": {"temperature_c": 80.0, "vibration_mm_s": 7.5},
            "synthetic": True,
        }
        objects[f"configs/{plant}.json"] = json.dumps(cfg, sort_keys=True, indent=2).encode("utf-8")

    csv_lines = ["sensor_id,plant_id,baseline_temp_c,baseline_vibration_mm_s"]
    plants = ("plant-guj-01", "plant-guj-02", "plant-mh-01", "plant-mh-02")
    for i in range(1, 101):
        csv_lines.append(f"sensor-{i:03d},{plants[(i - 1) % 4]},{52.0 + (i % 10)},{2.4 + (i % 5) * 0.3:.1f}")
    objects["exports/baseline-calibration-2026-12-01.csv"] = ("\n".join(csv_lines) + "\n").encode("utf-8")

    return objects


def seed_s3() -> dict[str, object]:
    bucket = os.environ["S3_BUCKET_NAME"]
    region = os.environ.get("AWS_REGION", "eu-west-2")
    s3 = boto3.client("s3", region_name=region)

    objects = build_synthetic_s3_objects()
    manifest: dict[str, str] = {}
    for key, body in sorted(objects.items()):
        content_type = "application/json" if key.endswith(".json") else "text/csv"
        s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type)
        manifest[key] = hashlib.sha256(body).hexdigest()

    result = {"bucket": bucket, "object_count": len(manifest), "sha256_manifest": manifest}
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    seed_s3()
