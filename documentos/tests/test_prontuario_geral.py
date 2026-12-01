"""O prontuário geral, na forma da Res. CFP nº 001/2009.

É documento — o que se entrega ao paciente ou a quem o solicitar. A evolução é
montada com os registros de sessão assinados; nesta folha nada se edita, e as
notas privativas nunca aparecem.
"""

import io
from datetime import date
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from docx import Document

from auditoria.api import historico_de
from core.datas import data_longa, hoje
from documentos import prontuario_geral
from prontuario.servicos import ficha_vigente
from pacientes.models import Paciente, ResponsavelLegal
from prontuario.models import FichaClinica, RegistroDeSessao

Psicologo = get_user_model()

NOTA_PRIVATIVA = 'Hipótese diagnóstica a levar para a supervisão.'


def texto_do_docx(conteudo: bytes) -> str:
    documento = Document(io.BytesIO(conteudo))
    partes = [p.text for p in documento.paragraphs]
    for tabela in documento.tables:
        partes += [celula.text for linha in tabela.rows for celula in linha.cells]
    return '\n'.join(partes)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Geral', crp='04/77777',
            abordagens=['OUTRA'], abordagem_outra='Gestalt-terapia', cidade='Belo Horizonte')
        cls.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Geral')
        cls.marcos = Paciente.todos.create(
            psicologo=cls.ana, nome_completo='Marcos Geral', cpf='52998224725',
            data_nascimento=date(2012, 4, 12))
        ResponsavelLegal.todos.create(
            psicologo=cls.ana, paciente=cls.marcos, nome='Joana Geral', parentesco='mae')
        cls.carla = Paciente.todos.create(psicologo=cls.bruno, nome_completo='Carla Geral')

        # A segunda sessão entra antes da primeira, para provar que a ordem é a da data.
        cls.registrar(2, date(2026, 9, 8), 'Registro da segunda sessão.')
        cls.registrar(1, date(2026, 9, 3),
                      '### REGISTRO DE EVOLUÇÃO\n- **Humor:** estável na primeira sessão.')
        cls.registrar(3, date(2026, 9, 15), 'Rascunho da terceira.', assinado=False)
        cls.registrar(1, date(2026, 9, 4), 'Evolução da paciente do Bruno.',
                      psicologo=cls.bruno, paciente=cls.carla)

    @classmethod
    def registrar(cls, numero, data, evolucao, *, assinado=True, psicologo=None, paciente=None):
        return RegistroDeSessao.todos.create(
            psicologo=psicologo or cls.ana, paciente=paciente or cls.marcos,
            numero_sessao=numero, data_sessao=data, evolucao=evolucao,
            notas_privativas=NOTA_PRIVATIVA,
            estado=RegistroDeSessao.ASSINADO if assinado else RegistroDeSessao.SINTETIZADO,
            assinado_em=timezone.now() if assinado else None)

    def setUp(self):
        self.client.force_login(self.ana)

    def folha(self, paciente=None):
        return reverse('prontuario_geral', args=[(paciente or self.marcos).pk])

    def exportar(self, formato='pdf', paciente=None):
        return reverse('exportar_prontuario_geral', args=[(paciente or self.marcos).pk, formato])

    def blocos(self):
        return dict(prontuario_geral.folha_do_prontuario(self.ana, self.marcos).blocos)


class ExigeLoginENaoAtravessa(Base):
    def test_nao_abre_sem_login(self):
        self.client.logout()
        for rota in [self.folha(), self.exportar()]:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(rota).status_code, 302)

    def test_paciente_de_outro_psicologo_da_404(self):
        for rota in [self.folha(self.carla), self.exportar('pdf', self.carla)]:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(rota).status_code, 404)
        self.assertFalse(historico_de(self.bruno, self.carla).filter(
            acao__in=['ver', 'exportar']).exists())


