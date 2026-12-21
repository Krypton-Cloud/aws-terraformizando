"""Fase 2: seleção, HCL, pós-processamento, trava do Terraform e resumo do plan."""

import json

import pytest

from terraformizando.cloud import get_rules
from terraformizando.generate import hcl, postprocess
from terraformizando.generate.naming import NameRegistry, short_id, snake
from terraformizando.generate.selection import Origin, build_selection, make_filter
from terraformizando.generate.terraform import Terraform, TerraformNotAllowed, check_allowed
from terraformizando.generate.validate import summarize_plan
from tests.tier1 import FIXTURES, discovery

# ---------------------------------------------------------------- nomes


def test_snake_and_short_id():
    assert snake("Prod VPC - São Paulo") == "prod_vpc_sao_paulo"
    assert snake("10-net") == "r_10_net"
    assert short_id("dopt-0123") == "0123"
    assert short_id("arn:aws:ec2:us-east-1:1:vpc/vpc-0abcdef123456") == "ef123456"


def test_name_registry_dedupes_per_type():
    reg = NameRegistry()
    assert reg.claim("us-east-1", "aws_subnet", "app") == "app"
    assert reg.claim("us-east-1", "aws_subnet", "app") == "app_2"
    assert reg.claim("us-east-1", "aws_vpc", "app") == "app"


# ---------------------------------------------------------------- seleção


def test_dependencies_are_pulled_in():
    sel = build_selection(discovery(), make_filter(terraform_types={"aws_route_table"}))
    origin = {e.address: e.origin for e in sel.entries}
    assert origin["aws_route_table.prod_public"] is Origin.SELECTED
    # route table → IGW, subnet; subnet → VPC; VPC → DHCP options
    for dep in ("aws_internet_gateway.prod_igw", "aws_subnet.prod_public_a", "aws_vpc.prod"):
        assert origin[dep] is Origin.DEPENDENCY
    assert "aws_security_group.web" not in origin


def test_derived_associations():
    sel = build_selection(discovery())
    by_type = {e.terraform_type: e for e in sel.entries}
    assoc = by_type["aws_route_table_association"]
    assert assoc.import_id == "subnet-0bbb2222/rtb-0ddd4444"
    assert assoc.origin is Origin.DERIVED
    dhcp = by_type["aws_vpc_dhcp_options_association"]
    assert dhcp.import_id == "vpc-0aaa1111"


def test_reference_only_items_never_selected_and_default_sg_named_after_vpc():
    sel = build_selection(discovery())
    types = {e.terraform_type for e in sel.entries}
    assert "aws_ec2_managed_prefix_list" not in types
    default_sg = next(e for e in sel.entries if e.terraform_type == "aws_default_security_group")
    assert default_sg.name == "prod"


def test_filter_by_vpc_and_context():
    sel = build_selection(discovery(), make_filter(contexts={"sa-east-1"}))
    assert sel.entries == []


# ---------------------------------------------------------------- HCL


def _generated() -> str:
    return (FIXTURES / "generated_tier1.tf").read_text()


def test_parse_resources_keeps_import_ids_and_heredocs():
    resources = hcl.parse_resources(_generated())
    assert [r.address for r in resources][:3] == [
        "aws_vpc.prod",
        "aws_subnet.prod_public_a",
        "aws_internet_gateway.prod_igw",
    ]
    assert resources[0].import_id == "vpc-0aaa1111"
    app = next(r for r in resources if r.name == "app")
    assert app.get("description").lines[-1].strip() == "EOT"
    assert app.get("ingress") is not None and app.get("vpc_id").value == '"vpc-0aaa1111"'


def test_replace_literals_skips_heredoc_and_escaped_strings():
    lines = ['  a = "vpc-1"', '  b = "x \\"vpc-1\\""', "  c = <<-EOT", '    "vpc-1"', "  EOT", '  d = ["vpc-1", "y"]']
    out, used = hcl.replace_literals(lines, {"vpc-1": "aws_vpc.x.id"})
    assert out[0] == "  a = aws_vpc.x.id"
    assert out[1] == lines[1]
    assert out[3] == lines[3]
    assert out[5] == '  d = [aws_vpc.x.id, "y"]'
    assert used == {"vpc-1"}


# ---------------------------------------------------------------- pós-processamento


