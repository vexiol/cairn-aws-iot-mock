# cairn-aws-iot-mock

Synthetic industrial IoT AWS estate, 100-sensor mTLS MQTT simulator, deterministic seed/verification scripts, and CAIRN Assess & Design runner for Dezoko's 3-week CAIRN proof.

## Architecture (AWS Mock Estate — Terraform Only, Synthetic Data Only)

| Layer | AWS Resource | Cost / Teardown Guardrail |
| --- | --- | --- |
| Devices | `simulator/sensor_sim.py` (100 virtual sensors `sensor-001`..`sensor-100`, mTLS MQTT, DNS-configurable, 2 waves) | Local Python process |
| Broker | AWS IoT Core (100 Things, fleet mTLS cert/policy, 2 IoT Topic Rules) | Pay-per-message |
| Streams | Kinesis Data Streams (1 shard) + SQS Queue + DLQ | Minimal 1-shard provisioned |
| Processing | AWS Lambda (Python 3.12, 128 MB) | Free-tier / pay-per-request |
| Device Store | DynamoDB (`PAY_PER_REQUEST`, PK `sensor_id`, SK `seq_id`) | Zero idle cost |
| Relational | RDS PostgreSQL 16 (`db.t3.micro`, 20 GB gp3) | `skip_final_snapshot = true`, `deletion_protection = false` |
| Files | S3 Bucket (AES256, public access blocked) | `force_destroy = true` |
| API | EC2 (`t3.micro`, Amazon Linux 2023, port 8080 `/health`, `/devices`, `/devices/{id}`) | No NAT Gateway, no Elastic IPs |

## Quickstart

1. Copy `.env.example` -> `.env` and `infra/aws/terraform.tfvars.example` -> `infra/aws/terraform.tfvars` (both gitignored; never commit secrets or account IDs).
2. Validate and plan Terraform (always review `terraform plan` before applying):
   ```bash
   terraform -chdir=infra/aws init
   terraform -chdir=infra/aws validate
   terraform -chdir=infra/aws plan
   ```
3. After approved `terraform apply`, export the fleet mTLS certs locally to `./certs/` (gitignored) and download Amazon Root CA 1:
   ```bash
   mkdir -p certs
   terraform -chdir=infra/aws output -raw iot_certificate_pem > certs/fleet-cert.pem
   terraform -chdir=infra/aws output -raw iot_private_key > certs/fleet-private.key
   chmod 600 certs/fleet-private.key
   curl -sSf https://www.amazontrust.com/repository/AmazonRootCA1.pem -o certs/AmazonRootCA1.pem
   ```
4. Seed RDS PostgreSQL & S3 and run end-to-end verification:
   ```bash
   uv sync --dev
   uv run python -m scripts.seed_rds
   uv run python -m scripts.seed_s3
   uv run python -m scripts.verify_e2e
   ```
5. Run CAIRN Assess & Design against live Terraform state:
   ```bash
   mkdir -p cairn-outputs
   terraform -chdir=infra/aws show -json > cairn-outputs/tf-state.json
   uv --directory ../cairn run python ../cairn-aws-iot-mock/scripts/run_cairn_assess_design.py \
     --tf-state-json ../cairn-aws-iot-mock/cairn-outputs/tf-state.json
   ```
