# Isoko's infrastructure as code (Lab 11 of the course), for OpenTofu:   tofu init, then tofu plan, then tofu apply
# There is no cloud behind it. The folder server/ plays our two servers, and terraform_data plays what we rent.

terraform {
  required_providers {
    local = {
      source  = "hashicorp/local"
      version = "2.9.1"
    }
  }
}

variable "database_password" {
  type      = string
  sensitive = true # it comes from outside: TF_VAR_database_password, never from a file in git
}

module "production" {
  source            = "./isoko"
  env               = "production"
  size              = "t4g.small"
  database_password = var.database_password
}

module "staging" {
  source            = "./isoko"
  env               = "staging"
  size              = "t4g.micro"
  database_password = "staging-${var.database_password}"
}
