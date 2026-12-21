# Usado só no build da imagem: instala o plugin AWS do tflint em TFLINT_PLUGIN_DIR.
plugin "aws" {
  enabled = true
  version = "__TFLINT_RULESET_AWS_VERSION__"
  source  = "github.com/terraform-linters/tflint-ruleset-aws"
}
