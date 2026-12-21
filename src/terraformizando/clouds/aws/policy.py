"""Regras de quais operações da AWS a ferramenta pode chamar.

Duas camadas:

* :func:`deny_reason` — regra de **segurança**. Aplicada por um guarda instalado na sessão
  boto3 (:mod:`terraformizando.clouds.aws.guard`): qualquer chamada negada aqui levanta erro antes de
  sair da máquina. Cobre escrita, serviços que exigem habilitação ou cobram, e leitura de
  dados/segredos.
* :func:`discovery_skip_reason` — regra de **relevância** da descoberta genérica. Operações
  permitidas, mas que retornam dados de referência da AWS (catálogos de preços, tipos de
  instância...) ou dados operacionais (eventos, métricas, findings), que não são recursos.
  Essas operações são registradas como "ignoradas" com o motivo, nunca escondidas.
"""

from __future__ import annotations

READ_VERBS = ("List", "Describe", "Get")

# Serviços de identidade usados pelo próprio fluxo de autenticação (SSO). Não são recursos do
# cliente e ficam fora do guarda; a descoberta também nunca os varre.
AUTH_SERVICES = frozenset({"sso", "sso-oidc"})

# Chamadas permitidas mesmo fora da regra geral.
EXPLICIT_ALLOW = frozenset({("sts", "GetCallerIdentity"), ("iam", "GetAccountPasswordPolicy")})

# Serviços bloqueados: exigem habilitação na conta, cobram por chamada ou são de faturamento.
BLOCKED_SERVICES: dict[str, str] = {
    "config": "AWS Config exige habilitação e gera custo",
    "resource-explorer-2": "Resource Explorer exige habilitação na conta",
    "cloudcontrol": "Cloud Control fora do escopo (decisão A-08, ver D-09)",
    "ce": "Cost Explorer cobra por chamada",
    "cur": "Relatórios de custo/faturamento",
    "bcm-data-exports": "Faturamento",
    "bcm-dashboards": "Faturamento",
    "bcm-pricing-calculator": "Faturamento",
    "bcm-recommended-actions": "Faturamento",
    "billing": "Faturamento",
    "billingconductor": "Faturamento",
    "budgets": "Faturamento; possível cobrança por chamada (a verificar)",
    "freetier": "Faturamento",
    "invoicing": "Faturamento",
    "pricing": "Catálogo de preços da AWS (dado de referência)",
    "pricing-plan-manager": "Faturamento",
    "taxsettings": "Dados fiscais (pessoais)",
    "applicationcostprofiler": "Faturamento",
    "savingsplans": "Faturamento",
    "geo-maps": "Location Service cobra por requisição",
    "geo-places": "Location Service cobra por requisição",
    "geo-routes": "Location Service cobra por requisição",
}

# Operações de leitura que expõem dados ou segredos, ou que cobram por chamada.
BLOCKED_OPERATIONS: dict[tuple[str, str], str] = {
    ("secretsmanager", "GetSecretValue"): "valor de segredo",
    ("secretsmanager", "BatchGetSecretValue"): "valor de segredo",
    ("secretsmanager", "GetRandomPassword"): "gera senha",
    ("ssm", "GetParameter"): "pode descriptografar valor",
    ("ssm", "GetParameters"): "pode descriptografar valor",
    ("ssm", "GetParametersByPath"): "pode descriptografar valor",
    ("ssm", "GetParameterHistory"): "pode descriptografar valor",
    ("cloudwatch", "GetMetricData"): "cobrado por chamada",
    ("cloudwatch", "GetMetricStatistics"): "cobrado por chamada",
    ("cloudwatch", "GetMetricWidgetImage"): "cobrado por chamada",
    ("cloudwatch", "GetMetricStream"): "dado operacional",
    ("logs", "GetLogEvents"): "conteúdo de logs",
    ("logs", "GetLogRecord"): "conteúdo de logs",
    ("logs", "GetQueryResults"): "conteúdo de logs",
    ("cloudtrail", "LookupEvents"): "eventos de auditoria (dado operacional)",
    ("dynamodb", "GetItem"): "dados de tabela",
    ("dynamodb", "BatchGetItem"): "dados de tabela",
    ("kinesis", "GetRecords"): "dados de stream",
    ("kinesis", "GetShardIterator"): "dados de stream",
    ("lambda", "GetFunction"): "retorna URL de download do código",
    ("account", "GetContactInformation"): "dados pessoais",
    ("account", "GetAlternateContact"): "dados pessoais",
}

