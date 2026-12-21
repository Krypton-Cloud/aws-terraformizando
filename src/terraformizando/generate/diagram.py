"""Diagramas PNG/SVG com ícones AWS (RF-09, A-16), gerados a partir da seleção e do inventário.

Por contexto regional com VPCs:

* ``diagrams/<contexto>-overview.{png,svg}``: todas as VPCs da região, com gateways e peerings;
* ``diagrams/<contexto>-<vpc>.{png,svg}``: uma VPC em detalhe (zonas, subnets, tabelas de rota,
  NACLs, security groups, endpoints, gateways).

Recursos selecionados sem VPC aparecem num grupo "Sem VPC" no overview. Requer Graphviz (``dot``);
sem ele os diagramas são pulados com aviso e o README mantém só o Mermaid.
"""

from __future__ import annotations

import base64
import logging
import re
import shutil
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

from terraformizando.generate.selection import Selection, SelectionEntry

log = logging.getLogger(__name__)

DIAGRAMS_DIR = "diagrams"
FORMATS = ("png", "svg")

_VPC = ("aws_vpc", "aws_default_vpc")
_SUBNET = ("aws_subnet", "aws_default_subnet")
_ROUTE_TABLE = ("aws_route_table", "aws_default_route_table")
_NACL = ("aws_network_acl", "aws_default_network_acl")
_SG = ("aws_security_group", "aws_default_security_group")
# Tipos ligados à VPC desenhados fora do cluster da VPC (bordas).
_EDGE = (
    "aws_internet_gateway",
    "aws_egress_only_internet_gateway",
    "aws_nat_gateway",
    "aws_vpn_gateway",
    "aws_ec2_transit_gateway_vpc_attachment",
    "aws_vpc_peering_connection",
)
# Associações/regras não viram nó: poluiriam o desenho e já estão na tabela do README.
_HIDDEN_SUFFIXES = ("_association", "_rule", "_attachment")
_MAX_NODES_PER_GROUP = 12


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-") or "x"


def _node_factory(terraform_type: str) -> Callable:
    """Ícone AWS para o tipo Terraform (import tardio: a biblioteca só é carregada se houver diagrama)."""
    from diagrams.aws import compute, general, management, network, security

    table = {
        "aws_vpc": network.VPC,
        "aws_default_vpc": network.VPC,
        "aws_internet_gateway": network.InternetGateway,
        "aws_egress_only_internet_gateway": network.InternetGateway,
        "aws_nat_gateway": network.NATGateway,
        "aws_eip": compute.EC2ElasticIpAddress,
        "aws_route_table": network.RouteTable,
        "aws_default_route_table": network.RouteTable,
        "aws_network_acl": network.Nacl,
        "aws_default_network_acl": network.Nacl,
        "aws_security_group": general.GenericFirewall,
        "aws_default_security_group": general.GenericFirewall,
        "aws_vpc_endpoint": network.Endpoint,
        "aws_vpc_peering_connection": network.VPCPeering,
        "aws_vpn_gateway": network.VpnGateway,
        "aws_customer_gateway": network.VPCCustomerGateway,
        "aws_vpn_connection": network.VpnConnection,
        "aws_ec2_transit_gateway": network.TransitGateway,
        "aws_ec2_transit_gateway_vpc_attachment": network.TransitGatewayAttachment,
        "aws_flow_log": network.VPCFlowLogs,
        "aws_vpc_dhcp_options": network.VPCRouter,
        "aws_ec2_managed_prefix_list": network.RouteTable,
        "aws_instance": compute.EC2,
        "aws_network_interface": network.VPCElasticNetworkInterface,
        "aws_iam_role": security.IAMRole,
        "aws_kms_key": security.KMS,
        "aws_cloudwatch_log_group": management.Cloudwatch,
    }
    return table.get(terraform_type, general.General)


def public_subnet_ids(vpc_id: str | None, raw_by_key: dict[str, dict]) -> set[str]:
    """Subnets cuja tabela de rota (explícita ou a principal) tem rota para um internet gateway."""
    tables = [r for r in raw_by_key.values() if r.get("RouteTableId") and r.get("VpcId") == vpc_id]
    subnets = {r["SubnetId"] for r in raw_by_key.values() if r.get("SubnetId") and r.get("VpcId") == vpc_id}
    public: set[str] = set()
    explicit: set[str] = set()
    main_is_public = False
    for table in tables:
        to_igw = any(str(route.get("GatewayId", "")).startswith("igw-") for route in table.get("Routes") or [])
        for assoc in table.get("Associations") or []:
            if assoc.get("SubnetId"):
                explicit.add(assoc["SubnetId"])
                if to_igw:
                    public.add(assoc["SubnetId"])
            if assoc.get("Main") and to_igw:
                main_is_public = True
    if main_is_public:
        public |= subnets - explicit
    return public


