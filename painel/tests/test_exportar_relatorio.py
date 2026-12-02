"""Relatório da clínica em PDF e DOCX, com os números da tela."""

from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from docx import Document

from agenda.models import Sessao
from pacientes.models import Paciente


class ExportarRelatorio(TestCase):
    def setUp(self):
        self.ana = get_user_model().objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza',
            valor_sessao_padrao=Decimal('200.00'))
        paciente = Paciente.todos.create(psicologo=self.ana, nome_completo='Joana Prado')
        Sessao.todos.create(
            psicologo=self.ana, caso=paciente.caso_individual, duracao_min=50,
            inicio=timezone.make_aware(datetime.combine(date.today(), time(10))),
            valor=Decimal('200'), status='realizada')
        self.client.force_login(self.ana)

    def _baixar(self, formato):
        return self.client.get(reverse('exportar_relatorio', args=[formato]))

    def test_pdf_baixa_como_anexo(self):
        resposta = self._baixar('pdf')
        self.assertEqual(resposta['Content-Type'], 'application/pdf')
        self.assertIn('attachment', resposta['Content-Disposition'])
        self.assertIn(f'relatorio-da-clinica-{date.today():%Y-%m-%d}.pdf',
                      resposta['Content-Disposition'])
        self.assertTrue(resposta.content.startswith(b'%PDF'))

    def test_docx_traz_os_indicadores_e_os_meses(self):
        resposta = self._baixar('docx')
        self.assertIn('.docx', resposta['Content-Disposition'])
        texto = '\n'.join(p.text for p in Document(BytesIO(resposta.content)).paragraphs)
        for trecho in ['RELATÓRIO DA CLÍNICA', 'Ocupação desta semana',
                       'Ticket médio mensal', 'Taxa de faltas no mês',
                       f'{date.today():%m/%Y}: faturado']:
            self.assertIn(trecho, texto)

    def test_formato_desconhecido_e_404(self):
        self.assertEqual(self._baixar('xls').status_code, 404)

    def test_exige_login(self):
        self.client.logout()
        self.assertEqual(self._baixar('pdf').status_code, 302)