# Fragmentos de nome que indicam leitura de segredo, credencial ou conteúdo.
BLOCKED_FRAGMENTS = (
    "SecretValue",
    "Decrypt",
    "Token",
    "Credential",
    "Password",
    "GetObject",
    "Download",
    "Presigned",
    "SignedUrl",
    "Export",
)


def is_read_verb(operation: str) -> bool:
    return operation.startswith(READ_VERBS)


def deny_reason(service: str, operation: str) -> str | None:
    """Retorna o motivo do bloqueio de segurança, ou ``None`` se a chamada é permitida."""
    if (service, operation) in EXPLICIT_ALLOW:
        return None
    if service in BLOCKED_SERVICES:
        return BLOCKED_SERVICES[service]
    if not is_read_verb(operation):
        return "operação que não é de leitura"
    if service == "sts":
        return "STS: somente GetCallerIdentity é permitido"
    if (service, operation) in BLOCKED_OPERATIONS:
        return BLOCKED_OPERATIONS[(service, operation)]
    for fragment in BLOCKED_FRAGMENTS:
        if fragment in operation:
            return f"leitura sensível ('{fragment}')"
    return None


# --- Relevância da descoberta genérica -------------------------------------------------------

# Serviços que não contêm recursos de infraestrutura do cliente: autenticação, data plane,
# runtimes, suporte, parceiros/marketplace.
DISCOVERY_SKIP_SERVICES: dict[str, str] = {
    "sts": "autenticação",
    "mturk": "Mechanical Turk descontinuado; contém saldo financeiro",
    "compute-optimizer": "recomendações (exige adesão)",
    "compute-optimizer-automation": "recomendações (exige adesão)",
    "sso": "autenticação",
    "sso-oidc": "autenticação",
    "signin": "autenticação",
    "account": "dados de contato da conta",
    "support": "suporte (requer plano pago)",
    "supportauthz": "suporte",
    "controlcatalog": "catálogo de referência da AWS",
    "artifact": "relatórios de conformidade da AWS",
    "sustainability": "dados de emissões",
    "resourcegroupstaggingapi": "usado só na verificação cruzada",
    "apigatewaymanagementapi": "data plane",
    "cloudsearchdomain": "data plane",
    "cloudfront-keyvaluestore": "data plane",
    "dynamodbstreams": "data plane",
    "ebs": "data plane (EBS direct)",
    "ec2-instance-connect": "data plane",
    "keyspacesstreams": "data plane",
    "personalize-events": "data plane",
    "ssm-guiconnect": "data plane",
    "workmailmessageflow": "data plane",
    "kinesis-video-media": "data plane",
    "kinesis-video-archived-media": "data plane",
    "kinesis-video-signaling": "data plane",
    "kinesis-video-webrtc-storage": "data plane",
    "qldb-session": "data plane",
    "iot-jobs-data": "data plane",
    "route53-recovery-cluster": "data plane",
}

DISCOVERY_SKIP_SERVICE_SUFFIXES = ("-runtime", "-data")
DISCOVERY_SKIP_SERVICE_PREFIXES = ("partnercentral-", "marketplace-")

# Fragmentos de nome de operação que indicam dado de referência da AWS ou dado operacional.
REFERENCE_FRAGMENTS = (
    "Offering",
    "Price",
    "Pricing",
    "InstanceType",
    "EngineVersion",
    "Versions",
    "Available",
    "Orderable",
    "Regions",
    "AvailabilityZones",
    "SolutionStacks",
    "PlatformBranches",
    "Blueprints",
    "Bundles",
    "Events",
    "EventCategories",
    "Findings",
    "History",
    "Recommendations",
    "Statistics",
    "Metrics",
    "UsageTotals",
    "UsageReport",
    "Quota",
    "Limits",
    "IdFormat",
)

