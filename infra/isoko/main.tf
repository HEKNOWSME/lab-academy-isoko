# One complete Isoko. The caller says which one (env) and how large (size). Everything else is the same everywhere.

terraform {
  required_providers {
    local = {
      source = "hashicorp/local"
    }
  }
}

variable "env" {
  type = string
}

variable "size" {
  type = string
}

variable "encrypted" {
  type    = bool
  default = false
}

variable "database_password" {
  type      = string
  sensitive = true
}

locals {
  folder = "${path.root}/server/${var.env}"
  tags   = { env = var.env, project = "isoko" }
}

resource "terraform_data" "machine" {
  input = { size = var.size, tags = local.tags }
}

resource "terraform_data" "database" {
  input            = { size = "db.t4g.micro", tags = local.tags }
  triggers_replace = [var.encrypted] # like in the real cloud: this one cannot change in a living database

  lifecycle {
    prevent_destroy = true
  }
}

resource "local_file" "firewall" {
  filename = "${local.folder}/firewall.json"
  content = jsonencode([
    { port = 443, from = "0.0.0.0/0" },
    { port = 5432, from = "10.30.10.0/24" },
  ])
}

resource "local_sensitive_file" "settings" {
  filename = "${local.folder}/isoko.env"
  content  = "ISOKO_DATABASE_URL=postgresql://isoko:${var.database_password}@10.30.20.10:5432/isoko\n"
}

resource "local_file" "service" {
  filename = "${local.folder}/isoko.service"
  content  = <<-EOT
    [Service]
    EnvironmentFile=/etc/isoko/isoko.env
    ExecStart=/opt/isoko/.venv/bin/uvicorn reports:app --host 127.0.0.1 --port 8000 --no-access-log
    Restart=on-failure
    RestartSec=5
  EOT
}
