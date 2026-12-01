variable "project_prefix" {
  type = string
}

variable "sensor_count" {
  type = number
}

variable "enable_kinesis" {
  type    = bool
  default = true
}

variable "kinesis_stream_name" {
  type    = string
  default = null
}

variable "kinesis_stream_arn" {
  type    = string
  default = null
}

variable "telemetry_sqs_queue_url" {
  type = string
}

variable "telemetry_sqs_queue_arn" {
  type = string
}

variable "sqs_queue_url" {
  type = string
}

variable "sqs_queue_arn" {
  type = string
}
