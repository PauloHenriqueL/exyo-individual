"""O que o prontuário congela não muda nem por SQL cru.

O model já recusa, mas prova que depende só de Python não é prova: um `UPDATE`
de uma view escrita às pressas ou de uma migration mal pensada passaria por
cima. O gatilho vale para qualquer papel, inclusive o dono do banco, que
ignora o RLS mas não ignora gatilho.

- `versao_prontuario`: toda linha nasce assinada.
- `ficha_clinica`: não tem rascunho; cada alteração é uma linha nova.
"""

from django.db import migrations

from core import rls


class Migration(migrations.Migration):
    dependencies = [
        ('prontuario', '0004_rls'),
    ]
    operations = [
        rls.imutavel('versao_prontuario'),
        rls.imutavel('ficha_clinica'),
    ]
