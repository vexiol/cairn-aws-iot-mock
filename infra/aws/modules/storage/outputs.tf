output "dynamodb_table_name" {
  value = aws_dynamodb_table.telemetry.name
}

output "dynamodb_table_arn" {
  value = aws_dynamodb_table.telemetry.arn
}

output "s3_bucket_name" {
  value = aws_s3_bucket.artifacts.bucket
}

output "s3_bucket_arn" {
  value = aws_s3_bucket.artifacts.arn
}

output "rds_endpoint" {
  value = aws_db_instance.metadata.address
}

output "rds_port" {
  value = aws_db_instance.metadata.port
}
