"""Camada do Azure (docs/11-multicloud.md, fase M1: descoberta).

Autenticação pela credencial do Azure CLI (``az login``) ou por device code (A-30); descoberta pelo
Azure Resource Graph, que é gratuito e não exige habilitar nada na subscription (A-32). Toda chamada
passa pelo pipeline de ``http.ArmClient``, com a trava de somente leitura de ``guard``.
"""

ARM_ENDPOINT = "https://management.azure.com"
ARM_SCOPE = "https://management.azure.com/.default"

#: Versões das APIs REST usadas (todas GA).
API_SUBSCRIPTIONS = "2022-12-01"
API_RESOURCE_GRAPH = "2021-03-01"
