variable "project_prefix" {
  type = string
}

variable "enable_kinesis" {
  type    = bool
  default = true
}

variable "kinesis_stream_arn" {
  type    = string
  default = null
}

variable "telemetry_sqs_queue_arn" {
  type = string
}

variable "sqs_queue_arn" {
  type = string
}

variable "dynamodb_table_name" {
  type = string
}

variable "dynamodb_table_arn" {
  type = string
}

variable "s3_bucket_name" {
  type = string
}

variable "s3_bucket_arn" {
  type = string
}
