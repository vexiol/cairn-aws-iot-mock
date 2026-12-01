output "kinesis_stream_name" {
  value = var.enable_kinesis ? aws_kinesis_stream.telemetry[0].name : null
}

output "kinesis_stream_arn" {
  value = var.enable_kinesis ? aws_kinesis_stream.telemetry[0].arn : null
}

output "telemetry_sqs_queue_url" {
  value = aws_sqs_queue.telemetry.url
}

output "telemetry_sqs_queue_arn" {
  value = aws_sqs_queue.telemetry.arn
}

output "sqs_queue_url" {
  value = aws_sqs_queue.alerts.url
}

output "sqs_queue_arn" {
  value = aws_sqs_queue.alerts.arn
}
