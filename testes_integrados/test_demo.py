"""A base de demonstração: precisa nascer, e nascer de novo por cima da anterior."""

from datetime import date
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from financeiro import servicos_caixa
from financeiro.models import BaixaDeDespesa, Despesa, RecebimentoExterno, ReceitaExterna

EMAIL_DEMO = 'demo@exemplo.com.br'


@override_settings(DEBUG=True)
class BaseDeDemonstracao(TestCase):
    def test_mostra_o_fluxo_de_caixa_e_se_recria(self):
        call_command('popular_demo', stdout=StringIO())
        # Recriar apaga o que tem baixa: a ordem da limpeza precisa respeitar
        # os `PROTECT` do financeiro.
        call_command('popular_demo', '--recriar', stdout=StringIO())

        demo = get_user_model().objects.get(email=EMAIL_DEMO)
        self.assertTrue(Despesa.objetos.do(demo).filter(mensal=True).exists())
        self.assertTrue(BaixaDeDespesa.objetos.do(demo).exists())
        self.assertEqual(ReceitaExterna.objetos.do(demo).count(), 2)
        self.assertTrue(RecebimentoExterno.objetos.do(demo).exists())

        hoje = date.today()
        deste_mes = servicos_caixa.fluxo_do_ano(demo, hoje.year)[hoje.month - 1]
        self.assertGreater(deste_mes.a_pagar, Decimal('0.00'))
        self.assertGreater(deste_mes.a_receber, Decimal('0.00'))
