terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.80"
    }
    random = {
      source  = "hashicorp/random"
      version = ">= 3.6"
    }
  }

  # State is kept locally (terraform.tfstate, git-ignored). It holds the generated API key:
  # back it up somewhere private, or move it to an S3 backend before more than one person runs this.
}

provider "aws" {
  region  = var.region
  profile = var.aws_profile

  default_tags {
    tags = {
      Project   = "persistora-extract"
      ManagedBy = "terraform"
    }
  }
}
