#!/bin/bash
# Prepara o Superset: tabelas internas, usuário admin, papéis padrão e a conexão com o banco de dados.
set -e

superset db upgrade

superset fab create-admin \
  --username admin --firstname Admin --lastname Demo \
  --email admin@example.com --password "${ADMIN_PASSWORD}" || true

superset init

# Já deixa cadastrada a conexão com o banco analítico (Data > Databases).
superset set-database-uri \
  --database_name "IDEB (Postgres)" \
  --uri "postgresql+psycopg2://dados:dados@db:5432/dados" || true

echo "Superset pronto."