def _processed():
    result = discovery()
    sel = build_selection(result)
    # A VPN não é do Tier 1 de exemplo; acrescenta uma entrada para exercitar o caso sensível.
    from terraformizando.generate.selection import SelectionEntry

    entries = sel.for_context("us-east-1") + [
        SelectionEntry(
            key="vpn",
            context="us-east-1",
            service="ec2",
            terraform_type="aws_vpn_connection",
            name="office",
            import_id="vpn-0aaa7777",
            source_id="vpn-0aaa7777",
            tier=1,
        )
    ]
    return postprocess.process(_generated(), entries, "us-east-1"), entries


def test_postprocess_cleans_and_references():
    out, _ = _processed()
    vpc_tf = out.files["vpc.tf"]
    assert "tags_all" not in vpc_tf
    assert "= null" not in vpc_tf
    assert '"us-east-1"' not in vpc_tf  # argumento region redundante removido
    assert "vpc_id = aws_vpc.prod.id" in vpc_tf
    assert "gateway_id                 = aws_internet_gateway.prod_igw.id" in vpc_tf
    assert "route_table_id = aws_route_table.prod_public.id" in vpc_tf
    assert "subnet_id      = aws_subnet.prod_public_a.id" in vpc_tf
    assert '"${var.region}a"' in vpc_tf
    assert '"use1-az1"' in vpc_tf  # ID de zona não é trocado


def test_postprocess_avoids_self_reference_and_cycles():
    out, _ = _processed()
    vpc_tf = out.files["vpc.tf"]
    web = vpc_tf.split('resource "aws_security_group" "web"')[1].split('resource "')[0]
    app = vpc_tf.split('resource "aws_security_group" "app"')[1].split('resource "')[0]
    assert "aws_security_group.app.id" in web
    assert '"sg-0eee5555"' in app  # manter literal evita ciclo web ↔ app
    assert '"sg-0fff6666"' in app  # auto-referência fica literal
    assert 'referencia "sg-0eee5555" no texto' in app  # heredoc intacto
    assert any("evita ciclo" in k for k in out.kept_literals)


def test_postprocess_variables_and_sensitive():
    out, _ = _processed()
    names = {v.name: v for v in out.variables}
    assert names["vpc_prod_cidr_block"].value == '"10.0.0.0/16"'
    assert names["subnet_prod_public_a_cidr_block"].value == '"10.0.1.0/24"'
    secret = names["vpn_connection_office_tunnel1_preshared_key"]
    assert secret.sensitive and secret.value is None
    assert "tunnel1_preshared_key = var.vpn_connection_office_tunnel1_preshared_key" in out.files["vpc.tf"]
    tfvars = postprocess.render_tfvars("us-east-1", out.variables)
    assert 'vpc_prod_cidr_block = "10.0.0.0/16"' in tfvars
    assert "# vpn_connection_office_tunnel1_preshared_key" in tfvars
    variables = postprocess.render_variables(out.variables)
    assert "sensitive   = true" in variables


def test_postprocess_does_not_depend_on_generated_file_order():
    """O ``generate-config-out`` muda a ordem dos recursos a cada execução; a saída não pode mudar junto."""
    from terraformizando.generate import hcl

    _, entries = _processed()
    text = _generated()
    shuffled = "\n".join(r.render() for r in reversed(hcl.parse_resources(text)))
    a = postprocess.process(text, entries, "us-east-1")
    b = postprocess.process(shuffled, entries, "us-east-1")
    assert a.files == b.files
    assert [v.name for v in a.variables] == [v.name for v in b.variables]
    assert a.kept_literals == b.kept_literals


def test_postprocess_reports_missing():
    result = discovery()
    sel = build_selection(result)
    out = postprocess.process(_generated(), sel.for_context("us-east-1"), "us-east-1")
    assert "aws_default_security_group.prod" in out.missing


def test_diagnostic_fixes_keep_one_side_of_a_conflict_and_drop_zero_values():
    text = (
        'resource "aws_subnet" "a" {\n'
        '  availability_zone    = "us-east-1a"\n'
        '  availability_zone_id = "use1-az1"\n'
        "}\n"
        'resource "aws_vpc" "v" {\n'
        "  ipv6_netmask_length = 0\n"
        '  cidr_block          = "10.0.0.0/16"\n'
        "}\n"
    )

    def diag(summary, line):
        return {"severity": "error", "summary": summary, "range": {"filename": "generated.tf", "start": {"line": line}}}

    diags = [
        diag("Conflicting configuration arguments", 2),
        diag("Conflicting configuration arguments", 3),
        diag("Missing required argument", 6),
        diag("Missing required argument", 7),  # valor não vazio: não mexe
    ]
    fixed, removed = postprocess.apply_diagnostic_fixes(text, diags)
    assert removed == 2
    assert "availability_zone    =" in fixed and "availability_zone_id" not in fixed
    assert "ipv6_netmask_length" not in fixed and "cidr_block" in fixed