REFERENCE_OPERATIONS: dict[tuple[str, str], str] = {
    ("ec2", "DescribeVpcEndpointServices"): "lista serviços de endpoint da AWS",
    ("ec2", "DescribeTags"): "duplica as tags dos recursos",
    ("ec2", "DescribeAccountAttributes"): "atributos fixos da conta",
    ("rds", "DescribeCertificates"): "certificados CA da AWS",
    ("rds", "DescribeSourceRegions"): "dado de referência",
    # Catálogos públicos da AWS observados em conta real (2026-11-09): não são recursos da conta.
    ("securityhub", "ListSecurityControlDefinitions"): "catálogo de controles da AWS",
    ("sso-admin", "ListApplicationProviders"): "catálogo de provedores da AWS",
    ("pinpoint-sms-voice-v2", "DescribeNotifyTemplates"): "modelos da AWS",
    ("pinpoint-sms-voice-v2", "ListNotifyCountries"): "dado de referência",
    ("pinpoint-sms-voice-v2", "DescribeRegistrationTypeDefinitions"): "dado de referência",
    ("pinpoint-sms-voice-v2", "DescribeRegistrationFieldDefinitions"): "dado de referência",
    ("pinpoint-sms-voice-v2", "DescribeRegistrationSectionDefinitions"): "dado de referência",
    ("logs", "DescribeConfigurationTemplates"): "modelos da AWS",
    ("route53", "ListGeoLocations"): "dado de referência",
    ("route53", "GetCheckerIpRanges"): "IPs dos health checkers da AWS",
    ("service-quotas", "ListServices"): "catálogo de serviços",
    ("uxc", "ListServices"): "catálogo de serviços",
    ("route53-recovery-readiness", "ListRules"): "regras da AWS",
    ("ram", "ListPermissions"): "permissões gerenciadas da AWS",
    ("ram", "ListResourceTypes"): "dado de referência",
    ("bedrock", "ListFoundationModels"): "catálogo de modelos da AWS",
    ("polly", "DescribeVoices"): "catálogo de vozes",
    ("dms", "DescribeApplicableIndividualAssessments"): "dado de referência",
    ("dms", "DescribeEndpointTypes"): "dado de referência",
    ("dms", "DescribeEndpointSettings"): "dado de referência",
    ("emr", "ListReleaseLabels"): "versões do EMR",
    ("glue", "ListConnectionTypes"): "dado de referência",
    ("elasticache", "DescribeServiceUpdates"): "atualizações publicadas pela AWS",
    ("translate", "ListLanguages"): "dado de referência",
    ("route53resolver", "ListFirewallRuleTypes"): "dado de referência",
    ("ec2", "GetVpnConnectionDeviceTypes"): "dado de referência",
    ("codebuild", "ListBuilds"): "histórico de execuções",
    ("codebuild", "ListCuratedEnvironmentImages"): "imagens da AWS",
    ("fis", "ListActions"): "catálogo de ações da AWS",
    ("fis", "ListTargetResourceTypes"): "dado de referência",
    ("elbv2", "DescribeSSLPolicies"): "políticas da AWS",
    ("elb", "DescribeLoadBalancerPolicyTypes"): "políticas da AWS",
    ("gamelift", "ListLocations"): "dado de referência",
    ("customer-profiles", "ListProfileObjectTypeTemplates"): "modelos da AWS",
    ("eks", "ListAccessPolicies"): "políticas da AWS",
    ("codestar-notifications", "ListEventTypes"): "dado de referência",
    ("outposts", "ListCatalogItems"): "catálogo da AWS",
    ("autoscaling", "DescribeMetricCollectionTypes"): "dado de referência",
    ("autoscaling", "DescribeAdjustmentTypes"): "dado de referência",
    ("autoscaling", "DescribeLifecycleHookTypes"): "dado de referência",
    ("autoscaling", "DescribeTerminationPolicyTypes"): "dado de referência",
    ("autoscaling", "DescribeScalingProcessTypes"): "dado de referência",
    ("autoscaling", "DescribeAutoScalingNotificationTypes"): "dado de referência",
    ("amplifybackend", "ListS3Buckets"): "duplica s3:ListBuckets",
    ("iam", "GetAccountAuthorizationDetails"): "duplica as listagens do catálogo IAM (lenta)",
    ("glue", "ListFormTypes"): "tipos da AWS",
    ("glue", "ListAssetTypes"): "tipos da AWS",
    ("sagemaker", "ListModelMetadata"): "catálogo de modelos da AWS",
    ("appflow", "ListConnectors"): "conectores da AWS",
    ("mq", "DescribeBrokerInstanceOptions"): "dado de referência",
    ("mq", "DescribeBrokerEngineTypes"): "dado de referência",
    ("transfer", "ListSecurityPolicies"): "políticas da AWS",
    ("backup", "GetSupportedResourceTypes"): "dado de referência",
    ("backup", "ListBackupPlanTemplates"): "modelos da AWS",
    ("rds", "DescribeAccountAttributes"): "cotas da conta",
    ("dms", "DescribeAccountAttributes"): "cotas da conta",
    ("notifications", "ListManagedNotificationConfigurations"): "configurações gerenciadas pela AWS",
    ("ssm", "GetInventorySchema"): "dado de referência",
    ("ssm", "GetInventory"): "dados de inventário das instâncias, não recursos",
    ("directconnect", "DescribeLocations"): "dado de referência",
    ("ssm-quicksetup", "ListQuickSetupTypes"): "dado de referência",
    ("qbusiness", "ListPluginTypeMetadata"): "dado de referência",
    ("inspector2", "ListAccountPermissions"): "permissões da identidade",
    ("resiliencehub", "ListSuggestedResiliencyPolicies"): "políticas sugeridas pela AWS",
    ("lightsail", "GetContainerServicePowers"): "dado de referência",
    ("lightsail", "GetLoadBalancerTlsPolicies"): "políticas da AWS",
    ("customer-profiles", "ListRecommenderRecipes"): "dado de referência",
    ("signer", "ListSigningPlatforms"): "dado de referência",
    ("athena", "ListApplicationDPUSizes"): "dado de referência",
    ("ssm-sap", "ListConfigurationCheckDefinitions"): "dado de referência",
    ("apigateway", "GetSdkTypes"): "dado de referência",
    ("dax", "DescribeDefaultParameters"): "dado de referência",
    ("codepipeline", "ListRuleTypes"): "dado de referência",
    ("securityagent", "ListSecurityRequirementPacks"): "catálogo da AWS",
    ("observabilityadmin", "ListResourceTelemetry"): "estado operacional, não recursos",
    ("cloudtrail", "ListPublicKeys"): "chaves públicas da AWS",
    ("personalize", "ListRecipes"): "receitas da AWS",
    ("launch-wizard", "ListWorkloads"): "catálogo da AWS",
    ("cloudformation", "ListStacks"): "duplica DescribeStacks e inclui pilhas já excluídas",
}

