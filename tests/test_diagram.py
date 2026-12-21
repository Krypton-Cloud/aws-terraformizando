import pytest

from terraformizando.clouds.aws import diagram as aws_diagram
from terraformizando.generate import diagram
from terraformizando.generate.selection import build_selection
from tests.tier1 import discovery

pytestmark = pytest.mark.skipif(not diagram.graphviz_available(), reason="Graphviz (dot) não instalado")


def _render(tmp_path):
    result = discovery()
    selection = build_selection(result)
    raw = {i.key: i.raw for i in result.items if isinstance(i.raw, dict)}
    return diagram.render_diagrams(tmp_path, selection, raw)


def test_overview_and_vpc_diagrams_in_png_and_svg(tmp_path):
    produced = _render(tmp_path)
    assert list(produced) == ["us-east-1"]
    names = sorted(p.name for p in produced["us-east-1"])
    assert names == ["us-east-1-overview.png", "us-east-1-prod.png"]
    for png in produced["us-east-1"]:
        assert png.stat().st_size > 1000
        assert png.with_suffix(".svg").exists()


def test_svg_is_portable(tmp_path):
    produced = _render(tmp_path)
    svg = produced["us-east-1"][0].with_suffix(".svg").read_text()
    assert "data:image/png;base64," in svg
    assert 'href="/' not in svg  # nenhum caminho absoluto do site-packages


def test_missing_graphviz_is_a_warning_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(diagram, "graphviz_available", lambda: False)
    assert _render(tmp_path) == {}


def test_public_subnets_come_from_route_to_internet_gateway():
    result = discovery()
    raw = {i.key: i.raw for i in result.items if isinstance(i.raw, dict)}
    assert aws_diagram.public_subnet_ids("vpc-0aaa1111", raw) == {"subnet-0bbb2222"}


def test_main_route_table_makes_unassociated_subnets_public():
    raw = {
        "rt": {
            "RouteTableId": "rtb-1",
            "VpcId": "vpc-1",
            "Routes": [{"GatewayId": "igw-1"}],
            "Associations": [{"Main": True}],
        },
        "a": {"SubnetId": "subnet-a", "VpcId": "vpc-1"},
        "b": {"SubnetId": "subnet-b", "VpcId": "vpc-1"},
        "rt2": {"RouteTableId": "rtb-2", "VpcId": "vpc-1", "Routes": [], "Associations": [{"SubnetId": "subnet-b"}]},
    }
    assert aws_diagram.public_subnet_ids("vpc-1", raw) == {"subnet-a"}


def test_long_names_are_wrapped_on_separators():
    assert diagram.wrap("krypton_public_us_east_1b") == "krypton_public_\nus_east_1b"
    assert diagram.wrap("web") == "web"
