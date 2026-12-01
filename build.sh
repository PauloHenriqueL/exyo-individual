#!/usr/bin/env bash
# Build do Render. `set -o errexit` é obrigatório: sem ele, uma migration que
# falha ainda publica a versão nova, e o app sobe contra um banco errado.
set -o errexit

pip install --no-cache-dir -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
