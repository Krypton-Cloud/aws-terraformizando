# 10 - Cobertura de serviços

> Gerado por `iscribe catalog --markdown > docs/10-cobertura.md`. Não edite à mão:
> `tests/test_matrix.py` falha se este arquivo divergir do catálogo.

A cobertura tem duas camadas:

- **Descoberta** (Fase 1): todos os serviços do boto3 são varridos com as operações de leitura
  sem parâmetros obrigatórios permitidas pela lista de bloqueio (`clouds/aws/policy.py`). O que não está
  no catálogo aparece como ❓ **Não classificado**, com o ARN ou ID que a API devolveu. Os tipos do
  catálogo abaixo são **identificados**: têm ID, nome, ARN, tags e tipo Terraform conhecidos.
- **Conversão** (Fase 2+): só os tiers com conversor geram Terraform. Os demais tipos do catálogo aparecem como
  ❌ **Não convertível** no relatório até o tier ser entregue (A-11).

## Resumo

| Tier | Tema | Serviços | Tipos | Recursos Terraform | Status |
|---|---|---|---|---|---|
| 1 | Rede | 1 | 19 | 26 | ✅ converte |
| 2 | Computação | 4 | 18 | 18 | 🔎 identifica, conversor pendente |
| 3 | Identidade e segurança | 6 | 24 | 22 | 🔎 identifica, conversor pendente |
| 4 | Dados e armazenamento | 6 | 21 | 21 | 🔎 identifica, conversor pendente |
| 5 | Serverless e integração | 8 | 29 | 29 | 🔎 identifica, conversor pendente |
| 6 | Containers | 3 | 10 | 10 | 🔎 identifica, conversor pendente |
| 7 | DNS e borda | 3 | 12 | 12 | 🔎 identifica, conversor pendente |
| 8 | Observabilidade e governança | 4 | 10 | 10 | 🔎 identifica, conversor pendente |
| **Total** | | **33** | **143** | **148** | 26 convertidos, 17 validados em conta real |

## Tier 1 — Rede (✅ converte)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| ec2 | `customer_gateway` | `aws_customer_gateway` | regional | ⏳ só testes |  |
| ec2 | `dhcp_options` | `aws_vpc_dhcp_options` | regional | ✅ |  |
| ec2 | `egress_only_internet_gateway` | `aws_egress_only_internet_gateway` | regional | ⏳ só testes |  |
| ec2 | `eip` | `aws_eip` | regional | ✅ |  |
| ec2 | `flow_log` | `aws_flow_log` | regional | ✅ |  |
| ec2 | `internet_gateway` | `aws_internet_gateway` | regional | ✅ |  |
| ec2 | `managed_prefix_list` | `aws_ec2_managed_prefix_list` | regional | ⏳ só testes |  |
| ec2 | `nat_gateway` | `aws_nat_gateway` | regional | ✅ |  |
| ec2 | `network_acl` | `aws_network_acl` (padrão da AWS: `aws_default_network_acl`) | regional | ✅ `aws_default_network_acl` |  |
| ec2 | `route_table` | `aws_route_table` (padrão da AWS: `aws_default_route_table`) | regional | ✅ |  |
| ec2 | `security_group` | `aws_security_group` (padrão da AWS: `aws_default_security_group`) | regional | ✅ |  |
| ec2 | `subnet` | `aws_subnet` (padrão da AWS: `aws_default_subnet`) | regional | ✅ |  |
| ec2 | `transit_gateway` | `aws_ec2_transit_gateway` | regional | ⏳ só testes |  |
| ec2 | `transit_gateway_vpc_attachment` | `aws_ec2_transit_gateway_vpc_attachment` | regional | ⏳ só testes |  |
| ec2 | `vpc` | `aws_vpc` (padrão da AWS: `aws_default_vpc`) | regional | ✅ |  |
| ec2 | `vpc_endpoint` | `aws_vpc_endpoint` | regional | ✅ |  |
| ec2 | `vpc_peering_connection` | `aws_vpc_peering_connection` | regional | ⏳ só testes |  |
| ec2 | `vpn_connection` | `aws_vpn_connection` | regional | ⏳ só testes |  |
| ec2 | `vpn_gateway` | `aws_vpn_gateway` | regional | ⏳ só testes |  |
| — | `(derivado)` | `aws_route_table_association` | regional | ✅ | Uma por associação explícita de subnet/gateway da route table. |
| — | `(derivado)` | `aws_vpc_dhcp_options_association` | regional | ✅ | Uma por VPC com DHCP options do cliente. |