def test_diagnostic_fixes_remove_conflicting_single_line_attribute():
    text = 'resource "aws_eip" "x" {\n  domain   = "vpc"\n  instance = "i-1"\n  network_interface = "eni-1"\n}\n'
    diags = [
        {
            "severity": "error",
            "summary": "Conflicting configuration arguments",
            "range": {"filename": "generated.tf", "start": {"line": 3}},
        },
        {
            "severity": "error",
            "summary": "Unsupported argument",
            "range": {"filename": "generated.tf", "start": {"line": 2}},
        },
    ]
    fixed, removed = postprocess.apply_diagnostic_fixes(text, diags)
    assert removed == 1
    assert "instance" not in fixed and 'domain   = "vpc"' in fixed


def test_diagnostic_fixes_unknown_key_and_empty_values():
    """Provider 6.7x (conta real, 2026-12-21): ``id`` gerado é rejeitado e ``""`` falha na validação de formato."""
    text = (
        'resource "aws_default_subnet" "a" {\n'
        '  id                = "subnet-1"\n'
        '  ipv6_cidr_block   = ""\n'
        '  availability_zone = "us-east-1a"\n'
        "  dns_options {\n"
        '    private_dns_preference = ""\n'
        '    dns_record_ip_type     = "ipv4"\n'
        "  }\n"
        "}\n"
    )

    def diag(summary, line):
        return {"severity": "error", "summary": summary, "range": {"filename": "generated.tf", "start": {"line": line}}}

    diags = [
        diag("Invalid or unknown key", 2),
        diag('"" is not a valid CIDR block: invalid CIDR address: ', 3),
        diag('expected dns_options.0.private_dns_preference to be one of ["ALL_DOMAINS"], got ', 6),
        diag('"10.0.0.0/33" is not a valid CIDR block', 4),  # valor não vazio: não mexe
    ]
    fixed, removed = postprocess.apply_diagnostic_fixes(text, diags)
    assert removed == 3
    assert " id " not in fixed and "ipv6_cidr_block" not in fixed and "private_dns_preference" not in fixed
    assert "availability_zone" in fixed and "dns_record_ip_type" in fixed


def test_unknown_key_never_wins_a_conflict_group():
    """Regressão (conta real): ``id`` removível no mesmo recurso de um conflito não pode tirar ``subnet_id``."""
    text = (
        'resource "aws_route_table_association" "a" {\n'
        '  gateway_id     = ""\n'
        '  id             = "rtbassoc-1"\n'
        '  route_table_id = "rtb-1"\n'
        '  subnet_id      = "subnet-1"\n'
        "}\n"
    )

    def diag(summary, line):
        return {"severity": "error", "summary": summary, "range": {"filename": "generated.tf", "start": {"line": line}}}

    diags = [
        diag("Invalid combination of arguments", 2),
        diag("Invalid combination of arguments", 5),
        diag("Invalid or unknown key", 3),
    ]
    fixed, removed = postprocess.apply_diagnostic_fixes(text, diags)
    assert removed == 2
    assert 'subnet_id      = "subnet-1"' in fixed and "gateway_id" not in fixed and " id " not in fixed


def test_zero_value_rejected_by_provider_is_removed():
    text = 'resource "aws_subnet" "a" {\n  enable_lni_at_device_index = 0\n  map_public_ip_on_launch = false\n}\n'
    diags = [
        {
            "severity": "error",
            "summary": "enable_lni_at_device_index must not be zero, got 0",
            "range": {"filename": "generated.tf", "start": {"line": 2}},
        }
    ]
    fixed, removed = postprocess.apply_diagnostic_fixes(text, diags)
    assert removed == 1 and "enable_lni_at_device_index" not in fixed and "map_public_ip_on_launch" in fixed

    text = 'resource "aws_vpc_endpoint" "e" {\n  dns_options {\n    private_dns_specified_domains = []\n  }\n}\n'
    diags = [
        {
            "severity": "error",
            "summary": "Not enough list items",
            "range": {"filename": "generated.tf", "start": {"line": 3}},
        }
    ]
    fixed, removed = postprocess.apply_diagnostic_fixes(text, diags)
    assert removed == 1 and "private_dns_specified_domains" not in fixed


