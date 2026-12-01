resource "random_id" "bucket_suffix" {
  byte_length = 4
}

resource "aws_dynamodb_table" "telemetry" {
  name         = "${var.project_prefix}-device-telemetry"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "sensor_id"
  range_key    = "seq_id"

  attribute {
    name = "sensor_id"
    type = "S"
  }

  attribute {
    name = "seq_id"
    type = "N"
  }

  point_in_time_recovery {
    enabled = false
  }
}

resource "aws_s3_bucket" "artifacts" {
  bucket        = "${var.project_prefix}-artifacts-${random_id.bucket_suffix.hex}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_db_subnet_group" "this" {
  name       = "${var.project_prefix}-db-subnets"
  subnet_ids = var.subnet_ids
}

resource "aws_db_instance" "metadata" {
  identifier              = "${var.project_prefix}-postgres"
  engine                  = "postgres"
  engine_version          = "16"
  instance_class          = var.rds_instance_class
  allocated_storage       = 20
  storage_type            = "gp3"
  db_name                 = var.db_name
  username                = var.db_username
  password                = var.db_master_password
  db_subnet_group_name    = aws_db_subnet_group.this.name
  vpc_security_group_ids  = [var.rds_security_group_id]
  publicly_accessible     = true
  multi_az                = false
  backup_retention_period = 0
  skip_final_snapshot     = true
  deletion_protection     = false
  apply_immediately       = true
}
