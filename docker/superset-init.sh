#!/bin/bash
# Prepara o Superset: tabelas internas, usuário admin, papéis padrão e, na primeira vez,
# o painel, a conexão com o banco, a regra de RLS e os usuários de teste (provisionar.py).
set -e

superset db upgrade

superset fab create-admin \
  --username admin --firstname Admin --lastname Demo \
  --email admin@example.com --password "${ADMIN_PASSWORD}" || true

superset init

python /app/provisionar.py

echo "Superset pronto."
