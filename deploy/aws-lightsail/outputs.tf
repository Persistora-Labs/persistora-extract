output "url" {
  description = "Address of the site. The first boot takes about 10 minutes (image build)."
  value       = "https://${local.site_host}"
}

output "static_ip" {
  value = aws_lightsail_static_ip.app.ip_address
}

output "ssh" {
  description = "Log in to the server (needs your address in ssh_allowed_cidrs)."
  value       = "ssh -i ${trimsuffix(local.ssh_key_path, ".pub")} ubuntu@${aws_lightsail_static_ip.app.ip_address}"
}

output "api_tenant" {
  value = var.api_tenant
}

output "api_key" {
  description = "Bootstrap API key: enter it on the site's Settings page. Read with `terraform output -raw api_key`."
  value       = random_password.api_key.result
  sensitive   = true
}