def _is_public(entry: SelectionEntry, raw: dict, public_ids: set[str]) -> bool:
    return entry.source_id in public_ids or bool(raw.get("MapPublicIpOnLaunch"))


def _wrap(text: str, width: int = 16) -> str:
    """Quebra nomes longos nos ``_``/``-`` para os rótulos não se sobreporem (nomes reais passam de 25 caracteres)."""
    lines: list[str] = []
    current = ""
    for part in re.split(r"(?<=[_-])", text):
        if current and len(current) + len(part) > width:
            lines.append(current)
            current = part
        else:
            current += part
    if current:
        lines.append(current)
    return "\n".join(lines)


def _label(entry: SelectionEntry, raw: dict, extra: str = "") -> str:
    detail = extra or raw.get("CidrBlock", "") or (entry.source_id or "")
    name = _wrap(entry.name)
    return f"{name}\n{detail}" if detail else name


def _visible(entry: SelectionEntry) -> bool:
    return not entry.terraform_type.endswith(_HIDDEN_SUFFIXES) or entry.terraform_type in _EDGE


def _group_nodes(entries: list[SelectionEntry], raw_by_key: dict[str, dict], title: str) -> list:
    """Até ``_MAX_NODES_PER_GROUP`` nós; o excedente vira um nó de resumo, para o desenho continuar legível."""
    from diagrams.aws.general import General

    nodes = [
        _node_factory(e.terraform_type)(_label(e, raw_by_key.get(e.key, {}))) for e in entries[:_MAX_NODES_PER_GROUP]
    ]
    if len(entries) > _MAX_NODES_PER_GROUP:
        nodes.append(General(f"+{len(entries) - _MAX_NODES_PER_GROUP} {title}"))
    return nodes


def _graph_attr(splines: str = "ortho") -> dict:
    return {"fontsize": "20", "pad": "0.5", "splines": splines, "nodesep": "1.1", "ranksep": "1.1"}


def _render_vpc(path: Path, context: str, vpc: SelectionEntry, entries: list[SelectionEntry], raw: dict) -> None:
    from diagrams import Cluster, Diagram, Edge

    inside = [e for e in entries if e.vpc_id == vpc.source_id and e is not vpc and _visible(e)]
    with Diagram(
        f"{context} — VPC {vpc.name}",
        filename=str(path),
        outformat=list(FORMATS),
        show=False,
        direction="TB",
        graph_attr=_graph_attr(),
    ):
        public_ids = public_subnet_ids(vpc.source_id, raw)
        gateways = [e for e in inside if e.terraform_type in _EDGE]
        gateway_nodes = [_node_factory(e.terraform_type)(_label(e, raw.get(e.key, {}))) for e in gateways]
        with Cluster(f"VPC {vpc.name}\n{raw.get(vpc.key, {}).get('CidrBlock', '')}"):
            by_az: dict[str, list[SelectionEntry]] = defaultdict(list)
            for sn in (e for e in inside if e.terraform_type in _SUBNET):
                by_az[raw.get(sn.key, {}).get("AvailabilityZone", "?")].append(sn)
            subnet_nodes: dict[str, object] = {}
            public_nodes = []
            for az in sorted(by_az):
                with Cluster(az):
                    for sn in by_az[az][:_MAX_NODES_PER_GROUP]:
                        public = _is_public(sn, raw.get(sn.key, {}), public_ids)
                        node = _subnet_icon(public)(_label(sn, raw.get(sn.key, {})))
                        subnet_nodes[sn.source_id or sn.key] = node
                        if public:
                            public_nodes.append(node)
            others = []
            for title, types in (
                ("Tabelas de rota", _ROUTE_TABLE),
                ("Network ACLs", _NACL),
                ("Security groups", _SG),
                ("Endpoints", ("aws_vpc_endpoint",)),
                ("Flow logs", ("aws_flow_log",)),
            ):
                group = [e for e in inside if e.terraform_type in types]
                if group:
                    with Cluster(title):
                        others.extend(_group_nodes(group, raw, title.lower()))
        fallback = (list(subnet_nodes.values()) or others)[:1]
        for entry, node in zip(gateways, gateway_nodes, strict=True):
            if entry.terraform_type in ("aws_internet_gateway", "aws_egress_only_internet_gateway"):
                targets = public_nodes or fallback
            elif entry.terraform_type == "aws_nat_gateway":
                own = subnet_nodes.get(raw.get(entry.key, {}).get("SubnetId"))
                targets = [own] if own else fallback
            else:
                targets = fallback
            for target in targets:
                node >> Edge(style="dashed") >> target


