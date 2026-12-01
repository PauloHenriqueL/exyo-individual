"""A anamnese por temas: o roteiro é do psicólogo, a resposta é do paciente.

Opcional de verdade — abrir e salvar em branco não grava nada —, editável,
auditada sem o conteúdo e isolada por psicólogo.
"""

import json

from django.db.models import ProtectedError
from django.urls import reverse

from auditoria.models import RegistroAuditoria
from pacientes.models import Paciente
from prontuario import anamneses
from prontuario.models import Anamnese, RespostaDeAnamnese, TemaDeAnamnese
from prontuario.temas import TEMAS_SUGERIDOS

from .test_prontuario import Base


class ComAnamnese(Base):
    def setUp(self):
        self.client.force_login(self.ana)

    def rota(self, paciente=None):
        return reverse('anamnese_paciente', args=[(paciente or self.paciente_ana).pk])

    def tema(self, titulo, dono=None) -> TemaDeAnamnese:
        return anamneses.roteiro(dono or self.ana, com_arquivados=True).get(titulo=titulo)

    def tem_bloco(self, resposta, tema) -> bool:
        """O tema está na anamnese quando a caixa de texto dele está na tela —
        o título solto também aparece em outros lugares."""
        return f'name="tema_{tema.pk}"' in resposta.content.decode()

    def escrever(self, textos: dict, paciente=None):
        return self.client.post(self.rota(paciente), {
            f'tema_{self.tema(titulo).pk}': texto for titulo, texto in textos.items()})

    def editar_tema(self, tema, follow=False, **dados):
        return self.client.post(reverse('editar_tema', args=[tema.pk]), dados, follow=follow)


class AnamneseDoPaciente(ComAnamnese):
    def test_exige_login_e_nao_abre_a_de_outro_psicologo(self):
        anamneses.salvar(self.bia, self.paciente_bia,
                         {self.tema('Queixa principal', self.bia).pk: 'Queixa da paciente da Bia.'})
        self.assertEqual(self.client.get(self.rota(self.paciente_bia)).status_code, 404)
        self.assertEqual(self.client.post(self.rota(self.paciente_bia), {}).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.rota()).status_code, 302)
        self.assertEqual(
            RespostaDeAnamnese.objetos.do(self.bia).get().texto, 'Queixa da paciente da Bia.')

    def test_e_opcional_abrir_e_salvar_em_branco_nao_grava_nada(self):
        resposta = self.client.get(self.rota())
        self.assertContains(resposta, 'opcional')
        self.assertContains(resposta, 'Queixa principal')
        self.escrever({'Queixa principal': '   '})
        self.assertFalse(Anamnese.objetos.do(self.ana).exists())

    def test_o_roteiro_sugerido_nasce_na_primeira_abertura(self):
        self.assertEqual(TemaDeAnamnese.objetos.do(self.ana).count(), 0)
        tela = self.client.get(self.rota())
        self.assertEqual(TemaDeAnamnese.objetos.do(self.ana).count(), len(TEMAS_SUGERIDOS))
        for titulo, _ in TEMAS_SUGERIDOS:
            self.assertContains(tela, titulo)
        # Abrir de novo não cria o roteiro outra vez.
        self.client.get(self.rota())
        self.assertEqual(TemaDeAnamnese.objetos.do(self.ana).count(), len(TEMAS_SUGERIDOS))

    def test_salva_edita_e_a_trilha_nao_guarda_o_conteudo(self):
        self.escrever({'Queixa principal': 'Conteúdo sigiloso da queixa.',
                       'Expectativas com a terapia': 'Dormir.'})
        anamnese = Anamnese.objetos.do(self.ana).get(paciente=self.paciente_ana)
        self.assertEqual(anamnese.respostas.count(), 2)

        # Edita-se, ao contrário do registro de sessão.
        self.escrever({'Queixa principal': 'Queixa revista.',
                       'Expectativas com a terapia': 'Dormir.'})
        self.assertEqual(anamnese.respostas.get(tema__titulo='Queixa principal').texto,
                         'Queixa revista.')
        self.assertEqual(Anamnese.objetos.do(self.ana).count(), 1)
        self.assertContains(self.client.get(self.rota()), 'Queixa revista.')

        trilha = RegistroAuditoria.todos.filter(
            alvo='prontuario.anamnese', titular_id=self.paciente_ana.pk)
        self.assertEqual({r.acao for r in trilha}, {'criar', 'alterar', 'ver'})
        # A trilha diz qual tema mudou, nunca o que foi escrito nele.
        self.assertIn(['Queixa principal'], [r.campos for r in trilha])
        self.assertNotIn('sigiloso', json.dumps(list(
            RegistroAuditoria.todos.values_list('campos', flat=True))))

    def test_a_resposta_tambem_entra_na_trilha_do_paciente(self):
        self.escrever({'Queixa principal': 'Queixa.'})
        self.escrever({'Queixa principal': 'Queixa revista.'})
        trilha = RegistroAuditoria.todos.filter(
            alvo='prontuario.respostadeanamnese', titular_id=self.paciente_ana.pk)
        self.assertEqual([(r.acao, r.campos) for r in trilha.order_by('pk')],
                         [('criar', []), ('alterar', ['texto'])])

    def test_salvar_sem_mudar_nao_deixa_rastro(self):
        self.escrever({'Queixa principal': 'Queixa.'})
        antes = RegistroAuditoria.todos.count()
        self.escrever({'Queixa principal': 'Queixa.'})
        self.assertEqual(RegistroAuditoria.todos.count(), antes)

    def test_tema_que_nao_veio_no_envio_nao_e_apagado(self):
        """Tela aberta antes de um tema existir não tem o campo dele: a
        ausência não pode ser lida como texto vazio."""
        self.escrever({'Queixa principal': 'Queixa.', 'Rotina e lazer': 'Corre de manhã.'})
        self.escrever({'Queixa principal': 'Queixa revista.'})
        anamnese = Anamnese.objetos.do(self.ana).get()
        self.assertEqual(anamnese.respostas.get(tema__titulo='Rotina e lazer').texto,
                         'Corre de manhã.')

    def test_paciente_com_anamnese_nao_e_apagado(self):
        self.escrever({'Queixa principal': 'Queixa.'})
        with self.assertRaises(ProtectedError):
            self.paciente_ana.delete()


