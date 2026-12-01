resource "aws_kinesis_stream" "telemetry" {
  count            = var.enable_kinesis ? 1 : 0
  name             = "${var.project_prefix}-telemetry-stream"
  shard_count      = 1
  retention_period = 24

  stream_mode_details {
    stream_mode = "PROVISIONED"
  }
}

resource "aws_sqs_queue" "telemetry" {
  name                       = "${var.project_prefix}-telemetry-queue"
  visibility_timeout_seconds = 60
  message_retention_seconds  = 86400
}

resource "aws_sqs_queue" "alerts_dlq" {
  name                      = "${var.project_prefix}-alerts-dlq"
  message_retention_seconds = 345600
}

resource "aws_sqs_queue" "alerts" {
  name                       = "${var.project_prefix}-alerts-queue"
  visibility_timeout_seconds = 60
  message_retention_seconds  = 86400

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.alerts_dlq.arn
    maxReceiveCount     = 3
  })
}
