variable "gcp_project_id" {
  description = "Dezoko-owned GCP project ID (pass via TF_VAR_gcp_project_id; never commit)."
  type        = string
}

variable "gcp_region" {
  description = "GCP region aligned with CAIRN UK residency pack."
  type        = string
  default     = "europe-west2"
}

variable "gcp_zone" {
  description = "GCP zone for single-node Bigtable cluster."
  type        = string
  default     = "europe-west2-a"
}

variable "project_prefix" {
  description = "Resource naming prefix."
  type        = string
  default     = "dezoko-iot-mock"
}

variable "db_name" {
  type    = string
  default = "iot_metadata"
}

variable "db_username" {
  type    = string
  default = "iot_admin"
}

variable "db_master_password" {
  description = "Cloud SQL PostgreSQL password (pass via TF_VAR_db_master_password; never commit)."
  type        = string
  sensitive   = true
}

variable "allowed_cidr" {
  description = "Operator IP CIDR allowed to reach Cloud SQL for backfill and reconciliation."
  type        = string
}

variable "enable_bigtable" {
  description = "Provision single-node HDD Bigtable instance (~$0.65/hr; destroy immediately after reconciliation/demo to protect budget)."
  type        = bool
  default     = true
}
