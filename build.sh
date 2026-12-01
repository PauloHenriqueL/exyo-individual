#!/usr/bin/env bash
# Build do Render. `set -o errexit` é obrigatório: sem ele, uma migration que
# falha ainda publica a versão nova, e o app sobe contra um banco errado.
set -o errexit

pip install --no-cache-dir -r requirements.txt
python manage.py collectstatic --no-input
# `migrate` usa a DATABASE_URL_MIGRACAO (o papel dono): só ele altera tabela e
# cria policy. Ver `core/rls.py`.
python manage.py migrate --no-input
# O portão do isolamento: se a DATABASE_URL da aplicação apontar para um papel
# que ignora o RLS, as policies são decorativas e o deploy para aqui.
python manage.py check --deploy --tag database --fail-level ERROR
