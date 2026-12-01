"""PRO-05: a folha do registro de sessão — evolução e notas nunca no mesmo arquivo."""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from pacientes.models import Paciente
from prontuario.documentos import EVOLUCAO, NOTAS, folha_do_registro
from prontuario.models import RegistroDeSessao

Psicologo = get_user_model()


class FolhaDoRegistro(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            'ana@exemplo.com', password='x', nome_completo='Ana Souza', crp='04/12345')
        cls.registro = RegistroDeSessao.todos.create(
            psicologo=cls.ana, numero_sessao=3, data_sessao=date(2026, 9, 3),
            paciente=Paciente.todos.create(psicologo=cls.ana, nome_completo='Marcos Vieira'),
            evolucao='Evolução oficial da sessão.', notas_privativas='Ponto para a supervisão.')

    def test_a_evolucao_leva_timbre_identificacao_e_assinatura(self):
        folha = folha_do_registro(self.registro, EVOLUCAO)
        self.assertEqual(folha.blocos, [('', 'Evolução oficial da sessão.')])
        self.assertEqual(folha.subtitulo, 'Paciente: Marcos Vieira | Sessão nº 3 | 03/09/2026')
        self.assertEqual(folha.timbre, ('Ana Souza', 'CRP 04/12345'))
        self.assertEqual(folha.assinaturas, (('Ana Souza', 'CRP 04/12345'),))
        self.assertEqual(folha.aviso, '')

    def test_as_notas_saem_marcadas_como_privativas_e_sem_assinatura(self):
        folha = folha_do_registro(self.registro, NOTAS)
        self.assertEqual(folha.blocos, [('', 'Ponto para a supervisão.')])
        self.assertIn('REGISTRO PRIVATIVO DE SUPERVISÃO', folha.aviso)
        self.assertEqual(folha.assinaturas, ())

    def test_formato_desconhecido_da_404_e_o_nome_do_arquivo_diz_o_que_e(self):
        self.client.force_login(self.ana)
        rota = 'baixar_documento'
        self.assertEqual(self.client.get(
            reverse(rota, args=[self.registro.pk, 'evolucao', 'exe'])).status_code, 404)
        resposta = self.client.get(reverse(rota, args=[self.registro.pk, 'notas', 'pdf']))
        self.assertEqual(resposta['Content-Disposition'],
                         'attachment; filename="notas_sessao_3.pdf"')