class AsQuatroPartes(Base):
    def test_a_folha_tem_as_quatro_partes_da_resolucao_nesta_ordem(self):
        folha = prontuario_geral.folha_do_prontuario(self.ana, self.marcos)
        self.assertEqual(folha.titulo, 'PRONTUÁRIO PSICOLÓGICO')
        self.assertEqual([titulo for titulo, _ in folha.blocos], [
            'Identificação', 'Avaliação da demanda e objetivos do trabalho',
            'Evolução do trabalho e procedimentos adotados', 'Encaminhamento ou encerramento'])
        self.assertEqual(folha.local_e_data, f'Belo Horizonte, {data_longa(hoje())}')
        self.assertEqual(folha.assinaturas, (('Ana Geral', 'CRP 04/77777'),))
        self.assertEqual(folha.timbre,
                         ('Ana Geral', 'CRP 04/77777 · Gestalt-terapia', 'Belo Horizonte'))

    def test_a_identificacao_vem_do_cadastro(self):
        self.assertEqual(self.blocos()['Identificação'].splitlines(), [
            'Nome completo: Marcos Geral', 'Data de nascimento: 12/04/2012',
            'CPF: 529.982.247-25', 'Responsável legal: Joana Geral (Mãe)',
            'Psicóloga(o) responsável: Ana Geral — CRP 04/77777'])

    def test_o_nome_social_entra_quando_e_usado(self):
        self.marcos.nome_social, self.marcos.usa_nome_social = 'Marco', True
        self.marcos.save()
        self.assertIn('Nome social: Marco', self.blocos()['Identificação'])

    def test_demanda_e_objetivos_vem_da_ficha_clinica(self):
        FichaClinica.todos.create(
            psicologo=self.ana, paciente=self.marcos,
            demanda_inicial='Queixa de ansiedade na escola.', objetivos='Ampliar o repertório.')
        self.assertEqual(
            self.blocos()['Avaliação da demanda e objetivos do trabalho'],
            'Queixa de ansiedade na escola.\n#### Objetivos do trabalho\nAmpliar o repertório.')

    def test_sem_ficha_as_partes_dizem_que_nao_ha_registro(self):
        blocos = self.blocos()
        for parte in ['Avaliação da demanda e objetivos do trabalho',
                      'Encaminhamento ou encerramento']:
            with self.subTest(parte=parte):
                self.assertEqual(blocos[parte], prontuario_geral.SEM_REGISTRO)

    def test_o_encerramento_entra_quando_a_ficha_o_tiver(self):
        """O campo chega com a ficha que só acrescenta; a leitura já o espera."""
        ficha = SimpleNamespace(demanda_inicial='', objetivos='',
                                encerramento=' Alta em comum acordo. ')
        self.assertEqual(prontuario_geral._demanda_e_encerramento(ficha),
                         ('', 'Alta em comum acordo.'))

    def test_vale_a_ficha_mais_recente(self):
        antiga = FichaClinica.todos.create(
            psicologo=self.ana, paciente=self.marcos, demanda_inicial='Demanda.')
        self.assertEqual(ficha_vigente(self.ana, self.marcos), antiga)
        self.assertIsNone(ficha_vigente(self.ana, self.carla))

    def test_a_ficha_de_outro_psicologo_nao_entra(self):
        """A ficha é lida pelo dono: o mesmo id de paciente em outra conta não vaza."""
        FichaClinica.todos.create(
            psicologo=self.bruno, paciente=self.carla, demanda_inicial='Demanda da Carla.')
        self.assertNotIn('Demanda da Carla.', '\n'.join(self.blocos().values()))


