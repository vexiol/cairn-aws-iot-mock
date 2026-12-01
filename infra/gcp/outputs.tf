output "pubsub_telemetry_topic" {
  value = google_pubsub_topic.telemetry.id
}

output "pubsub_alerts_topic" {
  value = google_pubsub_topic.alerts.id
}

output "gcs_bucket_name" {
  value = google_storage_bucket.artifacts.name
}

output "bigtable_instance_id" {
  value = var.enable_bigtable ? google_bigtable_instance.telemetry[0].name : null
}

output "bigtable_table_id" {
  value = var.enable_bigtable ? google_bigtable_table.device_telemetry[0].name : null
}

output "cloudsql_public_ip" {
  value = google_sql_database_instance.metadata.public_ip_address
}

output "cloudsql_connection_name" {
  value = google_sql_database_instance.metadata.connection_name
}

output "cloud_function_uri" {
  value = google_cloudfunctions2_function.processor.service_config[0].uri
}
