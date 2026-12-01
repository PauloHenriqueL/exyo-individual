"""NOT-02 e NOT-03 — notificações derivadas do estado e o painel do sino."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Sessao
from contas.models import DispensaDeNotificacao, RegimeFiscal
from contas.servicos import definir_regime_fiscal
from financeiro.models import (
    CategoriaDespesa, ContaAReceber, DocumentoFiscal, Recebimento,
)
from financeiro.servicos_irpf import vencimento_do_darf
from pacientes.models import Paciente
from painel import notificacoes

Psicologo = get_user_model()


def _aware(dia, hora=time(10)):
    return timezone.make_aware(datetime.combine(dia, hora))


def _chaves(itens):
    return [n.chave for n in itens]


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Souza')
        self.maria = Paciente.todos.create(
            psicologo=self.ana, nome_completo='Maria Silva')
        self.hoje = date.today()

    def _sessao(self, dia, **extra):
        return Sessao.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, inicio=_aware(dia),
            duracao_min=50, valor=Decimal('200.00'), **extra)

    def _conta_vencida(self):
        return ContaAReceber.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, valor=Decimal('200.00'),
            vencimento=self.hoje - timedelta(days=10),
            competencia=(self.hoje - timedelta(days=40)).replace(day=1))


class SinaisDerivados(Base):
    def test_sem_nada_pendente_nao_ha_notificacao(self):
        self.assertEqual(notificacoes.coletar(self.ana), [])

    def test_sessao_passada_sem_pontuar_vira_aviso(self):
        self._sessao(self.hoje - timedelta(days=3))
        self.assertIn('sessoes-sem-pontuar', _chaves(notificacoes.coletar(self.ana)))

    def test_pendencia_resolvida_some_sozinha(self):
        """O defeito que o desenho derivado evita: aviso que sobrevive à solução."""
        sessao = self._sessao(self.hoje - timedelta(days=3))
        self.assertTrue(notificacoes.coletar(self.ana))

        sessao.status = 'realizada'
        sessao.save()
        self.assertEqual(notificacoes.coletar(self.ana), [])

    def test_lista_de_espera(self):
        Paciente.todos.create(psicologo=self.ana, nome_completo='Esperando',
                              status='espera')
        self.assertIn('lista-de-espera', _chaves(notificacoes.coletar(self.ana)))

    def test_contas_vencidas(self):
        self._conta_vencida()
        self.assertIn('contas-vencidas', _chaves(notificacoes.coletar(self.ana)))

    def test_texto_no_singular_e_no_plural(self):
        self._sessao(self.hoje - timedelta(days=3))
        texto = notificacoes.coletar(self.ana)[0].texto
        self.assertTrue(texto.startswith('1 sessão '), texto)

        self._sessao(self.hoje - timedelta(days=4))
        texto = notificacoes.coletar(self.ana)[0].texto
        self.assertTrue(texto.startswith('2 sessões '), texto)


class AgendaDessincronizada(Base):
    def setUp(self):
        super().setUp()
        self.ana.google_calendar_id = 'cal@group.calendar.google.com'
        self.ana.save()

    def _pendente_ha(self, horas):
        sessao = self._sessao(self.hoje + timedelta(days=1), google_pendente=True)
        Sessao.todos.filter(pk=sessao.pk).update(
            atualizado_em=timezone.now() - timedelta(hours=horas))

    def test_pendencia_recente_ainda_e_normal(self):
        """O cron roda de hora em hora: acabou de ficar pendente não é falha."""
        self._pendente_ha(0)
        self.assertNotIn('agenda-dessincronizada', _chaves(notificacoes.coletar(self.ana)))

    def test_pendencia_antiga_e_urgente(self):
        self._pendente_ha(5)
        avisos = [n for n in notificacoes.coletar(self.ana)
                  if n.chave == 'agenda-dessincronizada']
        self.assertEqual(len(avisos), 1)
        self.assertTrue(avisos[0].urgente)

    def test_sem_calendario_nao_ha_o_que_sincronizar(self):
        self.ana.google_calendar_id = ''
        self.ana.save()
        self._pendente_ha(5)
        self.assertNotIn('agenda-dessincronizada', _chaves(notificacoes.coletar(self.ana)))


class Fiscal(Base):
    def _perfil_pj_completo(self):
        perfil = definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        perfil.cnpj = '12.345.678/0001-90'
        perfil.razao_social = 'Ana ME'
        perfil.inscricao_municipal = '123'
        perfil.municipio = 'Belo Horizonte'
        perfil.codigo_servico = '041601'
        perfil.aliquota_iss = Decimal('3.00')
        perfil.habilitado_em = timezone.now()
        perfil.save()
        return perfil

    def _nota_rejeitada(self, perfil, competencia, erro='CNPJ inválido'):
        return DocumentoFiscal.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, perfil_fiscal=perfil,
            competencia=competencia, valor=Decimal('800.00'),
            discriminacao='x', referencia=f'ref-{competencia:%Y%m}',
            situacao='rejeitada', tentativas=1, ultimo_erro=erro)

    def test_cadastro_pj_incompleto_diz_o_que_falta(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 1, 1))
        aviso = next(n for n in notificacoes.coletar(self.ana)
                     if n.chave == 'fiscal-incompleto')
        self.assertIn('CNPJ', aviso.texto)

    def test_conta_pf_nao_recebe_aviso_de_cadastro_pj(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        self.assertNotIn('fiscal-incompleto', _chaves(notificacoes.coletar(self.ana)))

    def test_uma_notificacao_por_nota_rejeitada(self):
        """Chave genérica faria dispensar uma nota esconder todas as outras."""
        perfil = self._perfil_pj_completo()
        self._nota_rejeitada(perfil, date(2026, 7, 1))
        self._nota_rejeitada(perfil, date(2026, 8, 1))

        chaves = [c for c in _chaves(notificacoes.coletar(self.ana))
                  if c.startswith('nfse-rejeitada-')]
        self.assertEqual(len(chaves), 2)
        self.assertEqual(len(set(chaves)), 2)

    def test_nota_rejeitada_vem_antes_do_que_nao_e_urgente(self):
        perfil = self._perfil_pj_completo()
        self._conta_vencida()
        self._nota_rejeitada(perfil, date(2026, 8, 1))
        self.assertTrue(notificacoes.coletar(self.ana)[0].chave.startswith('nfse-'))


class DarfVencendo(Base):
    def setUp(self):
        super().setUp()
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        CategoriaDespesa.todos.create(psicologo=self.ana, nome='Aluguel', dedutivel=True)
        # Julho com imposto a recolher: 8.000 recebidos, sem dedução.
        Recebimento.todos.create(
            psicologo=self.ana, caso=self.maria.caso_individual, valor=Decimal('8000.00'),
            data=date(2026, 7, 10), forma='pix')
        self.vencimento = vencimento_do_darf(2026, 7)

    def _em(self, dia):
        return timezone.make_aware(datetime.combine(dia, time(9)))

    def test_avisa_dentro_da_antecedencia(self):
        agora = self._em(self.vencimento - timedelta(days=5))
        aviso = next(n for n in notificacoes.coletar(self.ana, agora)
                     if n.chave == 'darf-2026-07')
        self.assertIn('R$ 1291.27', aviso.texto)
        self.assertFalse(aviso.urgente)

    def test_nos_ultimos_tres_dias_fica_urgente(self):
        agora = self._em(self.vencimento - timedelta(days=2))
        aviso = next(n for n in notificacoes.coletar(self.ana, agora)
                     if n.chave == 'darf-2026-07')
        self.assertTrue(aviso.urgente)

    def test_longe_do_prazo_nao_avisa(self):
        agora = self._em(self.vencimento - timedelta(days=20))
        self.assertNotIn('darf-2026-07', _chaves(notificacoes.coletar(self.ana, agora)))

    def test_depois_do_prazo_para_de_avisar(self):
        """Depois de vencido não é mais "vence em"; não há lembrete a dar."""
        agora = self._em(self.vencimento + timedelta(days=1))
        self.assertNotIn('darf-2026-07', _chaves(notificacoes.coletar(self.ana, agora)))

    def test_mes_isento_nao_avisa(self):
        Recebimento.todos.all().delete()
        agora = self._em(self.vencimento - timedelta(days=5))
        self.assertNotIn('darf-2026-07', _chaves(notificacoes.coletar(self.ana, agora)))

    def test_conta_pj_nao_recebe_aviso_de_carne_leao(self):
        definir_regime_fiscal(self.ana, RegimeFiscal.PJ, date(2026, 8, 1))
        agora = self._em(self.vencimento - timedelta(days=5))
        self.assertNotIn('darf-2026-07', _chaves(notificacoes.coletar(self.ana, agora)))


class Dispensa(Base):
    def test_dispensado_sai_do_sino(self):
        self._conta_vencida()
        self.assertTrue(notificacoes.dispensar(self.ana, 'contas-vencidas'))
        self.assertEqual(notificacoes.pendentes(self.ana), [])

    def test_dispensado_continua_na_tela_de_abertura(self):
        """Dispensar silencia o sino; não resolve a pendência."""
        self._conta_vencida()
        notificacoes.dispensar(self.ana, 'contas-vencidas')
        item = notificacoes.coletar(self.ana)[0]
        self.assertTrue(item.dispensada)

    def test_estado_que_muda_depois_de_dispensado_volta(self):
        """Quem dispensou três vencidas não dispensou a quarta."""
        self._conta_vencida()
        notificacoes.dispensar(self.ana, 'contas-vencidas')
        self._conta_vencida()
        self.assertIn('contas-vencidas', _chaves(notificacoes.pendentes(self.ana)))

    def test_dispensar_duas_vezes_nao_duplica(self):
        self._conta_vencida()
        notificacoes.dispensar(self.ana, 'contas-vencidas')
        notificacoes.dispensar(self.ana, 'contas-vencidas')
        self.assertEqual(DispensaDeNotificacao.todos.count(), 1)

    def test_chave_que_nao_existe_nao_grava(self):
        self.assertFalse(notificacoes.dispensar(self.ana, 'inventada'))
        self.assertEqual(DispensaDeNotificacao.todos.count(), 0)

    def test_dispensa_de_um_nao_silencia_o_outro(self):
        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')
        paciente = Paciente.todos.create(psicologo=bia, nome_completo='João')
        ContaAReceber.todos.create(
            psicologo=bia, caso=paciente.caso_individual, valor=Decimal('100.00'),
            vencimento=self.hoje - timedelta(days=5),
            competencia=(self.hoje - timedelta(days=35)).replace(day=1))
        self._conta_vencida()

        notificacoes.dispensar(self.ana, 'contas-vencidas')
        self.assertIn('contas-vencidas', _chaves(notificacoes.pendentes(bia)))


class Isolamento(Base):
    def test_nao_vejo_aviso_do_dado_de_outro(self):
        bia = Psicologo.objects.create_user(
            email='bia@exemplo.com', password='x', nome_completo='Bia Lima')
        self._sessao(self.hoje - timedelta(days=3))
        self._conta_vencida()
        self.assertEqual(notificacoes.coletar(bia), [])


class CustoDeConsulta(Base):
    def test_consultas_nao_crescem_com_o_volume(self):
        """Uma consulta por tipo de sinal, não uma por registro.

        Fora da janela do DARF, e sem notas rejeitadas, o sino não pode ficar
        mais caro por o psicólogo ter mais sessões ou contas.
        """
        definir_regime_fiscal(self.ana, RegimeFiscal.PF, date(2026, 1, 1))
        dia_sem_darf = vencimento_do_darf(2026, 7) + timedelta(days=15)
        agora = timezone.make_aware(datetime.combine(dia_sem_darf, time(9)))

        for n in range(3):
            self._sessao(self.hoje - timedelta(days=n + 2))
            self._conta_vencida()
        with self.assertNumQueries(6) as poucos:
            notificacoes.coletar(self.ana, agora)

        for n in range(20):
            self._sessao(self.hoje - timedelta(days=n + 6))
            self._conta_vencida()
        with self.assertNumQueries(len(poucos.captured_queries)):
            notificacoes.coletar(self.ana, agora)


class Endpoints(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_lista_so_o_que_nao_foi_dispensado(self):
        self._conta_vencida()
        self._sessao(self.hoje - timedelta(days=3))
        notificacoes.dispensar(self.ana, 'contas-vencidas')

        dados = self.client.get(reverse('notificacoes')).json()
        self.assertEqual(dados['total'], 1)
        self.assertEqual([i['chave'] for i in dados['itens']], ['sessoes-sem-pontuar'])

    def test_sem_pendencia_total_zero(self):
        self.assertEqual(self.client.get(reverse('notificacoes')).json(),
                         {'total': 0, 'itens': []})

    def test_dispensar_por_post(self):
        self._conta_vencida()
        resposta = self.client.post(reverse('dispensar_notificacao'),
                                    {'chave': 'contas-vencidas'})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json(), {'ok': True, 'total': 0})

    def test_dispensar_exige_post(self):
        self.assertEqual(
            self.client.get(reverse('dispensar_notificacao')).status_code, 405)

    def test_dispensar_chave_inexistente_da_404(self):
        resposta = self.client.post(reverse('dispensar_notificacao'),
                                    {'chave': 'contas-vencidas'})
        self.assertEqual(resposta.status_code, 404)

    def test_dispensar_exige_csrf(self):
        from django.test import Client
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.ana)
        self._conta_vencida()
        resposta = cliente.post(reverse('dispensar_notificacao'),
                                {'chave': 'contas-vencidas'})
        self.assertEqual(resposta.status_code, 403)


class PainelDoSino(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_o_sino_abre_um_painel(self):
        conteudo = self.client.get(reverse('painel')).content.decode()
        self.assertIn('x-data="sinoNotificacoes()"', conteudo)
        self.assertIn('aria-controls="sino-painel"', conteudo)
        self.assertIn(':aria-expanded=', conteudo)
        self.assertIn('@keydown.escape.window="aberto = false"', conteudo)

    def test_o_contador_nao_e_fixo_no_html(self):
        """O `05` falso não pode voltar: o número vem só do endpoint."""
        conteudo = self.client.get(reverse('painel')).content.decode()
        self.assertIn('x-text="total > 99', conteudo)
        self.assertNotIn('>05<', conteudo)

    def test_tem_estado_vazio_honesto(self):
        self.assertContains(self.client.get(reverse('painel')), 'Nada pendente.')

    def test_o_painel_de_abertura_continua_mostrando_pendencias(self):
        self._sessao(self.hoje - timedelta(days=3))
        textos = [p.texto for p in self.client.get(reverse('painel')).context['pendencias']]
        self.assertTrue(any('sem frequência pontuada' in t for t in textos))
