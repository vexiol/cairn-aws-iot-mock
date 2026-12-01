output "iot_endpoint" {
  value = data.aws_iot_endpoint.data.endpoint_address
}

output "certificate_pem" {
  value     = aws_iot_certificate.fleet.certificate_pem
  sensitive = true
}

output "private_key" {
  value     = aws_iot_certificate.fleet.private_key
  sensitive = true
}

output "thing_count" {
  value = length(aws_iot_thing.sensor)
}
