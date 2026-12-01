data "aws_iot_endpoint" "data" {
  endpoint_type = "iot:Data-ATS"
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

resource "aws_iot_thing" "sensor" {
  count = var.sensor_count
  name  = format("sensor-%03d", count.index + 1)

  attributes = {
    fleet     = var.project_prefix
    wave      = count.index < 50 ? "wave-1" : "wave-2"
    dataClass = "synthetic"
  }
}

resource "aws_iot_certificate" "fleet" {
  active = true
}

resource "aws_iot_policy" "fleet" {
  name = "${var.project_prefix}-sensor-policy"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["iot:Connect"]
        Resource = "arn:aws:iot:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:client/sensor-*"
      },
      {
        Effect   = "Allow"
        Action   = ["iot:Publish"]
        Resource = "arn:aws:iot:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:topic/factory/telemetry/*"
      }
    ]
  })
}

resource "aws_iot_policy_attachment" "fleet" {
  policy = aws_iot_policy.fleet.name
  target = aws_iot_certificate.fleet.arn
}

resource "aws_iot_thing_principal_attachment" "sensor" {
  count     = var.sensor_count
  thing     = aws_iot_thing.sensor[count.index].name
  principal = aws_iot_certificate.fleet.arn
}

resource "aws_iam_role" "iot_rules" {
  name = "${var.project_prefix}-iot-rules-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "iot.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "iot_rules" {
  name = "${var.project_prefix}-iot-rules-policy"
  role = aws_iam_role.iot_rules.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      var.enable_kinesis ? [{
        Effect   = "Allow"
        Action   = ["kinesis:PutRecord", "kinesis:PutRecords"]
        Resource = var.kinesis_stream_arn
      }] : [],
      [{
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = [var.sqs_queue_arn, var.telemetry_sqs_queue_arn]
      }]
    )
  })
}

resource "aws_iot_topic_rule" "telemetry_to_kinesis" {
  count       = var.enable_kinesis ? 1 : 0
  name        = "${replace(var.project_prefix, "-", "_")}_telemetry_to_kinesis"
  description = "Forward all synthetic sensor telemetry to Kinesis Data Streams"
  enabled     = true
  sql         = "SELECT * FROM 'factory/telemetry/+'"
  sql_version = "2016-03-23"

  kinesis {
    role_arn      = aws_iam_role.iot_rules.arn
    stream_name   = var.kinesis_stream_name
    partition_key = "$${sensor_id}"
  }
}

resource "aws_iot_topic_rule" "telemetry_to_sqs" {
  count       = var.enable_kinesis ? 0 : 1
  name        = "${replace(var.project_prefix, "-", "_")}_telemetry_to_sqs"
  description = "Forward all synthetic sensor telemetry to SQS telemetry queue"
  enabled     = true
  sql         = "SELECT * FROM 'factory/telemetry/+'"
  sql_version = "2016-03-23"

  sqs {
    role_arn   = aws_iam_role.iot_rules.arn
    queue_url  = var.telemetry_sqs_queue_url
    use_base64 = false
  }
}

resource "aws_iot_topic_rule" "alerts_to_sqs" {
  name        = "${replace(var.project_prefix, "-", "_")}_alerts_to_sqs"
  description = "Route high-temperature or high-vibration sensor anomalies to SQS"
  enabled     = true
  sql         = "SELECT * FROM 'factory/telemetry/+' WHERE temperature_c > 80 OR vibration_mm_s > 7.5"
  sql_version = "2016-03-23"

  sqs {
    role_arn   = aws_iam_role.iot_rules.arn
    queue_url  = var.sqs_queue_url
    use_base64 = false
  }
}
