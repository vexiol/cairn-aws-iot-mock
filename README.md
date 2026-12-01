# cairn-aws-iot-mock

Synthetic industrial IoT AWS estate, 100-sensor mTLS MQTT simulator, Google Cloud target Terraform stack, AWS-to-GCP backfill/cutover/reconciliation tooling, and CAIRN Assess & Design evidence pack for Dezoko's 3-week CAIRN proof.

Licensed under **Apache-2.0** (see [LICENSE](LICENSE)). All data is 100% deterministic and synthetic; zero credentials, account IDs, or customer data are committed.

---

## Architecture (AWS Source -> Google Cloud Target)

| Layer | AWS Source ([infra/aws/](infra/aws/)) | Google Cloud Target ([infra/gcp/](infra/gcp/)) | CAIRN Mapping (`2026.11.2`) |
| --- | --- | --- | --- |
| **Devices** | 100 virtual sensors (`sensor-001`..`sensor-100`) over mTLS MQTT (`8883`) | Same 100 sensors, re-pointed in 2 waves (`50` + `50`) by DNS | — |
| **Broker** | AWS IoT Core (100 Things, fleet mTLS cert/policy, 2 Topic Rules) | Managed MQTT broker (HiveMQ / EMQX Cloud) -> native Pub/Sub *(see [Cutover Architecture](docs/sensor-cutover-architecture.md))* | `UNRESOLVED` (real CAIRN gap documented) |
| **Streams / Queues** | Kinesis Data Streams (`enable_kinesis` toggle) + SQS (`telemetry`, `alerts`, `alerts-dlq`) | Cloud Pub/Sub (`telemetry`, `alerts`, `alerts-dlq` + subscriptions) | `RESOLVED` (`sqs -> pubsub`) |
| **Processing** | AWS Lambda (Python 3.12) | Cloud Run Function (2nd gen, Python 3.12, Pub/Sub triggered) | `RESOLVED` (`lambda -> cloud-functions`) |
| **Device Store** | Amazon DynamoDB (`PAY_PER_REQUEST`, PK `sensor_id`, SK `seq_id`) | Cloud Bigtable (1-node HDD, table `device-telemetry`) | `RESOLVED` (`dynamodb -> bigtable`) |
| **Relational DB** | Amazon RDS PostgreSQL 16 (`db.t3.micro`) | Cloud SQL for PostgreSQL 16 (`db-f1-micro`, Enterprise) | `RESOLVED` (`rds -> cloud-sql`) |
| **Object Storage** | Amazon S3 (`force_destroy = true`, AES256) | Cloud Storage (`uniform_bucket_level_access`, `force_destroy = true`) | `RESOLVED` (`s3 -> cloud-storage`) |
| **Status API** | Amazon EC2 (`t3.micro`, port 8080 `/health`, `/devices`, `/devices/{id}`) | Compute Engine / Cloud Run | `RESOLVED` (`ec2 -> compute-engine`) |

---

## Repository Contents

- **`infra/aws/`** — Modular AWS Terraform stack (`network`, `iot`, `streaming`, `processing`, `storage`, `api`; zero NAT Gateways, zero Elastic IPs, clean `terraform destroy`).
- **`infra/gcp/`** — Google Cloud target Terraform stack in `europe-west2` (Pub/Sub, Cloud Run Function 2nd gen, Cloud Bigtable, Cloud SQL PostgreSQL 16, Cloud Storage).
- **`simulator/`** — 100-sensor deterministic mTLS MQTT simulator (`sensor_sim.py`, `config.py`) supporting `all`, `wave1` (`1..50`), and `wave2` (`51..100`).
- **`scripts/`**:
  - `seed_rds.py` & `seed_s3.py` — Deterministic synthetic seeders with SHA-256 digests.
  - `verify_e2e.py` — Live AWS end-to-end pipeline verification.
  - `run_cairn_assess_design.py` — Runs CAIRN Design (`event-driven`, mapping release `2026.11.2`) against live `terraform show -json` state.
  - `backfill_aws_to_gcp.py` — Idempotent backfill (DynamoDB -> Bigtable, RDS -> Cloud SQL, S3 -> Cloud Storage).
  - `cutover_waves.py` — Two-wave sensor cutover controller (`--mode mqtt` and `--mode pubsub`).
  - `reconcile_aws_gcp.py` — Exact row/object count + SHA-256 parity check across all 5 stores.
