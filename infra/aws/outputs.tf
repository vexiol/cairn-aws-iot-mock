output "iot_endpoint" {
  description = "AWS IoT Core ATS data endpoint for mTLS MQTT publishing."
  value       = module.iot.iot_endpoint
}

output "iot_thing_count" {
  value = module.iot.thing_count
}

output "iot_certificate_pem" {
  description = "Fleet client certificate PEM (write to ./certs/fleet-cert.pem; never commit)."
  value       = module.iot.certificate_pem
  sensitive   = true
}

output "iot_private_key" {
  description = "Fleet client private key PEM (write to ./certs/fleet-private.key; never commit)."
  value       = module.iot.private_key
  sensitive   = true
}

output "kinesis_stream_name" {
  value = module.streaming.kinesis_stream_name
}

output "sqs_queue_url" {
  value = module.streaming.sqs_queue_url
}

output "lambda_function_name" {
  value = module.processing.lambda_function_name
}

output "dynamodb_table_name" {
  value = module.storage.dynamodb_table_name
}

output "s3_bucket_name" {
  value = module.storage.s3_bucket_name
}

output "rds_endpoint" {
  value = module.storage.rds_endpoint
}

output "rds_port" {
  value = module.storage.rds_port
}

output "api_base_url" {
  value = module.api.api_base_url
}
