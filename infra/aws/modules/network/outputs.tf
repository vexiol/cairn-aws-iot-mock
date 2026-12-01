output "vpc_id" {
  value = aws_vpc.this.id
}

output "public_subnet_ids" {
  value = aws_subnet.public[*].id
}

output "api_security_group_id" {
  value = aws_security_group.api.id
}

output "rds_security_group_id" {
  value = aws_security_group.rds.id
}
