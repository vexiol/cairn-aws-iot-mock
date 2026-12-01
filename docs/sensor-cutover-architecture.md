# Sensor Cutover Architecture: AWS IoT Core (mTLS MQTT) -> Google Cloud Pub/Sub

Customers migrating industrial IoT fleets from AWS to Google Cloud always ask the same first question:

> **"Google Cloud retired Cloud IoT Core — what sits between our MQTT devices and Google Cloud Pub/Sub, and how do we move 100+ devices without downtime or lost telemetry?"**

This document explains the exact cutover design, what sits in between, and—transparently—what was executed live in our December 1, 2026 proof vs. what is wired for production.

---

## 1. Why a Managed MQTT Broker Sits in Between

When CAIRN Design (`event-driven` pattern, mapping release `2026.11.2`) evaluated our live AWS Terraform state ([evidence/cairn-assess-design-output.json](../evidence/cairn-assess-design-output.json)), it resolved 8/8 core cloud services (`dynamodb -> bigtable`, `rds -> cloud-sql`, `s3 -> cloud-storage`, `lambda -> cloud-functions`, `sqs -> pubsub`, `ec2 -> compute-engine`) and explicitly flagged all 102 `aws:iot-core` resources (100 Things + 2 Topic Rules) as **`UNRESOLVED`**.

Because Google Cloud Pub/Sub is an HTTPS/gRPC pub/sub service (not an MQTT broker), an **MQTT-to-Pub/Sub ingress layer** sits in between:

```text
[Before — AWS]
100 Virtual Sensors (mTLS MQTT :8883)
  -> AWS IoT Core (Things + X.509 mTLS + Topic Rules)
  -> Amazon SQS (telemetry-queue / alerts-queue)
  -> AWS Lambda
  -> DynamoDB + S3 + RDS PostgreSQL

[After — Google Cloud (Production Pattern)]
Same 100 Virtual Sensors (mTLS MQTT :8883, re-pointed by DNS)
  -> Managed MQTT Broker (HiveMQ Cloud or EMQX Cloud, mTLS termination)
  -> Native Google Cloud Pub/Sub Extension
  -> Google Cloud Pub/Sub (dezoko-iot-mock-telemetry / dezoko-iot-mock-alerts)
  -> Cloud Run Function (2nd gen, Python 3.12)
  -> Cloud Bigtable + Cloud Storage + Cloud SQL (PostgreSQL 16)
```

---

## 2. Two-Wave DNS Cutover Design (Zero-Downtime Fleet Move)

Our simulator ([simulator/config.py](../simulator/config.py), [simulator/sensor_sim.py](../simulator/sensor_sim.py)) and cutover controller ([scripts/cutover_waves.py](../scripts/cutover_waves.py)) are designed for controlled, reversible DNS-based cutover:

1. **DNS-Configurable Broker Endpoint:** Devices never hardcode an AWS IoT Core endpoint; they resolve `IOT_BROKER_HOST` (e.g., `mqtt.factory.example.internal`, low TTL `60s`) over port `8883` with mutual TLS.
2. **Two Deterministic Waves:**
   - **Wave 1 (`wave1`):** `sensor-001` .. `sensor-050` (50% of fleet)
   - **Wave 2 (`wave2`):** `sensor-051` .. `sensor-100` (remaining 50% of fleet)
3. **Cutover Sequence:**
   - **Stage 0 (`pre_cutover`):** All 100 sensors publish to AWS IoT Core; GCP target stack (`infra/gcp/`) is provisioned in `europe-west2`.
   - **Stage 1 (Historical Backfill):** Run `scripts/backfill_aws_to_gcp.py` to copy DynamoDB -> Bigtable, RDS -> Cloud SQL, and S3 -> Cloud Storage idempotently (every telemetry row is keyed deterministically by `sensor_id#seq_id` so replays and overlaps are safe).
   - **Stage 2 (`wave1_gcp`):** Point Wave 1 (`sensor-001`..`sensor-050`) to the GCP broker endpoint (`GCP_MQTT_BROKER_HOST`) while Wave 2 stays on AWS. Verify Wave 1 telemetry lands cleanly in Pub/Sub -> Bigtable/GCS.
   - **Stage 3 (`wave2_gcp_complete`):** Point Wave 2 (`sensor-051`..`sensor-100`) to GCP. Verify AWS SQS/IoT Core ingress drops to **0 messages**.
   - **Stage 4 (Reconciliation):** Run `scripts/reconcile_aws_gcp.py` and confirm **5/5 `PASS`** on exact row/object counts and SHA-256 checksums ([evidence/reconciliation-report.json](../evidence/reconciliation-report.json)).
   - **Stage 5 (Decommission AWS):** Run `terraform destroy` on `infra/aws/` and execute the orphaned-resource audit ([docs/aws-teardown-checklist.md](aws-teardown-checklist.md)).

---

## 3. Exact Honesty: What Ran Live in Our Dec 1, 2026 Proof

Per CAIRN's evidence-first rule, we distinguish clearly between what executed live in our Dec 1 proof and what is ready for a production HiveMQ/EMQX Cloud tenant:

| Cutover Component | Executed Live on Dec 1, 2026? | Exact Details |
| --- | --- | --- |
| **100 sensors -> AWS IoT Core (mTLS :8883)** | **Yes (Live)** | 200 deterministic MQTT messages across `sensor-001`..`sensor-100` (`scripts/verify_e2e.py`) -> AWS IoT Core -> SQS -> Lambda -> DynamoDB (`200` rows) & S3 (`17` objects / `10` anomaly alerts). |
| **AWS -> GCP Backfill & 5/5 SHA-256 Reconciliation** | **Yes (Live)** | `scripts/backfill_aws_to_gcp.py` + `scripts/reconcile_aws_gcp.py` verified exact counts and identical SHA-256 hashes across DynamoDB/Bigtable (`200`), RDS/Cloud SQL (`4/100/200`), and S3/GCS (`17`). |
| **Two-Wave Cutover (`wave1` + `wave2`) -> GCP Pub/Sub** | **Yes (Live, direct Pub/Sub mode)** | Executed via `scripts/cutover_waves.py --stage wave2_gcp_complete --mode pubsub` (`50` Wave 1 + `50` Wave 2 messages published directly to `dezoko-iot-mock-telemetry`). |
| **Managed MQTT Broker (HiveMQ Cloud / EMQX Cloud) in between** | **Wired in code (`--mode mqtt`), not provisioned as a separate SaaS trial on Dec 1** | `scripts/cutover_waves.py --mode mqtt` already supports DNS re-pointing (`AWS_IOT_BROKER_HOST` -> `GCP_MQTT_BROKER_HOST`) over mTLS `:8883`. To run with HiveMQ Cloud or EMQX Cloud live, provision a trial cluster, enable its native Google Cloud Pub/Sub integration targeting `dezoko-iot-mock-telemetry`, export `GCP_MQTT_BROKER_HOST`, and run `--mode mqtt`. |
| **AWS Teardown & Orphan Audit** | **Yes (Live)** | `terraform destroy` destroyed all `236` AWS resources; post-destroy audit returned `[]` across EC2, EIPs, NATs, RDS, snapshots, DynamoDB, S3, Lambda, and IoT Things. |
