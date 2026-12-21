# Usado só no build da imagem: espelha o provider e gera o .terraform.lock.hcl de referência.
# __AWS_PROVIDER_VERSION__ é trocado pelo ARG do Dockerfile (versions.toml).
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "__AWS_PROVIDER_VERSION__"
    }
  }
}
