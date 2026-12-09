variable "aws_profile" {
  description = "AWS CLI profile Terraform signs in with."
  type        = string
  default     = "persistora"
}

variable "region" {
  description = "AWS region for every resource."
  type        = string
  default     = "us-east-1"
}

variable "name" {
  description = "Name prefix of the Lightsail resources."
  type        = string
  default     = "persistora-extract"
}

variable "bundle_id" {
  description = "Lightsail size. medium_3_0 = 4 GB RAM, 2 vCPU, 80 GB disk (USD 24/month in us-east-1); small_3_0 = 2 GB."
  type        = string
  default     = "medium_3_0"
}

variable "blueprint_id" {
  description = "Lightsail operating-system image."
  type        = string
  default     = "ubuntu_24_04"
}

variable "repo_url" {
  description = "Git repository the server builds the app from."
  type        = string
  default     = "https://github.com/Persistora-Labs/persistora-extract.git"
}

variable "app_ref" {
  description = "Tag, branch or commit deployed at first boot. Later deploys: deploy/aws-lightsail/README.md (update.sh)."
  type        = string
  default     = "v0.1.0-beta.1"
}

variable "domain" {
  description = "Host name the site is served on, e.g. extract.example.com. The <static-ip>.sslip.io name keeps working as well. Empty = sslip.io only."
  type        = string
  default     = ""
}

variable "dns_zone" {
  description = "Route 53 hosted zone (e.g. example.com) in which Terraform creates the A record for domain. Empty = manage DNS yourself: point an A record at static_ip."
  type        = string
  default     = ""
}

variable "api_tenant" {
  description = "Tenant name of the generated bootstrap API key."
  type        = string
  default     = "admin"
}

variable "pilot_contact" {
  description = "PERSISTORA_PILOT_CONTACT: where the home page's 'Request a pilot' button points, an e-mail address or an https:// URL. Empty hides the button. Read at first boot only; on a running server edit /opt/persistora/.env."
  type        = string
  default     = ""
  validation {
    condition     = can(regex("^[^[:space:]'\"]*$", var.pilot_contact))
    error_message = "pilot_contact must be one e-mail address or URL, without spaces or quotes."
  }
}

variable "retention_hours" {
  description = "PERSISTORA_RETENTION_HOURS: delete documents, previews and results this many hours after upload (0 = keep until deleted). Read at first boot only."
  type        = number
  default     = 0
  validation {
    condition     = var.retention_hours >= 0
    error_message = "retention_hours must be 0 or more."
  }
}

variable "ssh_public_key_path" {
  description = "Public half of the SSH key that may log in as ubuntu."
  type        = string
  default     = "~/.ssh/persistora-lightsail.pub"
}

variable "ssh_allowed_cidrs" {
  description = "Addresses allowed to reach SSH (port 22), e.g. [\"203.0.113.7/32\"]. Lightsail's browser SSH is always allowed."
  type        = list(string)
  default     = []
}

variable "snapshot_time_utc" {
  description = "Daily automatic snapshot time (HH:00, UTC)."
  type        = string
  default     = "06:00"
}

variable "budget_email" {
  description = "Email for a monthly AWS cost alert. Empty = no budget is created."
  type        = string
  default     = ""
}

variable "budget_usd" {
  description = "Monthly budget in USD; the alert fires at 80 % of the forecast."
  type        = number
  default     = 40
}
