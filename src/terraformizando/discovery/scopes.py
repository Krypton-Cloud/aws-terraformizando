"""Quais serviços/operações são globais e em que região de endpoint são consultados."""

from __future__ import annotations

# Serviço global -> região do endpoint usada para a consulta (partição "aws").
GLOBAL_SERVICES: dict[str, str] = {
    "iam": "us-east-1",
    "route53": "us-east-1",
    "route53domains": "us-east-1",
    "cloudfront": "us-east-1",
    "organizations": "us-east-1",
    "shield": "us-east-1",
    "waf": "us-east-1",
    "globalaccelerator": "us-west-2",
    "networkmanager": "us-west-2",
    "route53-recovery-control-config": "us-west-2",
    "route53-recovery-readiness": "us-west-2",
    "notificationscontacts": "us-east-1",
    "chatbot": "us-east-1",
}

#: Região usada para entradas do catálogo marcadas como ``scope: global`` em serviços regionais
#: (ex.: S3 ListBuckets, WAFv2 escopo CLOUDFRONT).
GLOBAL_ENTRY_REGION = "us-east-1"


def is_global_service(service: str) -> bool:
    return service in GLOBAL_SERVICES
