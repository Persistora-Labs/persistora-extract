# Persistora Extract on AWS Lightsail (Terraform)

One `terraform apply` creates a hosted Persistora Extract: a Lightsail server that builds the app from
this repository and serves it over HTTPS (Caddy, Let's Encrypt), with authentication on.

| Resource | What it is | Cost (us-east-1) |
|---|---|---|
| `aws_lightsail_instance` | Ubuntu 24.04, `medium_3_0` = 4 GB RAM, 2 vCPU, 80 GB disk | USD 24/month |
| Automatic snapshots (add-on) | Daily, kept 7 days | about USD 5/month |
| `aws_lightsail_static_ip` | Fixed public IPv4 | free while attached |
| `aws_lightsail_instance_public_ports` | Firewall: 80, 443 (TCP+UDP); 22 only from `ssh_allowed_cidrs` and Lightsail browser SSH | free |
| `aws_lightsail_key_pair` | Your SSH public key | free |
| `aws_budgets_budget` (optional) | Cost alert email at 80 % forecast / 100 % actual | free |
| `random_password` | The bootstrap API key (Terraform state only) | – |

Port 8000 is never published: only Caddy reaches the app, which therefore trusts Caddy's
`X-Forwarded-For` so rate limits count real client addresses.

## Requirements

- Terraform ≥ 1.6 and the AWS CLI, with a profile (default `persistora`) that may use Lightsail.
  If the account belongs to an AWS Organization, its service control policies must allow
  `lightsail:*` (and `budgets:*` for the alert).
- Accounts made with **Sign up for AWS (new)** ("projects") may create resources only in their
  home Region, picked from the contact address (us-east-2, eu-north-1 or ap-southeast-2; see AWS
  Settings → Project → Overview → Additional Info). Set `region` to it: us-east-1 and us-west-2 only
  allow a few read-only calls there.
- An SSH key pair at `~/.ssh/persistora-lightsail` (`ssh-keygen -t ed25519 -f ~/.ssh/persistora-lightsail`).

## Deploy

```sh
cd deploy/aws-lightsail
cp terraform.tfvars.example terraform.tfvars   # optional: your IP for SSH, domain, budget email
terraform init
terraform plan -out deploy.tfplan
terraform apply deploy.tfplan
terraform output url
terraform output -raw api_key                  # enter on the site's Settings page (tenant: admin)
```

The first boot builds the image on the server and takes about 10 minutes. Progress:
`ssh … sudo tail -f /var/log/persistora-bootstrap.log`.

Without `domain`, the site is `https://<static-ip-with-dashes>.sslip.io` (no DNS needed).

### Custom domain

```hcl
domain   = "extract.example.com"
dns_zone = "example.com"   # Route 53 hosted zone; leave empty if DNS is elsewhere
```

`terraform apply` then creates the A record in Route 53 (with `dns_zone`) and, over SSH, updates
`SITE_ADDRESS` and `PERSISTORA_ALLOWED_HOSTS` in `/opt/persistora/.env` and restarts the containers;
Caddy fetches the certificate for the new name. The sslip.io name keeps working. DNS elsewhere: leave
`dns_zone` empty and point an A record for `domain` at `terraform output static_ip` first. The SSH step
needs the address you run Terraform from in `ssh_allowed_cidrs`.

## Deploy a new version

The instance ignores changes to its first-boot script on purpose: replacing the server would lose
its data. New app versions are built in place:

```sh
ssh -i ~/.ssh/persistora-lightsail ubuntu@<static-ip> sudo /opt/persistora/update.sh v0.1.0-beta.2
```

`/opt/persistora/deploy-history` lists every deploy. Data lives in the `persistora-data` volume.

## Layout

```
versions.tf, variables.tf, main.tf, outputs.tf   Terraform
templates/bootstrap.sh.tftpl                     first-boot script (Lightsail user data)
server/compose.yml, server/Caddyfile             what runs on the server (/opt/persistora)
server/update.sh                                 build + restart from a tag, branch or commit
```

## State and secrets

State is local (`terraform.tfstate`, git-ignored) and contains the API key: keep a private backup,
or move it to an S3 backend before several people run this. The API key also reaches the server
through Lightsail user data.

## Remove everything

```sh
terraform destroy
```

This deletes the server, its data and the static IP. Automatic snapshots are deleted with the
instance; take a manual snapshot first if you want to keep the data.