class RoteiroDoPsicologo(ComAnamnese):
    """Os temas sugeridos, mais os que o psicólogo criar."""

    def setUp(self):
        super().setUp()
        self.roteiro = reverse('roteiro_de_anamnese')
        self.client.get(self.roteiro)  # nasce o roteiro sugerido

    def titulos(self):
        return list(anamneses.roteiro(self.ana).values_list('titulo', flat=True))

    def test_a_tela_lista_os_temas(self):
        tela = self.client.get(self.roteiro)
        for titulo, _ in TEMAS_SUGERIDOS:
            self.assertContains(tela, titulo)

    def test_acrescenta_tema_e_ele_vale_para_todos_os_pacientes_do_psicologo(self):
        resposta = self.client.post(self.roteiro, {
            'titulo': '  História   espiritual ', 'ajuda': 'Fé e práticas.'}, follow=True)
        self.assertContains(resposta, 'História espiritual')
        tema = self.tema('História espiritual')
        self.assertEqual((tema.ajuda, tema.arquivado), ('Fé e práticas.', False))
        self.assertEqual(self.titulos()[-1], 'História espiritual')  # entra no fim

        outra = Paciente.todos.create(psicologo=self.ana, nome_completo='Outra Paciente')
        self.assertTrue(self.tem_bloco(self.client.get(self.rota(outra)), tema))
        # E não vaza para outro psicólogo.
        self.client.force_login(self.bia)
        self.assertFalse(self.tem_bloco(self.client.get(self.rota(self.paciente_bia)), tema))

    def test_tema_repetido_e_recusado_mesmo_em_outra_caixa(self):
        self.client.post(self.roteiro, {'titulo': 'História espiritual'})
        resposta = self.client.post(self.roteiro, {'titulo': 'história ESPIRITUAL'})
        self.assertContains(resposta, 'Você já tem um tema com este nome.')
        self.assertEqual(
            TemaDeAnamnese.objetos.do(self.ana).filter(titulo__icontains='espiritual').count(), 1)

    def test_o_mesmo_titulo_serve_a_dois_psicologos(self):
        self.client.force_login(self.bia)
        self.client.get(self.roteiro)
        self.assertEqual(TemaDeAnamnese.objetos.do(self.bia).count(), len(TEMAS_SUGERIDOS))

    def test_tema_sem_nome_e_recusado(self):
        resposta = self.client.post(self.roteiro, {'titulo': '   '})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(TemaDeAnamnese.objetos.do(self.ana).count(), len(TEMAS_SUGERIDOS))

    def test_renomeia_e_a_resposta_ja_escrita_acompanha(self):
        self.escrever({'Rotina e lazer': 'Corre de manhã.'})
        tema = self.tema('Rotina e lazer')
        self.editar_tema(tema, acao='renomear', titulo='Rotina', ajuda='Como é um dia comum.')
        tema.refresh_from_db()
        self.assertEqual((tema.titulo, tema.ajuda), ('Rotina', 'Como é um dia comum.'))
        tela = self.client.get(self.rota())
        self.assertTrue(self.tem_bloco(tela, tema))
        self.assertContains(tela, 'Corre de manhã.')

    def test_renomear_para_um_nome_que_ja_existe_e_recusado(self):
        tema = self.tema('Rotina e lazer')
        resposta = self.editar_tema(tema, acao='renomear', titulo='saúde geral', follow=True)
        self.assertContains(resposta, 'Você já tem um tema com este nome.')
        tema.refresh_from_db()
        self.assertEqual(tema.titulo, 'Rotina e lazer')

    def test_arquivar_tira_do_roteiro_e_mantem_o_que_ja_foi_escrito(self):
        tema = self.tema('Rotina e lazer')
        self.escrever({'Rotina e lazer': 'Corre de manhã.'})
        self.editar_tema(tema, acao='arquivar')

        # Some da anamnese em branco de outro paciente…
        outra = Paciente.todos.create(psicologo=self.ana, nome_completo='Outra Sem Rotina')
        self.assertFalse(self.tem_bloco(self.client.get(self.rota(outra)), tema))
        # …continua onde já havia resposta…
        aberta = self.client.get(self.rota())
        self.assertTrue(self.tem_bloco(aberta, tema))
        self.assertContains(aberta, 'Corre de manhã.')
        self.assertContains(aberta, 'arquivado')
        # …e a tela do roteiro deixa trazê-lo de volta.
        self.assertContains(self.client.get(self.roteiro), 'Voltar ao roteiro')
        self.editar_tema(tema, acao='restaurar')
        self.assertTrue(self.tem_bloco(self.client.get(self.rota(outra)), tema))

    def test_mover_troca_a_ordem_com_o_vizinho(self):
        primeiro, segundo = anamneses.roteiro(self.ana)[:2]
        self.editar_tema(segundo, acao='subir')
        self.assertEqual(self.titulos()[:2], [segundo.titulo, primeiro.titulo])
        # O primeiro do roteiro não sobe mais: a tela não quebra, só não faz nada.
        self.editar_tema(segundo, acao='subir')
        self.assertEqual(self.titulos()[0], segundo.titulo)
        self.editar_tema(segundo, acao='descer')
        self.assertEqual(self.titulos()[:2], [primeiro.titulo, segundo.titulo])

    def test_tema_de_outro_psicologo_da_404(self):
        dela = anamneses.roteiro(self.bia).first()
        self.assertEqual(self.editar_tema(dela, acao='arquivar').status_code, 404)
        dela.refresh_from_db()
        self.assertFalse(dela.arquivado)

    def test_o_roteiro_so_muda_por_post(self):
        tema = self.tema('Rotina e lazer')
        self.assertEqual(self.client.get(reverse('editar_tema', args=[tema.pk])).status_code, 405)

    def test_tema_com_resposta_nao_e_apagado(self):
        """`PROTECT` na resposta: o roteiro se arquiva, não se apaga com texto dentro."""
        self.escrever({'Queixa principal': 'Texto.'})
        with self.assertRaises(ProtectedError):
            self.tema('Queixa principal').delete()
        self.assertEqual(RespostaDeAnamnese.objetos.do(self.ana).count(), 1)
