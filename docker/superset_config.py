"""Configuração do Superset para o case (lida pelo container via SUPERSET_CONFIG_PATH)."""
import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]

# Metadados do Superset (usuários, dashboards, datasets) no Postgres, não no SQLite padrão.
SQLALCHEMY_DATABASE_URI = "postgresql+psycopg2://superset:superset@db:5432/superset"

REDIS_URL = "redis://redis:6379"


def _cache(prefixo: str, db: int, timeout: int) -> dict:
    return {
        "CACHE_TYPE": "RedisCache",
        "CACHE_DEFAULT_TIMEOUT": timeout,
        "CACHE_KEY_PREFIX": prefixo,
        "CACHE_REDIS_URL": f"{REDIS_URL}/{db}",
    }


# Cache de metadados e de resultados das consultas no Redis.
# O DATA_CACHE guarda o resultado dos gráficos: o segundo acesso não volta ao banco.
# Cada dataset pode ter o próprio timeout (Edit dataset > Settings > Cache timeout).
CACHE_CONFIG = _cache("superset_meta_", 0, 300)
DATA_CACHE_CONFIG = _cache("superset_data_", 1, 60 * 60 * 24)
FILTER_STATE_CACHE_CONFIG = _cache("superset_filter_", 2, 60 * 60 * 24)
EXPLORE_FORM_DATA_CACHE_CONFIG = _cache("superset_explore_", 3, 60 * 60 * 24)

FEATURE_FLAGS = {
    "DASHBOARD_CROSS_FILTERS": True,
    "ENABLE_TEMPLATE_PROCESSING": True,  # Jinja no SQL dos datasets
}

# Ambiente de demonstração: sem exemplos da Apache, para ficar só o case.
SUPERSET_LOAD_EXAMPLES = False