def test_nested_blocks_written_by_generator_lose_empty_fields():
    """``aws_default_network_acl`` vem com ``egress { ... }`` já em bloco e ``ipv6_cidr_block = ""``."""
    from terraformizando.generate import hcl

    text = (
        'resource "aws_default_network_acl" "d" {\n'
        '  default_network_acl_id = "acl-1"\n'
        "  egress {\n"
        '    action          = "allow"\n'
        '    cidr_block      = "0.0.0.0/0"\n'
        '    ipv6_cidr_block = ""\n'
        "    rule_no         = 100\n"
        "  }\n"
        "}\n"
    )
    res = hcl.parse_resources(text)[0]
    postprocess._attributes_to_blocks(res, get_rules("aws"))
    rendered = res.render()
    assert "ipv6_cidr_block" not in rendered
    assert 'cidr_block      = "0.0.0.0/0"' in rendered and "rule_no" in rendered


# ---------------------------------------------------------------- Terraform somente leitura


@pytest.mark.parametrize(
    "args",
    [
        ["apply"],
        ["destroy"],
        ["import", "a", "b"],
        ["state", "rm", "x"],
        ["taint", "x"],
        ["plan", "-destroy"],
        ["plan", "-refresh-only"],
        ["plan", "-auto-approve"],
        [],
    ],
)
def test_terraform_refuses_anything_that_changes(args):
    with pytest.raises(TerraformNotAllowed):
        check_allowed(args)


def test_terraform_allows_read_only_and_strips_static_credentials(monkeypatch, tmp_path):
    for args in (["init", "-input=false"], ["plan", "-generate-config-out=g.tf"], ["show", "-json", "p"]):
        check_allowed(args)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIATEST")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    env = Terraform(tmp_path, "cliente").env()
    assert env["AWS_PROFILE"] == "cliente"
    assert "AWS_ACCESS_KEY_ID" not in env and "AWS_SECRET_ACCESS_KEY" not in env


# ---------------------------------------------------------------- plan


def test_summarize_plan_counts_and_divergences():
    plan = json.loads((FIXTURES / "plan_show.json").read_text())
    summary = summarize_plan(plan)
    assert (summary.to_import, summary.to_add, summary.to_change, summary.to_destroy) == (3, 1, 1, 0)
    assert not summary.clean
    assert any("enable_dns_hostnames" in d for d in summary.divergences)
    assert any("seria criado" in d for d in summary.divergences)


def test_attribute_lists_become_blocks_without_empty_fields():
    out, _ = _processed()
    vpc_tf = out.files["vpc.tf"]
    rt = vpc_tf.split('resource "aws_route_table" "prod_public"')[1].split('resource "')[0]
    assert "route = [{" not in rt and "  route {" in rt
    assert 'ipv6_cidr_block            = ""' not in rt and "odb_network_arn" not in rt
    assert "gateway_id                 = aws_internet_gateway.prod_igw.id" in rt
    app = vpc_tf.split('resource "aws_security_group" "app"')[1].split('resource "')[0]
    assert "egress      = []" in app  # lista vazia explícita continua como atributo (sem regras)
    assert app.count("  ingress {") == 1


def test_default_route_table_is_imported_by_vpc_id():
    from terraformizando.clouds.aws.rules import import_id_for
    from tests.tier1 import item

    rt = item("route_table", "aws_default_route_table", "rtb-1", {"RouteTableId": "rtb-1", "VpcId": "vpc-9"})
    assert import_id_for(rt) == "vpc-9"
    assert import_id_for(item("vpc", "aws_vpc", "vpc-9", {"VpcId": "vpc-9"})) == "vpc-9"


def test_vpc_flow_log_belongs_to_its_vpc():
    from terraformizando.clouds.aws.rules import vpc_of as _vpc_of
    from tests.tier1 import item

    assert _vpc_of(item("flow_log", "aws_flow_log", "fl-1", {"FlowLogId": "fl-1", "ResourceId": "vpc-7"})) == "vpc-7"
    assert _vpc_of(item("flow_log", "aws_flow_log", "fl-2", {"ResourceId": "subnet-1"})) is None