- **`docs/`**:
  - [sensor-cutover-architecture.md](docs/sensor-cutover-architecture.md) — How the 100 sensors move from AWS IoT Core MQTT to GCP Pub/Sub, including what sits in between.
  - [aws-teardown-checklist.md](docs/aws-teardown-checklist.md) — `terraform destroy` + AWS CLI orphaned-resource audit for \$0 bill proof.
- **`evidence/`** — Sanitized machine-readable outputs from the Dec 1, 2026 live proof:
  - [cairn-assess-design-output.json](evidence/cairn-assess-design-output.json) — Live CAIRN Assess & Design comparison (`110` Terraform resources == `110` CAIRN canonical resources, `8` resolved, `102` `aws:iot-core` flagged `UNRESOLVED`).
  - [reconciliation-report.json](evidence/reconciliation-report.json) — **5/5 `PASS`** AWS vs. GCP row/object counts and identical SHA-256 checksums.

---

## Quickstart

### 1. Local Offline Tests & Lint
```bash
uv sync --dev
uv run pytest -q
uv run ruff check simulator scripts tests
uv run python -m simulator.sensor_sim --dry-run --messages-per-sensor 1
```

### 2. Provision AWS Source Estate & Verify End-to-End
Copy `.env.example` -> `.env` and `infra/aws/terraform.tfvars.example` -> `infra/aws/terraform.tfvars` (both gitignored):
```bash
terraform -chdir=infra/aws init
terraform -chdir=infra/aws plan
terraform -chdir=infra/aws apply

# Export fleet mTLS certs locally (gitignored)
mkdir -p certs
terraform -chdir=infra/aws output -raw iot_certificate_pem > certs/fleet-cert.pem
terraform -chdir=infra/aws output -raw iot_private_key > certs/fleet-private.key
chmod 600 certs/fleet-private.key
curl -sSf https://www.amazontrust.com/repository/AmazonRootCA1.pem -o certs/AmazonRootCA1.pem

# Seed RDS & S3, then verify live E2E flow
uv run python -m scripts.seed_rds
uv run python -m scripts.seed_s3
uv run python -m scripts.verify_e2e
```

### 3. Run CAIRN Assess & Design Against Live Terraform State
```bash
mkdir -p cairn-outputs
terraform -chdir=infra/aws show -json > cairn-outputs/tf-state.json
uv --directory ../cairn run python ../cairn-aws-iot-mock/scripts/run_cairn_assess_design.py \
  --tf-state-json ../cairn-aws-iot-mock/cairn-outputs/tf-state.json
```

### 4. Provision GCP Target, Backfill, Reconcile & Cut Over
Copy `infra/gcp/terraform.tfvars.example` -> `infra/gcp/terraform.tfvars` (gitignored):
```bash
terraform -chdir=infra/gcp init
terraform -chdir=infra/gcp plan
terraform -chdir=infra/gcp apply

# Backfill DynamoDB -> Bigtable, RDS -> Cloud SQL, S3 -> Cloud Storage
uv run python -m scripts.backfill_aws_to_gcp

# Verify 5/5 exact counts & SHA-256 checksums
uv run python -m scripts.reconcile_aws_gcp

# Two-wave sensor cutover (see docs/sensor-cutover-architecture.md)
uv run python -m scripts.cutover_waves --stage wave1_gcp --mode mqtt
uv run python -m scripts.cutover_waves --stage wave2_gcp_complete --mode mqtt
```

### 5. Decommission AWS (Zero-Bill Proof)
Follow [docs/aws-teardown-checklist.md](docs/aws-teardown-checklist.md) to run `terraform -chdir=infra/aws destroy` and verify zero orphaned resources.
