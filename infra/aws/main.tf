module "network" {
  source = "./modules/network"

  project_prefix = var.project_prefix
  allowed_cidr   = var.allowed_cidr
}

module "streaming" {
  source = "./modules/streaming"

  project_prefix = var.project_prefix
  enable_kinesis = var.enable_kinesis
}

module "storage" {
  source = "./modules/storage"

  project_prefix        = var.project_prefix
  subnet_ids            = module.network.public_subnet_ids
  rds_security_group_id = module.network.rds_security_group_id
  rds_instance_class    = var.rds_instance_class
  db_name               = var.db_name
  db_username           = var.db_username
  db_master_password    = var.db_master_password
}

module "iot" {
  source = "./modules/iot"

  project_prefix          = var.project_prefix
  sensor_count            = var.sensor_count
  enable_kinesis          = var.enable_kinesis
  kinesis_stream_name     = module.streaming.kinesis_stream_name
  kinesis_stream_arn      = module.streaming.kinesis_stream_arn
  telemetry_sqs_queue_url = module.streaming.telemetry_sqs_queue_url
  telemetry_sqs_queue_arn = module.streaming.telemetry_sqs_queue_arn
  sqs_queue_url           = module.streaming.sqs_queue_url
  sqs_queue_arn           = module.streaming.sqs_queue_arn
}

module "processing" {
  source = "./modules/processing"

  project_prefix          = var.project_prefix
  enable_kinesis          = var.enable_kinesis
  kinesis_stream_arn      = module.streaming.kinesis_stream_arn
  telemetry_sqs_queue_arn = module.streaming.telemetry_sqs_queue_arn
  sqs_queue_arn           = module.streaming.sqs_queue_arn
  dynamodb_table_name     = module.storage.dynamodb_table_name
  dynamodb_table_arn      = module.storage.dynamodb_table_arn
  s3_bucket_name          = module.storage.s3_bucket_name
  s3_bucket_arn           = module.storage.s3_bucket_arn
}

module "api" {
  source = "./modules/api"

  project_prefix      = var.project_prefix
  aws_region          = var.aws_region
  ec2_instance_type   = var.ec2_instance_type
  subnet_id           = module.network.public_subnet_ids[0]
  security_group_id   = module.network.api_security_group_id
  dynamodb_table_name = module.storage.dynamodb_table_name
  dynamodb_table_arn  = module.storage.dynamodb_table_arn
  s3_bucket_name      = module.storage.s3_bucket_name
  s3_bucket_arn       = module.storage.s3_bucket_arn
}
