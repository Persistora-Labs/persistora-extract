locals {
  sslip_host = "${replace(aws_lightsail_static_ip.app.ip_address, ".", "-")}.sslip.io"
  # Every name the site answers to: the custom domain first (when set), the sslip.io name always.
  site_hosts   = distinct(compact([lower(var.domain), local.sslip_host]))
  site_host    = local.site_hosts[0]
  ssh_key_path = pathexpand(var.ssh_public_key_path)
}

# The bootstrap API key. It turns authentication on; read it with `terraform output -raw api_key`.
resource "random_password" "api_key" {
  length  = 40
  special = false
}

resource "aws_lightsail_key_pair" "admin" {
  name       = "${var.name}-admin"
  public_key = file(local.ssh_key_path)
}

resource "aws_lightsail_static_ip" "app" {
  name = "${var.name}-ip"
}

resource "aws_lightsail_instance" "app" {
  name              = var.name
  availability_zone = "${var.region}a"
  blueprint_id      = var.blueprint_id
  bundle_id         = var.bundle_id
  key_pair_name     = aws_lightsail_key_pair.admin.name

  # First-boot bootstrap: Docker, the app built from var.app_ref, Caddy with automatic HTTPS.
  user_data = templatefile("${path.module}/templates/bootstrap.sh.tftpl", {
    compose         = file("${path.module}/server/compose.yml")
    caddyfile       = file("${path.module}/server/Caddyfile")
    update_sh       = file("${path.module}/server/update.sh")
    repo_url        = var.repo_url
    app_ref         = var.app_ref
    site_address    = join(", ", local.site_hosts)
    site_host       = join(",", local.site_hosts)
    api_tenant      = var.api_tenant
    api_key         = random_password.api_key.result
    pilot_contact   = var.pilot_contact
    retention_hours = var.retention_hours
    public_url      = "https://${local.site_host}"
  })

  add_on {
    type          = "AutoSnapshot"
    snapshot_time = var.snapshot_time_utc
    status        = "Enabled"
  }

  lifecycle {
    # user_data only runs at first boot. Changing it would replace the server and lose its data,
    # so later app versions are deployed with server/update.sh instead (see README.md).
    ignore_changes = [user_data]
  }
}

resource "aws_lightsail_static_ip_attachment" "app" {
  static_ip_name = aws_lightsail_static_ip.app.name
  instance_name  = aws_lightsail_instance.app.name

  lifecycle {
    # Deleting the server detaches the IP; re-attach whenever the server is rebuilt.
    replace_triggered_by = [aws_lightsail_instance.app.arn]
  }
}

# Firewall: HTTP (certificate challenge and redirect), HTTPS over TCP and QUIC, SSH only from the
# listed addresses and Lightsail's browser console. Port 8000 stays closed: only Caddy reaches the app.
resource "aws_lightsail_instance_public_ports" "app" {
  instance_name = aws_lightsail_instance.app.name

  port_info {
    protocol   = "tcp"
    from_port  = 80
    to_port    = 80
    cidrs      = ["0.0.0.0/0"]
    ipv6_cidrs = ["::/0"]
  }

  port_info {
    protocol   = "tcp"
    from_port  = 443
    to_port    = 443
    cidrs      = ["0.0.0.0/0"]
    ipv6_cidrs = ["::/0"]
  }

  port_info {
    protocol   = "udp"
    from_port  = 443
    to_port    = 443
    cidrs      = ["0.0.0.0/0"]
    ipv6_cidrs = ["::/0"]
  }

  port_info {
    protocol          = "tcp"
    from_port         = 22
    to_port           = 22
    cidrs             = var.ssh_allowed_cidrs
    ipv6_cidrs        = []
    cidr_list_aliases = ["lightsail-connect"]
  }
}

resource "aws_budgets_budget" "monthly" {
  count = var.budget_email != "" ? 1 : 0

  name         = "${var.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }
}

# --- custom domain -----------------------------------------------------------------------------

# The Route 53 hosted zone of var.dns_zone (registering a domain in Route 53 creates it).
data "aws_route53_zone" "site" {
  count        = var.dns_zone != "" ? 1 : 0
  name         = var.dns_zone
  private_zone = false
}

resource "aws_route53_record" "site" {
  count   = var.dns_zone != "" && var.domain != "" ? 1 : 0
  zone_id = data.aws_route53_zone.site[0].zone_id
  name    = lower(var.domain)
  type    = "A"
  ttl     = 300
  records = [aws_lightsail_static_ip.app.ip_address]
}

# Keeps the server's host names in step with var.domain: rewrites SITE_ADDRESS and
# PERSISTORA_ALLOWED_HOSTS in /opt/persistora/.env and restarts the containers. Runs over SSH, so the
# address Terraform runs from must be in ssh_allowed_cidrs. Caddy fetches the new certificate itself.
resource "terraform_data" "site_hosts" {
  triggers_replace = [aws_lightsail_instance.app.arn, join(",", local.site_hosts)]

  connection {
    type        = "ssh"
    host        = aws_lightsail_static_ip.app.ip_address
    user        = "ubuntu"
    private_key = file(trimsuffix(local.ssh_key_path, ".pub"))
    timeout     = "5m"
  }

  provisioner "remote-exec" {
    inline = [
      "cloud-init status --wait >/dev/null || true",
      "test -f /opt/persistora/.bootstrapped",
      "sudo sed -i 's|^SITE_ADDRESS=.*|SITE_ADDRESS=${join(", ", local.site_hosts)}|' /opt/persistora/.env",
      "sudo sed -i 's|^PERSISTORA_ALLOWED_HOSTS=.*|PERSISTORA_ALLOWED_HOSTS=${join(",", local.site_hosts)},localhost,127.0.0.1|' /opt/persistora/.env",
      "cd /opt/persistora && sudo docker compose up -d",
    ]
  }

  depends_on = [aws_lightsail_static_ip_attachment.app, aws_route53_record.site]
}
