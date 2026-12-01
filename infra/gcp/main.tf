resource "random_id" "suffix" {
  byte_length = 4
}

# --- Enable required GCP APIs ---
locals {
  required_apis = toset([
    "pubsub.googleapis.com",
    "storage.googleapis.com",
    "sqladmin.googleapis.com",
    "bigtable.googleapis.com",
    "bigtableadmin.googleapis.com",
    "cloudfunctions.googleapis.com",
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "eventarc.googleapis.com",
  ])
}

resource "google_project_service" "apis" {
  for_each           = local.required_apis
  service            = each.value
  disable_on_destroy = false
}

# --- Pub/Sub (Target for AWS Kinesis + SQS; HiveMQ/EMQX Cloud native Pub/Sub target) ---
resource "google_pubsub_topic" "telemetry" {
  name       = "${var.project_prefix}-telemetry"
  depends_on = [google_project_service.apis]
}

resource "google_pubsub_topic" "alerts" {
  name       = "${var.project_prefix}-alerts"
  depends_on = [google_project_service.apis]
}

resource "google_pubsub_topic" "alerts_dlq" {
  name       = "${var.project_prefix}-alerts-dlq"
  depends_on = [google_project_service.apis]
}

resource "google_pubsub_subscription" "telemetry_sub" {
  name  = "${var.project_prefix}-telemetry-sub"
  topic = google_pubsub_topic.telemetry.name
}

resource "google_pubsub_subscription" "alerts_sub" {
  name  = "${var.project_prefix}-alerts-sub"
  topic = google_pubsub_topic.alerts.name

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.alerts_dlq.id
    max_delivery_attempts = 5
  }
}

# --- Cloud Storage (Target for AWS S3) ---
resource "google_storage_bucket" "artifacts" {
  name                        = "${var.project_prefix}-artifacts-${random_id.suffix.hex}"
  location                    = var.gcp_region
  uniform_bucket_level_access = true
  force_destroy               = true
  depends_on                  = [google_project_service.apis]
}

resource "google_storage_bucket" "function_source" {
  name                        = "${var.project_prefix}-fn-src-${random_id.suffix.hex}"
  location                    = var.gcp_region
  uniform_bucket_level_access = true
  force_destroy               = true
  depends_on                  = [google_project_service.apis]
}

# --- Cloud Bigtable (Target for AWS DynamoDB; single-node HDD for minimal proof cost) ---
resource "google_bigtable_instance" "telemetry" {
  count               = var.enable_bigtable ? 1 : 0
  name                = "${var.project_prefix}-bt"
  deletion_protection = false

  cluster {
    cluster_id   = "${var.project_prefix}-bt-c1"
    zone         = var.gcp_zone
    num_nodes    = 1
    storage_type = "HDD"
  }

  depends_on = [google_project_service.apis]
}

resource "google_bigtable_table" "device_telemetry" {
  count         = var.enable_bigtable ? 1 : 0
  name          = "device-telemetry"
  instance_name = google_bigtable_instance.telemetry[0].name

  column_family {
    family = "telemetry"
  }
}

# --- Cloud SQL for PostgreSQL 16 (Target for AWS RDS PostgreSQL; db-f1-micro) ---
resource "google_sql_database_instance" "metadata" {
  name                = "${var.project_prefix}-pg-${random_id.suffix.hex}"
  database_version    = "POSTGRES_16"
  region              = var.gcp_region
  deletion_protection = false

  settings {
    edition           = "ENTERPRISE"
    tier              = "db-f1-micro"
    availability_type = "ZONAL"
    disk_size         = 10
    disk_type         = "PD_HDD"

    backup_configuration {
      enabled = false
    }

    ip_configuration {
      ipv4_enabled = true
      authorized_networks {
        name  = "operator"
        value = var.allowed_cidr
      }
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_sql_database" "metadata" {
  name     = var.db_name
  instance = google_sql_database_instance.metadata.name
}

resource "google_sql_user" "admin" {
  name     = var.db_username
  instance = google_sql_database_instance.metadata.name
  password = var.db_master_password
}

# --- Service Account for Cloud Run Function ---
resource "google_service_account" "processor" {
  account_id   = "${var.project_prefix}-proc"
  display_name = "Dezoko Mock IoT Telemetry Processor"
}

resource "google_project_iam_member" "processor_bt" {
  project = var.gcp_project_id
  role    = "roles/bigtable.user"
  member  = "serviceAccount:${google_service_account.processor.email}"
}

resource "google_project_iam_member" "processor_eventarc" {
  project = var.gcp_project_id
  role    = "roles/eventarc.eventReceiver"
  member  = "serviceAccount:${google_service_account.processor.email}"
}

resource "google_project_iam_member" "processor_run_invoker" {
  project = var.gcp_project_id
  role    = "roles/run.invoker"
  member  = "serviceAccount:${google_service_account.processor.email}"
}

resource "google_storage_bucket_iam_member" "processor_gcs" {
  bucket = google_storage_bucket.artifacts.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.processor.email}"
}

# --- Cloud Run Function (2nd gen, target for AWS Lambda) ---
data "archive_file" "function_zip" {
  type        = "zip"
  source_dir  = "${path.module}/function_src"
  output_path = "${path.module}/function_build.zip"
}

resource "google_storage_bucket_object" "function_zip" {
  name   = "function-${data.archive_file.function_zip.output_md5}.zip"
  bucket = google_storage_bucket.function_source.name
  source = data.archive_file.function_zip.output_path
}

resource "google_cloudfunctions2_function" "processor" {
  name     = "${var.project_prefix}-telemetry-processor"
  location = var.gcp_region

  build_config {
    runtime     = "python312"
    entry_point = "handle_pubsub"
    source {
      storage_source {
        bucket = google_storage_bucket.function_source.name
        object = google_storage_bucket_object.function_zip.name
      }
    }
  }

  service_config {
    max_instance_count    = 2
    available_memory      = "256M"
    timeout_seconds       = 60
    service_account_email = google_service_account.processor.email
    environment_variables = {
      GCP_PROJECT_ID       = var.gcp_project_id
      BIGTABLE_INSTANCE_ID = var.enable_bigtable ? google_bigtable_instance.telemetry[0].name : ""
      BIGTABLE_TABLE_ID    = "device-telemetry"
      GCS_BUCKET_NAME      = google_storage_bucket.artifacts.name
    }
  }

  event_trigger {
    trigger_region        = var.gcp_region
    event_type            = "google.cloud.pubsub.topic.v1.messagePublished"
    pubsub_topic          = google_pubsub_topic.telemetry.id
    retry_policy          = "RETRY_POLICY_DO_NOT_RETRY"
    service_account_email = google_service_account.processor.email
  }

  depends_on = [
    google_project_service.apis,
    google_project_iam_member.processor_bt,
    google_project_iam_member.processor_eventarc,
    google_project_iam_member.processor_run_invoker,
    google_storage_bucket_iam_member.processor_gcs,
  ]
}