## Tier 2 — Computação (🔎 identifica, conversor pendente)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| autoscaling | `auto_scaling_group` | `aws_autoscaling_group` | regional | — |  |
| autoscaling | `launch_configuration` | `aws_launch_configuration` | regional | — |  |
| autoscaling | `scaling_policy` | `aws_autoscaling_policy` | regional | — |  |
| autoscaling | `scheduled_action` | `aws_autoscaling_schedule` | regional | — |  |
| ec2 | `ami` | `aws_ami` | regional | — |  |
| ec2 | `ebs_encryption_by_default` | `aws_ebs_encryption_by_default` | regional | — |  |
| ec2 | `ebs_snapshot` | `aws_ebs_snapshot` | regional | — |  |
| ec2 | `instance` | `aws_instance` | regional | — |  |
| ec2 | `key_pair` | `aws_key_pair` | regional | — |  |
| ec2 | `launch_template` | `aws_launch_template` | regional | — |  |
| ec2 | `network_interface` | `aws_network_interface` | regional | — | ENIs criadas por serviços (Lambda, ELB, RDS...) ficam como somente referência. |
| ec2 | `placement_group` | `aws_placement_group` | regional | — |  |
| ec2 | `volume` | `aws_ebs_volume` | regional | — |  |
| elb | `classic_load_balancer` | `aws_elb` | regional | — |  |
| elbv2 | `listener` | `aws_lb_listener` | regional | — |  |
| elbv2 | `listener_rule` | `aws_lb_listener_rule` | regional | — |  |
| elbv2 | `load_balancer` | `aws_lb` | regional | — |  |
| elbv2 | `target_group` | `aws_lb_target_group` | regional | — |  |

