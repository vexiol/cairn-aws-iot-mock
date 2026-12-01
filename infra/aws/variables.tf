variable "aws_region" {
  description = "AWS region for the mock IoT estate (default eu-west-2 to align with CAIRN UK residency pack)."
  type        = string
  default     = "eu-west-2"
}

variable "project_prefix" {
  description = "Resource naming prefix."
  type        = string
  default     = "dezoko-iot-mock"
}

variable "sensor_count" {
  description = "Number of synthetic IoT Things to provision (sensor-001..sensor-NNN)."
  type        = number
  default     = 100
}

variable "db_name" {
  description = "RDS PostgreSQL database name."
  type        = string
  default     = "iot_metadata"
}

variable "db_username" {
  description = "RDS PostgreSQL master username."
  type        = string
  default     = "iot_admin"
}

variable "db_master_password" {
  description = "RDS PostgreSQL master password (supply via TF_VAR_db_master_password; never commit)."
  type        = string
  sensitive   = true
}

variable "allowed_cidr" {
  description = "Operator IP CIDR allowed to reach the EC2 API (8080) and RDS PostgreSQL (5432) for seed/verification."
  type        = string
}

variable "ec2_instance_type" {
  description = "Minimal EC2 instance type for the status API."
  type        = string
  default     = "t3.micro"
}

variable "rds_instance_class" {
  description = "Minimal RDS PostgreSQL instance class."
  type        = string
  default     = "db.t3.micro"
}

variable "enable_kinesis" {
  description = "Provision Kinesis Data Streams (set false in AWS sandbox accounts where SCP denies kinesis:CreateStream; falls back to SQS telemetry queue)."
  type        = bool
  default     = true
}