# Parâmetros aplicados a operações genéricas cujo retorno sem filtro inclui recursos públicos
# da AWS ou de terceiros (milhares de AMIs públicas, por exemplo).
GENERIC_PARAM_OVERRIDES: dict[tuple[str, str], dict] = {
    ("ec2", "DescribeImages"): {"Owners": ["self"]},
    ("ec2", "DescribeSnapshots"): {"OwnerIds": ["self"]},
    ("ec2", "DescribeFpgaImages"): {"Owners": ["self"]},
    ("iam", "ListPolicies"): {"Scope": "Local"},
    ("ssm", "ListDocuments"): {"Filters": [{"Key": "Owner", "Values": ["Self"]}]},
    ("appstream", "DescribeImages"): {"Type": "PRIVATE"},
    ("bedrock", "ListInferenceProfiles"): {"typeEquals": "APPLICATION"},
    ("codepipeline", "ListActionTypes"): {"actionOwnerFilter": "Custom"},
}


def service_skip_reason(service: str) -> str | None:
    if service in BLOCKED_SERVICES:
        return BLOCKED_SERVICES[service]
    if service in DISCOVERY_SKIP_SERVICES:
        return DISCOVERY_SKIP_SERVICES[service]
    if service.endswith(DISCOVERY_SKIP_SERVICE_SUFFIXES) or "runtime" in service:
        return "data plane / runtime"
    if service.startswith(DISCOVERY_SKIP_SERVICE_PREFIXES):
        return "parceiros / marketplace"
    return None


def discovery_skip_reason(service: str, operation: str) -> str | None:
    """Motivo para a descoberta genérica não chamar a operação (segurança ou relevância)."""
    reason = deny_reason(service, operation)
    if reason:
        return reason
    if (service, operation) in REFERENCE_OPERATIONS:
        return REFERENCE_OPERATIONS[(service, operation)]
    for fragment in REFERENCE_FRAGMENTS:
        if fragment in operation:
            return f"dado de referência/operacional ('{fragment}')"
    return None