class Evolucao(Base):
    def test_reune_os_registros_assinados_em_ordem_de_data(self):
        evolucao = self.blocos()['Evolução do trabalho e procedimentos adotados']
        self.assertEqual(evolucao.splitlines(), [
            '## Sessão nº 1 — 03/09/2026', '### REGISTRO DE EVOLUÇÃO',
            '- **Humor:** estável na primeira sessão.',
            '## Sessão nº 2 — 08/09/2026', 'Registro da segunda sessão.'])

    def test_rascunho_nao_e_prontuario_e_a_tela_avisa_quantos_ficam_de_fora(self):
        self.assertNotIn('Rascunho da terceira.', '\n'.join(self.blocos().values()))
        self.assertEqual(prontuario_geral.sem_assinatura(self.ana, self.marcos), 1)
        self.assertContains(self.client.get(self.folha()),
                            '1 registro de sessão ainda sem')

    def test_as_notas_privativas_nunca_entram(self):
        self.assertNotIn(NOTA_PRIVATIVA, '\n'.join(self.blocos().values()))
        self.assertNotContains(self.client.get(self.folha()), NOTA_PRIVATIVA)
        self.assertNotIn(NOTA_PRIVATIVA,
                         texto_do_docx(self.client.get(self.exportar('docx')).content))

    def test_o_registro_de_outro_paciente_nao_entra(self):
        self.assertNotIn('paciente do Bruno', '\n'.join(self.blocos().values()))

    def test_paciente_sem_sessao_assinada_diz_que_nao_ha_registro(self):
        nova = Paciente.todos.create(psicologo=self.ana, nome_completo='Nova Geral')
        blocos = dict(prontuario_geral.folha_do_prontuario(self.ana, nova).blocos)
        self.assertEqual(blocos['Evolução do trabalho e procedimentos adotados'],
                         prontuario_geral.SEM_REGISTRO)


class ATela(Base):
    def test_mostra_a_folha_a_orientacao_e_as_saidas(self):
        resposta = self.client.get(self.folha())
        texto = resposta.content.decode()
        for trecho in ['PRONTUÁRIO PSICOLÓGICO', 'Res. CFP nº 001/2009',
                       'Quatro partes, e nenhuma é opcional', 'Nome completo: Marcos Geral',
                       'Sem registro até esta data.', 'window.print()',
                       self.exportar('pdf'), self.exportar('docx')]:
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertLess(texto.index('estável na primeira sessão.'),
                        texto.index('Registro da segunda sessão.'))
        # A marcação da síntese vira título e item, e não vai crua para a folha.
        self.assertIn('<h4>Sessão nº 1 — 03/09/2026</h4>', texto)
        self.assertIn('• Humor: estável na primeira sessão.', texto)
        self.assertNotIn('###', texto)

    def test_nada_se_edita_nesta_tela(self):
        resposta = self.client.get(self.folha())
        self.assertNotContains(resposta, '<textarea')
        self.assertNotContains(resposta, 'name="evolucao')

    def test_abrir_a_folha_entra_na_trilha_do_paciente(self):
        self.client.get(self.folha())
        ultimo = historico_de(self.ana, self.marcos).order_by('pk').last()
        self.assertEqual((ultimo.acao, ultimo.alvo), ('ver', 'pacientes.paciente'))


class EmArquivo(Base):
    def test_exportar_em_pdf_e_docx_registra_a_exportacao(self):
        pdf = self.client.get(self.exportar('pdf'))
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertEqual(pdf['Content-Disposition'],
                         'attachment; filename="prontuario-marcos-geral.pdf"')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        docx = self.client.get(self.exportar('docx'))
        self.assertIn('wordprocessingml', docx['Content-Type'])
        self.assertEqual(historico_de(self.ana, self.marcos).filter(acao='exportar').count(), 2)

    def test_o_docx_leva_as_quatro_partes_e_a_evolucao_assinada(self):
        texto = texto_do_docx(self.client.get(self.exportar('docx')).content)
        for trecho in ['PRONTUÁRIO PSICOLÓGICO', 'IDENTIFICAÇÃO', 'Nome completo: Marcos Geral',
                       'EVOLUÇÃO DO TRABALHO E PROCEDIMENTOS ADOTADOS', 'Sessão nº 2 — 08/09/2026',
                       'Registro da segunda sessão.', 'ENCAMINHAMENTO OU ENCERRAMENTO', 'Ana Geral']:
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, texto)
        self.assertNotIn('Rascunho da terceira.', texto)

    def test_formato_desconhecido_da_404_e_nao_registra(self):
        self.assertEqual(self.client.get(self.exportar('exe')).status_code, 404)
        self.assertFalse(historico_de(self.ana, self.marcos).filter(acao='exportar').exists())