## Tier 3 — Identidade e segurança (🔎 identifica, conversor pendente)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| acm | `certificate` | `aws_acm_certificate` | regional | — |  |
| iam | `account_password_policy` | `aws_iam_account_password_policy` | global | — |  |
| iam | `group` | `aws_iam_group` | global | — |  |
| iam | `group_policy_attachment` | `aws_iam_group_policy_attachment` | global | — |  |
| iam | `instance_profile` | `aws_iam_instance_profile` | global | — |  |
| iam | `openid_connect_provider` | `aws_iam_openid_connect_provider` | global | — |  |
| iam | `policy` | `aws_iam_policy` | global | — |  |
| iam | `role` | `aws_iam_role` (padrão da AWS: `aws_iam_service_linked_role`) | global | — |  |
| iam | `role_policy` | `aws_iam_role_policy` | global | — |  |
| iam | `role_policy_attachment` | `aws_iam_role_policy_attachment` | global | — |  |
| iam | `saml_provider` | `aws_iam_saml_provider` | global | — |  |
| iam | `server_certificate` | `aws_iam_server_certificate` | global | — |  |
| iam | `user` | `aws_iam_user` | global | — |  |
| iam | `user_policy_attachment` | `aws_iam_user_policy_attachment` | global | — |  |
| kms | `alias` | `aws_kms_alias` | regional | — |  |
| kms | `key` | `aws_kms_key` | regional | — | Chaves gerenciadas pela AWS são identificadas pelo alias alias/aws/* (enriquecimento na Fase 2). |
| secretsmanager | `secret` | `aws_secretsmanager_secret` | regional | — | Segredos criados por serviços (ex. RDS) ficam como somente referência. |
| ssm | `parameter` | `aws_ssm_parameter` | regional | — |  |
| wafv2 | `ip_set_cloudfront` | `aws_wafv2_ip_set` | global | — |  |
| wafv2 | `ip_set_regional` | `aws_wafv2_ip_set` | regional | — |  |
| wafv2 | `rule_group_cloudfront` | `aws_wafv2_rule_group` | global | — |  |
| wafv2 | `rule_group_regional` | `aws_wafv2_rule_group` | regional | — |  |
| wafv2 | `web_acl_cloudfront` | `aws_wafv2_web_acl` | global | — |  |
| wafv2 | `web_acl_regional` | `aws_wafv2_web_acl` | regional | — |  |

## Tier 4 — Dados e armazenamento (🔎 identifica, conversor pendente)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| backup | `plan` | `aws_backup_plan` | regional | — |  |
| backup | `selection` | `aws_backup_selection` | regional | — |  |
| backup | `vault` | `aws_backup_vault` | regional | — |  |
| dynamodb | `table` | `aws_dynamodb_table` | regional | — |  |
| efs | `access_point` | `aws_efs_access_point` | regional | — |  |
| efs | `file_system` | `aws_efs_file_system` | regional | — |  |
| efs | `mount_target` | `aws_efs_mount_target` | regional | — |  |
| elasticache | `cache_cluster` | `aws_elasticache_cluster` | regional | — |  |
| elasticache | `parameter_group` | `aws_elasticache_parameter_group` | regional | — |  |
| elasticache | `replication_group` | `aws_elasticache_replication_group` | regional | — |  |
| elasticache | `serverless_cache` | `aws_elasticache_serverless_cache` | regional | — |  |
| elasticache | `subnet_group` | `aws_elasticache_subnet_group` | regional | — |  |
| rds | `db_cluster` | `aws_rds_cluster` | regional | — | Inclui clusters Neptune e DocumentDB (mesma API); separados por Engine na conversão. |
| rds | `db_cluster_parameter_group` | `aws_rds_cluster_parameter_group` | regional | — |  |
| rds | `db_instance` | `aws_db_instance` | regional | — |  |
| rds | `db_option_group` | `aws_db_option_group` | regional | — |  |
| rds | `db_parameter_group` | `aws_db_parameter_group` | regional | — |  |
| rds | `db_snapshot` | `aws_db_snapshot` | regional | — |  |
| rds | `db_subnet_group` | `aws_db_subnet_group` | regional | — |  |
| s3 | `bucket` | `aws_s3_bucket` | global | — | Listado uma vez (global) e atribuído à região de cada bucket. |
| s3 | `directory_bucket` | `aws_s3_directory_bucket` | regional | — |  |

## Tier 5 — Serverless e integração (🔎 identifica, conversor pendente)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| apigateway | `api_key` | `aws_api_gateway_api_key` | regional | — |  |
| apigateway | `domain_name` | `aws_api_gateway_domain_name` | regional | — |  |
| apigateway | `rest_api` | `aws_api_gateway_rest_api` | regional | — |  |
| apigateway | `stage` | `aws_api_gateway_stage` | regional | — |  |
| apigateway | `usage_plan` | `aws_api_gateway_usage_plan` | regional | — |  |
| apigateway | `vpc_link` | `aws_api_gateway_vpc_link` | regional | — |  |
| apigatewayv2 | `api` | `aws_apigatewayv2_api` | regional | — |  |
| apigatewayv2 | `domain_name` | `aws_apigatewayv2_domain_name` | regional | — |  |
| apigatewayv2 | `stage` | `aws_apigatewayv2_stage` | regional | — |  |
| apigatewayv2 | `vpc_link` | `aws_apigatewayv2_vpc_link` | regional | — |  |
| events | `api_destination` | `aws_cloudwatch_event_api_destination` | regional | — |  |
| events | `archive` | `aws_cloudwatch_event_archive` | regional | — |  |
| events | `connection` | `aws_cloudwatch_event_connection` | regional | — |  |
| events | `event_bus` | `aws_cloudwatch_event_bus` | regional | — |  |
| events | `rule` | `aws_cloudwatch_event_rule` | regional | — |  |
| events | `target` | `aws_cloudwatch_event_target` | regional | — |  |
| lambda | `alias` | `aws_lambda_alias` | regional | — |  |
| lambda | `event_source_mapping` | `aws_lambda_event_source_mapping` | regional | — |  |
| lambda | `function` | `aws_lambda_function` | regional | — | Variáveis de ambiente têm os valores removidos antes de gravar em disco. |
| lambda | `function_url` | `aws_lambda_function_url` | regional | — |  |
| lambda | `layer` | `aws_lambda_layer_version` | regional | — |  |
| scheduler | `schedule` | `aws_scheduler_schedule` | regional | — |  |
| scheduler | `schedule_group` | `aws_scheduler_schedule_group` | regional | — |  |
| sns | `platform_application` | `aws_sns_platform_application` | regional | — |  |
| sns | `subscription` | `aws_sns_topic_subscription` | regional | — |  |
| sns | `topic` | `aws_sns_topic` | regional | — |  |
| sqs | `queue` | `aws_sqs_queue` | regional | — |  |
| stepfunctions | `activity` | `aws_sfn_activity` | regional | — |  |
| stepfunctions | `state_machine` | `aws_sfn_state_machine` | regional | — |  |

## Tier 6 — Containers (🔎 identifica, conversor pendente)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| ecr | `repository` | `aws_ecr_repository` | regional | — |  |
| ecs | `capacity_provider` | `aws_ecs_capacity_provider` | regional | — |  |
| ecs | `cluster` | `aws_ecs_cluster` | regional | — |  |
| ecs | `service` | `aws_ecs_service` | regional | — |  |
| ecs | `task_definition` | `aws_ecs_task_definition` | regional | — |  |
| eks | `access_entry` | `aws_eks_access_entry` | regional | — |  |
| eks | `addon` | `aws_eks_addon` | regional | — |  |
| eks | `cluster` | `aws_eks_cluster` | regional | — |  |
| eks | `fargate_profile` | `aws_eks_fargate_profile` | regional | — |  |
| eks | `node_group` | `aws_eks_node_group` | regional | — |  |

## Tier 7 — DNS e borda (🔎 identifica, conversor pendente)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| cloudfront | `cache_policy` | `aws_cloudfront_cache_policy` | global | — |  |
| cloudfront | `distribution` | `aws_cloudfront_distribution` | global | — |  |
| cloudfront | `function` | `aws_cloudfront_function` | global | — |  |
| cloudfront | `origin_access_control` | `aws_cloudfront_origin_access_control` | global | — |  |
| cloudfront | `origin_access_identity` | `aws_cloudfront_origin_access_identity` | global | — |  |
| cloudfront | `origin_request_policy` | `aws_cloudfront_origin_request_policy` | global | — |  |
| cloudfront | `response_headers_policy` | `aws_cloudfront_response_headers_policy` | global | — |  |
| route53 | `health_check` | `aws_route53_health_check` | global | — |  |
| route53 | `hosted_zone` | `aws_route53_zone` | global | — |  |
| route53 | `record` | `aws_route53_record` | global | — |  |
| route53resolver | `resolver_endpoint` | `aws_route53_resolver_endpoint` | regional | — |  |
| route53resolver | `resolver_rule` | `aws_route53_resolver_rule` | regional | — |  |

## Tier 8 — Observabilidade e governança (🔎 identifica, conversor pendente)

| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |
|---|---|---|---|---|---|
| cloudtrail | `trail` | `aws_cloudtrail` | regional | — |  |
| cloudwatch | `composite_alarm` | `aws_cloudwatch_composite_alarm` | regional | — |  |
| cloudwatch | `dashboard` | `aws_cloudwatch_dashboard` | regional | — |  |
| cloudwatch | `metric_alarm` | `aws_cloudwatch_metric_alarm` | regional | — |  |
| logs | `log_group` | `aws_cloudwatch_log_group` | regional | — |  |
| logs | `metric_filter` | `aws_cloudwatch_log_metric_filter` | regional | — |  |
| ssm | `association` | `aws_ssm_association` | regional | — |  |
| ssm | `document` | `aws_ssm_document` | regional | — |  |
| ssm | `maintenance_window` | `aws_ssm_maintenance_window` | regional | — |  |
| ssm | `patch_baseline` | `aws_ssm_patch_baseline` | regional | — |  |
