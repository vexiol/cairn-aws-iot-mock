output "api_instance_id" {
  value = aws_instance.api.id
}

output "api_public_ip" {
  value = aws_instance.api.public_ip
}

output "api_base_url" {
  value = "http://${aws_instance.api.public_ip}:8080"
}
