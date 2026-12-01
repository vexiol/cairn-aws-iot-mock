"""Run CAIRN Assess & Design against the mock AWS IoT estate and compare vs Terraform state.

Usage (from inside `cairn-aws-iot-mock/`):
  # Offline mode (from Terraform resource inventory before apply):
  uv --directory ../cairn run python ../cairn-aws-iot-mock/scripts/run_cairn_assess_design.py

  # Live Terraform state mode (after `terraform apply`):
  terraform -chdir=infra/aws show -json > cairn-outputs/tf-state.json
  uv --directory ../cairn run python ../cairn-aws-iot-mock/scripts/run_cairn_assess_design.py \
      --tf-state-json cairn-outputs/tf-state.json
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Map Terraform AWS resource types to CAIRN canonical source service identifiers.
_TF_TYPE_TO_SERVICE: dict[str, tuple[str, str]] = {
    "aws_iot_thing": ("iot-core", "iot_device"),
    "aws_iot_topic_rule": ("iot-core", "iot_rule"),
    "aws_kinesis_stream": ("kinesis", "stream"),
    "aws_sqs_queue": ("sqs", "queue"),
    "aws_lambda_function": ("lambda", "function"),
    "aws_dynamodb_table": ("dynamodb", "nosql_table"),
    "aws_db_instance": ("rds", "postgresql"),
    "aws_s3_bucket": ("s3", "object_storage"),
    "aws_instance": ("ec2", "compute_instance"),
}

# Expected estate inventory matching `infra/aws/` when running pre-apply dry-run.
_DECLARED_ESTATE_TEMPLATE: list[dict[str, str]] = [
    {"address": "module.iot.aws_iot_thing.sensor[0..99]", "type": "aws_iot_thing", "name": "sensor-fleet-100"},
    {"address": "module.iot.aws_iot_topic_rule.telemetry_to_kinesis", "type": "aws_iot_topic_rule", "name": "telemetry_to_kinesis"},
    {"address": "module.iot.aws_iot_topic_rule.alerts_to_sqs", "type": "aws_iot_topic_rule", "name": "alerts_to_sqs"},
    {"address": "module.streaming.aws_kinesis_stream.telemetry", "type": "aws_kinesis_stream", "name": "telemetry-stream"},
    {"address": "module.streaming.aws_sqs_queue.alerts", "type": "aws_sqs_queue", "name": "alerts-queue"},
    {"address": "module.processing.aws_lambda_function.processor", "type": "aws_lambda_function", "name": "telemetry-processor"},
    {"address": "module.storage.aws_dynamodb_table.telemetry", "type": "aws_dynamodb_table", "name": "device-telemetry"},
    {"address": "module.storage.aws_db_instance.metadata", "type": "aws_db_instance", "name": "postgres-metadata"},
    {"address": "module.storage.aws_s3_bucket.artifacts", "type": "aws_s3_bucket", "name": "artifacts-bucket"},
    {"address": "module.api.aws_instance.api", "type": "aws_instance", "name": "status-api-ec2"},
]


def _extract_from_tf_state(tf_state_path: Path) -> list[dict[str, str]]:
    data = json.loads(tf_state_path.read_text(encoding="utf-8"))
    root = data.get("values", {}).get("root_module", {})
    found: list[dict[str, str]] = []

    def _walk(mod: dict[str, Any]) -> None:
        for res in mod.get("resources", []):
            rtype = res.get("type", "")
            if rtype in _TF_TYPE_TO_SERVICE:
                found.append(
                    {
                        "address": str(res.get("address", "")),
                        "type": rtype,
                        "name": str(res.get("values", {}).get("name") or res.get("name", "")),
                    }
                )
        for child in mod.get("child_modules", []):
            _walk(child)

    _walk(root)
    return found


def run_cairn(tf_state_json: Path | None, out_dir: Path) -> dict[str, Any]:
    from cairn_contracts.estate import FactStatus, FactValue, Provenance, Resource
    from cairn_modules.design.patterns import load_pattern_catalogue
    from cairn_modules.design.target_model import generate_target_model
    from cairn_modules.mappings.seed import load_mapping_release

    cairn_root = Path(os.environ.get("CAIRN_REPO_PATH", "../cairn")).resolve()
    tenant_id = os.environ.get("CAIRN_TENANT_ID", "dezoko-iot-proof")
    project_id = os.environ.get("CAIRN_PROJECT_ID", "mock-aws-iot-estate")
    aws_region = os.environ.get("AWS_REGION", "eu-west-2")
    now = datetime.now(UTC)

    tf_resources = (
        _extract_from_tf_state(tf_state_json)
        if tf_state_json is not None
        else list(_DECLARED_ESTATE_TEMPLATE)
    )

    canonical_resources: list[Resource] = []
    source_label = "terraform-state" if tf_state_json else "terraform-declared"
    for idx, item in enumerate(tf_resources, start=1):
        service, resource_type = _TF_TYPE_TO_SERVICE[item["type"]]
        canonical_resources.append(
            Resource(
                resource_id=f"aws-{service}-{idx:03d}",
                tenant_id=tenant_id,
                project_id=project_id,
                provider="aws",
                account_id="aws-mock-account",
                region=aws_region,
                service=service,
                resource_type=resource_type,
                native_id=item["address"],
                name=item["name"],
                tags={"source": "terraform", "data_class": "synthetic-only"},
                facts={
                    "terraform_type": FactValue(
                        value=item["type"],
                        status=FactStatus.OBSERVED,
                        source=source_label,
                        observed_at=now,
                        ingested_at=now,
                        confidence=1.0,
                        mapping_version=None,
                        provenance_ref=item["address"],
                    )
                },
                provenance=(
                    Provenance(
                        source_system=source_label,
                        source_id=item["address"],
                        source_version="v1",
                        observed_at=now,
                        ingested_at=now,
                        parser_version="cairn-aws-iot-mock-v1",
                        ingest_run_id="ingest-mock-001",
                        raw_ref=item["address"],
                    ),
                ),
                status=FactStatus.OBSERVED,
            )
        )

    # Load CAIRN's latest published mapping release & pattern catalogue
    mapping_files = sorted((cairn_root / "mappings").glob("**/*.yaml"))
    mapping_release = load_mapping_release(mapping_files[-1])

    catalogue = load_pattern_catalogue(cairn_root / "patterns", version="2026.12.0", released_at=now)
    pattern = next(p for p in catalogue.patterns if p.id == "event-driven")

    target_model = generate_target_model(
        tenant_id=tenant_id,
        project_id=project_id,
        design_id="design-mock-aws-iot-v1",
        estate=tuple(canonical_resources),
        pattern=pattern,
        pattern_catalogue_version="2026.12.0",
        mapping_release=mapping_release,
        target_provider="gcp",
        parameters={"topic_count": 2, "max_delivery_attempts": 5},
    )

    res_by_id = {res.resource_id: res for res in canonical_resources}
    comparison = []
    for entry in target_model.resources:
        res = res_by_id[entry.resource_id]
        comparison.append(
            {
                "terraform_address": res.native_id,
                "aws_service": res.service,
                "cairn_design_status": entry.status.value,
                "gcp_target": (
                    entry.resolution.target_service if entry.resolution is not None else None
                ),
                "unresolved_reason": entry.reason,
            }
        )

    report = {
        "generated_at_utc": now.isoformat(),
        "mode": "live_tf_state" if tf_state_json else "declared_hcl",
        "terraform_resource_count": len(tf_resources),
        "cairn_canonical_resource_count": len(canonical_resources),
        "mapping_release_version": mapping_release.version,
        "pattern_id": pattern.id,
        "target_model_content_hash": target_model.content_hash,
        "resolved_count": sum(1 for c in comparison if c["cairn_design_status"] == "RESOLVED"),
        "unresolved_count": sum(1 for c in comparison if c["cairn_design_status"] == "UNRESOLVED"),
        "comparison": comparison,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "assess_design_comparison.json"
    out_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nSaved CAIRN Assess & Design comparison report to {out_file}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CAIRN Assess & Design against mock AWS IoT estate")
    parser.add_argument("--tf-state-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("cairn-outputs"))
    args = parser.parse_args()
    run_cairn(args.tf_state_json, args.out_dir)


if __name__ == "__main__":
    main()