def _subnet_icon(public: bool):
    from diagrams.aws.network import PrivateSubnet, PublicSubnet

    return PublicSubnet if public else PrivateSubnet


def _render_overview(path: Path, context: str, entries: list[SelectionEntry], raw: dict) -> None:
    from diagrams import Cluster, Diagram, Edge
    from diagrams.aws.network import VPC

    vpcs = [e for e in entries if e.terraform_type in _VPC]
    vpc_ids = {v.source_id for v in vpcs}
    with Diagram(
        f"{context} — visão geral",
        filename=str(path),
        outformat=list(FORMATS),
        show=False,
        direction="LR",
        graph_attr=_graph_attr("spline"),
    ):
        nodes = {}
        with Cluster(f"Região {context}"):
            for vpc in vpcs:
                members = [e for e in entries if e.vpc_id == vpc.source_id]
                subnets = sum(1 for e in members if e.terraform_type in _SUBNET)
                sgs = sum(1 for e in members if e.terraform_type in _SG)
                cidr = raw.get(vpc.key, {}).get("CidrBlock", "")
                nodes[vpc.source_id] = VPC(f"{_wrap(vpc.name)}\n{cidr}\nsubnets: {subnets}, SGs: {sgs}")
            loose = [e for e in entries if e.vpc_id not in vpc_ids and _visible(e) and e.terraform_type not in _VPC]
            if loose:
                with Cluster("Sem VPC"):
                    by_type: dict[str, list[SelectionEntry]] = defaultdict(list)
                    for e in loose:
                        by_type[e.terraform_type].append(e)
                    for tf_type, group in sorted(by_type.items()):
                        _node_factory(tf_type)(f"{tf_type.removeprefix('aws_')}\n{len(group)}")
        for e in entries:
            if e.terraform_type in _EDGE and e.vpc_id in nodes:
                (
                    _node_factory(e.terraform_type)(_label(e, raw.get(e.key, {})))
                    >> Edge(style="dashed")
                    >> nodes[e.vpc_id]
                )


def _embed_svg_images(svg_path: Path) -> None:
    """O SVG do Graphviz aponta para os ícones dentro do site-packages; embute-os em base64 para portabilidade."""
    if not svg_path.exists():
        return
    text = svg_path.read_text(encoding="utf-8")

    def inline(match: re.Match) -> str:
        attr, href = match.group(1), match.group(2)
        icon = Path(href)
        if not icon.is_file():
            return match.group(0)
        data = base64.b64encode(icon.read_bytes()).decode("ascii")
        return f'{attr}="data:image/png;base64,{data}"'

    svg_path.write_text(re.sub(r'((?:xlink:)?href)="(/[^"]+\.png)"', inline, text), encoding="utf-8")


def graphviz_available() -> bool:
    return shutil.which("dot") is not None


def render_diagrams(run_dir: Path, selection: Selection, raw_by_key: dict[str, dict]) -> dict[str, list[Path]]:
    """Gera os diagramas; devolve ``{contexto: [arquivos png]}``. Falhas viram aviso, nunca interrompem a geração."""
    if not graphviz_available():
        log.warning("Graphviz (dot) não encontrado: diagramas PNG/SVG não gerados (o README mantém o Mermaid).")
        return {}
    out_dir = run_dir / DIAGRAMS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    produced: dict[str, list[Path]] = {}
    for context in selection.contexts():
        entries = selection.for_context(context)
        vpcs = [e for e in entries if e.terraform_type in _VPC]
        if not vpcs:
            continue
        files: list[Path] = []
        targets: list[tuple[Path, SelectionEntry | None]] = [(out_dir / f"{_slug(context)}-overview", None)]
        targets += [(out_dir / f"{_slug(context)}-{_slug(vpc.name)}", vpc) for vpc in vpcs]
        for base, vpc in targets:
            try:
                if vpc is None:
                    _render_overview(base, context, entries, raw_by_key)
                else:
                    _render_vpc(base, context, vpc, entries, raw_by_key)
            except Exception as exc:  # noqa: BLE001 - diagrama é complementar, nunca derruba a geração
                log.warning("Diagrama %s não gerado: %s", base.name, exc)
                continue
            _embed_svg_images(base.with_suffix(".svg"))
            files.append(base.with_suffix(".png"))
        if files:
            produced[context] = files
    return produced
