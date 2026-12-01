"""Tranca a assinatura ao dono (ver `core/rls.py`).

Quando o aviso de pagamento de um gateway chegar, ele vai precisar atualizar a
assinatura sem psicólogo autenticado. Isso pede uma policy endereçada, como a
do login — não o afrouxamento desta.
"""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('assinaturas', '0001_initial'),
    ]
    operations = [
        *rls.operacoes('assinatura'),
    ]
