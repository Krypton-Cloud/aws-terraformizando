from botocore.config import Config

#: Configuração padrão de todos os clientes: retries adaptativos e timeouts curtos.
#: Medido em conta real (2026-11-09): com 8 tentativas e connect_timeout=5, um endpoint inexistente
#: custava ~90 s por operação. 5 tentativas mantêm a tolerância a throttling com metade da espera.
BOTO_CONFIG = Config(
    retries={"mode": "adaptive", "max_attempts": 5},
    connect_timeout=3,
    read_timeout=30,
    user_agent_appid="terraformizando",
)
