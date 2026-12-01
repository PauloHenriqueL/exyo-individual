"""Convite de cadastro: o paciente preenche os próprios dados por um link.

- `Servicos` — só o hash é guardado; resposta única; validade; aceitar esvazia.
- `TelaPublica` — sem login; o mínimo exigido; os becos do link; os
  cabeçalhos que protegem o token; endereço de fora do Brasil.
- `TelasDoPsicologo` — gerar, ver o link uma vez, revisar, cadastrar,
  cancelar; e o isolamento entre psicólogos.

O que o banco deixa o visitante anônimo fazer está em
`testes_integrados/test_convite.py`.
"""

import re
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from auditoria.api import historico_de
from pacientes import servicos
from pacientes.models import ConviteDeCadastro, Paciente

Psicologo = get_user_model()

RESPOSTAS = {
    'nome_completo': 'Helena Prado', 'nome_social': 'Lena', 'cpf': '11144477735',
    'data_nascimento': '1990-05-20', 'estado_civil': 'solteiro',
    'celular': '(31) 98888-7777', 'email': 'helena@exemplo.com', 'pais': 'Brasil',
    'cidade': 'Belo Horizonte', 'uf': 'MG', 'profissao': 'Engenheira',
    'contatos_de_emergencia': [
        {'nome': 'Rosa Prado', 'parentesco': 'mãe', 'telefone': '(31) 97777-6666'}],
}

FORMULARIO = {
    'nome_completo': 'Helena Prado', 'nome_social': 'Lena', 'cpf': '111.444.777-35',
    'data_nascimento': '1990-05-20', 'estado_civil': 'solteiro',
    'celular': '(31) 98888-7777', 'email': 'helena@exemplo.com',
    'emergencia1_nome': 'Rosa Prado', 'emergencia1_parentesco': 'mãe',
    'emergencia1_telefone': '(31) 97777-6666',
    'pais': 'Brasil', 'cep': '30140-071', 'logradouro': 'Rua da Bahia', 'numero': '1200',
    'bairro': 'Lourdes', 'cidade': 'Belo Horizonte', 'uf': 'MG',
    'profissao': 'Engenheira', 'consentimento': 'on',
}


def envio_de(resposta, **trocas) -> dict:
    """O POST que o navegador faria ao salvar a tela de cadastro como veio."""
    contexto = resposta.context
    formularios = [contexto['formulario']]
    for conjunto in (contexto['responsaveis'], contexto['contatos']):
        formularios += [conjunto.management_form, *conjunto]
    dados = {}
    for formulario in formularios:
        for nome in formulario.fields:
            valor = formulario[nome].value()
            dados[formulario.add_prefix(nome)] = '' if valor is None else valor
    return {**dados, **trocas}


class Base(TestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email='ana@exemplo.com', password='x', nome_completo='Ana Convida')
        self.bruno = Psicologo.objects.create_user(
            email='bruno@exemplo.com', password='x', nome_completo='Bruno Lima')
        self.convite, self.token = servicos.gerar_convite(self.ana, 'Helena')

    def link(self, token=None):
        return reverse('cadastro_pelo_paciente', args=[token or self.token])

    def revisar(self):
        return reverse('revisar_convite_de_cadastro', args=[self.convite.pk])

    def vencer(self):
        ConviteDeCadastro.todos.filter(pk=self.convite.pk).update(
            expira_em=timezone.now() - timedelta(hours=1))
        self.convite.refresh_from_db()


class Servicos(Base):
    def test_guarda_so_o_hash_e_vale_sete_dias(self):
        self.assertGreaterEqual(len(self.token), 40)
        guardado = ConviteDeCadastro.todos.filter(pk=self.convite.pk).values().get()
        self.assertNotIn(self.token, str(guardado))
        self.assertEqual(len(self.convite.token_hash), 64)
        self.assertAlmostEqual(self.convite.expira_em, timezone.now() + timedelta(days=7),
                               delta=timedelta(minutes=1))
        self.assertEqual(self.convite.situacao, 'aguardando')

    def test_apresentar_acha_pelo_token_e_so_por_ele(self):
        self.assertEqual(servicos.apresentar_convite(self.token).pk, self.convite.pk)
        self.assertIsNone(servicos.apresentar_convite(self.token + 'x'))
        # O hash não serve de token.
        self.assertIsNone(servicos.apresentar_convite(self.convite.token_hash))

    def test_responde_uma_vez_so(self):
        self.assertTrue(servicos.responder_convite(self.convite, RESPOSTAS))
        self.assertFalse(servicos.responder_convite(
            self.convite, {**RESPOSTAS, 'nome_completo': 'Outra Pessoa'}))
        self.convite.refresh_from_db()
        self.assertEqual(self.convite.nome_informado, 'Helena Prado')
        self.assertEqual(self.convite.situacao, 'respondido')

    def test_vencido_nao_aceita_resposta(self):
        self.vencer()
        self.assertEqual(self.convite.situacao, 'expirado')
        self.assertFalse(servicos.responder_convite(self.convite, RESPOSTAS))

    def test_iniciais_separam_o_paciente_dos_contatos(self):
        do_paciente, dos_contatos = servicos.iniciais_do_convite(
            ConviteDeCadastro(respostas=RESPOSTAS))
        self.assertEqual(do_paciente['nome_completo'], 'Helena Prado')
        self.assertTrue(do_paciente['usa_nome_social'])
        self.assertEqual(dos_contatos[0]['nome'], 'Rosa Prado')

    def test_aceitar_aponta_para_o_paciente_e_esvazia_o_convite(self):
        servicos.responder_convite(self.convite, RESPOSTAS)
        self.convite.refresh_from_db()
        paciente = Paciente.todos.create(psicologo=self.ana, nome_completo='Helena Prado')
        servicos.aceitar_convite(self.convite, paciente)
        self.convite.refresh_from_db()
        self.assertEqual(self.convite.situacao, 'cadastrado')
        self.assertEqual(self.convite.respostas, {})  # o dado existe num lugar só
        self.assertEqual(self.convite.paciente, paciente)


class TelaPublica(Base):
    def test_abre_sem_login_diz_quem_convidou_e_protege_o_token(self):
        resposta = self.client.get(self.link())
        self.assertContains(resposta, 'Ana Convida')
        self.assertContains(resposta, 'Aviso de privacidade')
        self.assertEqual(resposta['Cache-Control'], 'no-store')
        self.assertIn('noindex', resposta['X-Robots-Tag'])

    def test_nao_mostra_do_psicologo_nada_alem_do_nome(self):
        Psicologo.objects.filter(pk=self.ana.pk).update(
            crp='04/12345', telefone='(31) 91234-5678')
        resposta = self.client.get(self.link())
        for reservado in ('ana@exemplo.com', '04/12345', '91234-5678', 'Helena'):
            self.assertNotContains(resposta, reservado)

    def test_a_politica_de_referer_nao_pode_ser_no_referrer(self):
        """Com `no-referrer` o envio morre em 403 nos navegadores que não
        mandam `Origin`: sob HTTPS o Django exige um dos dois."""
        self.assertEqual(self.client.get(self.link())['Referrer-Policy'], 'same-origin')

    def test_envio_por_https_passa_sem_origin(self):
        """HTTPS, CSRF de verdade e nenhum `Origin` — só o Referer.

        `enforce_csrf_checks` porque o cliente de teste desliga o CSRF por
        padrão; sem `secure=True` o Django não confere o Referer, e o teste
        passaria sem provar nada.
        """
        cliente = Client(enforce_csrf_checks=True)
        pagina = cliente.get(self.link(), secure=True)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"',
                          pagina.content.decode()).group(1)
        enviado = cliente.post(
            self.link(), {**FORMULARIO, 'csrfmiddlewaretoken': token},
            secure=True, HTTP_REFERER=f'https://testserver{self.link()}')
        self.assertContains(enviado, 'Cadastro enviado')

    def test_enviar_guarda_a_resposta_sem_criar_paciente_e_mata_o_link(self):
        self.assertContains(self.client.post(self.link(), FORMULARIO), 'Cadastro enviado')
        self.convite.refresh_from_db()
        respostas = self.convite.respostas
        # Sem máscara, como o cadastro guarda.
        self.assertEqual((respostas['cpf'], respostas['cep']), ('11144477735', '30140071'))
        self.assertEqual(respostas['contatos_de_emergencia'],
                         [{'nome': 'Rosa Prado', 'parentesco': 'mãe',
                           'telefone': '(31) 97777-6666'}])
        self.assertIn('consentimento_em', respostas)
        self.assertFalse(Paciente.todos.exists())

        self.assertContains(self.client.get(self.link()), 'já foi enviado')
        self.assertContains(
            self.client.post(self.link(), {**FORMULARIO, 'nome_completo': 'Outra'}),
            'já foi enviado')
        self.convite.refresh_from_db()
        self.assertEqual(self.convite.nome_informado, 'Helena Prado')

    def test_exige_o_minimo_e_o_consentimento(self):
        resposta = self.client.post(self.link(), {'nome_completo': 'Helena Prado'})
        erros = resposta.context['formulario'].errors
        for campo in ['data_nascimento', 'celular', 'emergencia1_nome',
                      'emergencia1_telefone', 'consentimento', 'cep', 'logradouro',
                      'numero', 'bairro', 'cidade', 'uf']:
            with self.subTest(campo=campo):
                self.assertIn(campo, erros)
        self.convite.refresh_from_db()
        self.assertIsNone(self.convite.respondido_em)

    def test_nao_pede_genero_nem_nada_de_cobranca(self):
        resposta = self.client.get(self.link())
        campos = set(resposta.context['formulario'].fields)
        self.assertFalse(campos & {'genero', 'modelo_cobranca', 'valor_sessao',
                                   'dia_vencimento', 'status', 'modalidade'})

    def test_nascimento_no_futuro_e_segundo_contato_sem_telefone_sao_recusados(self):
        amanha = (date.today() + timedelta(days=1)).isoformat()
        erros = self.client.post(self.link(), {
            **FORMULARIO, 'data_nascimento': amanha, 'emergencia2_nome': 'Ivo Prado',
        }).context['formulario'].errors
        self.assertEqual(set(erros), {'data_nascimento', 'emergencia2_telefone'})

    def test_no_brasil_telefone_e_cep_seguem_o_formato_brasileiro(self):
        erros = self.client.post(self.link(), {
            **FORMULARIO, 'celular': '+44 20 7946 0958 123', 'cep': 'SW1A 1AA',
            'emergencia1_telefone': '123',
        }).context['formulario'].errors
        self.assertEqual(set(erros), {'celular', 'cep', 'emergencia1_telefone'})

    def test_fora_do_brasil_nao_pede_cep_bairro_nem_estado(self):
        sem_rua = {**FORMULARIO, 'logradouro': '', 'uf': ''}
        self.assertEqual(
            set(self.client.post(self.link(), sem_rua).context['formulario'].errors),
            {'logradouro', 'uf'})
        de_fora = {**FORMULARIO, 'pais': 'Portugal', 'cep': '', 'bairro': '', 'uf': '',
                   'cidade': 'Lisboa', 'celular': '+351 912 345 678',
                   'emergencia1_telefone': '+351 912 000 111'}
        self.assertContains(self.client.post(self.link(), de_fora), 'Cadastro enviado')

    def test_de_fora_do_brasil_o_cadastro_chega_inteiro_ao_psicologo(self):
        de_fora = {
            **FORMULARIO, 'cpf': '', 'documento_estrangeiro': 'GB123456',
            'pais': 'Reino Unido', 'celular': '+44 20 7946 0958',
            'emergencia1_telefone': '+44 20 7946 0000', 'cep': 'SW1A 1AA',
            'logradouro': 'Downing Street', 'numero': '10', 'bairro': '',
            'cidade': 'Londres', 'uf': 'MG', 'estado_exterior': 'Inglaterra'}
        self.assertContains(self.client.post(self.link(), de_fora), 'Cadastro enviado')
        self.convite.refresh_from_db()
        respostas = self.convite.respostas
        # O código postal de fora guarda as letras, e a UF não se aplica.
        self.assertEqual(
            (respostas['cep'], respostas['uf'], respostas['estado_exterior']),
            ('SW1A 1AA', '', 'Inglaterra'))

        self.client.force_login(self.ana)
        self.client.post(self.revisar(), envio_de(self.client.get(self.revisar())))
        emma = Paciente.objetos.do(self.ana).get()
        self.assertEqual(
            (emma.pais, emma.cep, emma.celular, emma.estado_exterior, emma.uf,
             emma.documento_estrangeiro),
            ('Reino Unido', 'SW1A 1AA', '+44 20 7946 0958', 'Inglaterra', '', 'GB123456'))
        self.assertEqual(emma.contatos_de_emergencia.get().telefone, '+44 20 7946 0000')

    def test_link_inexistente_vencido_e_cancelado(self):
        self.assertEqual(self.client.get(self.link('token-que-nao-existe')).status_code, 404)
        self.vencer()
        resposta = self.client.post(self.link(), FORMULARIO)
        self.assertEqual(resposta.status_code, 410)
        self.convite.refresh_from_db()
        self.assertIsNone(self.convite.respondido_em)
        self.convite.delete()
        self.assertEqual(self.client.get(self.link()).status_code, 404)

    def test_com_outro_psicologo_logado_o_link_continua_sendo_do_visitante(self):
        """A tela dispensa o escopo: quem está logado no mesmo navegador não
        muda o que o link mostra nem o que ele alcança."""
        self.client.force_login(self.bruno)
        self.assertContains(self.client.get(self.link()), 'Ana Convida')
        self.assertContains(self.client.post(self.link(), FORMULARIO), 'Cadastro enviado')
        self.assertFalse(Paciente.todos.exists())


class TelasDoPsicologo(Base):
    def test_exigem_login(self):
        for rota in [reverse('convites_de_cadastro'), reverse('gerar_convite_de_cadastro'),
                     self.revisar(),
                     reverse('cancelar_convite_de_cadastro', args=[self.convite.pk])]:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.post(rota).status_code, 302)
        self.assertEqual(ConviteDeCadastro.todos.count(), 1)

    def test_a_tela_de_pacientes_leva_aos_links(self):
        self.client.force_login(self.ana)
        for rota in ('pacientes', 'casos'):
            self.assertContains(self.client.get(reverse(rota)), 'Links de cadastro')

    def test_gerar_mostra_o_link_uma_vez_so(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(
            reverse('gerar_convite_de_cadastro'), {'rotulo': 'Mariana'}, follow=True)
        self.assertContains(resposta, '/cadastro/')
        self.assertContains(resposta, 'wa.me')
        self.assertContains(resposta, 'Mariana')
        self.assertNotContains(
            self.client.get(reverse('convites_de_cadastro')), 'id="link-do-convite"')

    def test_o_link_gerado_pela_tela_funciona_para_o_visitante(self):
        self.client.force_login(self.ana)
        link = self.client.post(
            reverse('gerar_convite_de_cadastro'), follow=True).context['link']
        self.client.logout()
        self.assertContains(self.client.get(link[link.index('/cadastro/'):]), 'Ana Convida')

    def test_a_lista_mostra_a_situacao_de_cada_link(self):
        self.client.force_login(self.ana)
        lista = reverse('convites_de_cadastro')
        self.assertContains(self.client.get(lista), 'Aguardando o paciente')
        self.vencer()
        self.assertContains(self.client.get(lista), 'Venceu sem resposta')
        ConviteDeCadastro.todos.filter(pk=self.convite.pk).update(
            expira_em=timezone.now() + timedelta(days=1))
        servicos.responder_convite(self.convite, RESPOSTAS)
        resposta = self.client.get(lista)
        self.assertContains(resposta, 'Respondido')
        self.assertContains(resposta, self.revisar())
        self.assertContains(resposta, 'Helena Prado')

    def test_revisar_traz_as_respostas_e_salvar_cadastra_tudo(self):
        self.client.post(self.link(), FORMULARIO)
        self.client.force_login(self.ana)
        resposta = self.client.get(self.revisar())
        self.assertContains(resposta, 'Revisão do cadastro enviado pelo paciente')
        self.assertContains(resposta, 'value="Helena Prado"')
        self.assertContains(resposta, 'value="Rosa Prado"')

        salvo = self.client.post(self.revisar(), envio_de(
            resposta, modalidade='online', valor_sessao='180,00'), follow=True)
        self.assertRedirects(salvo, reverse('convites_de_cadastro'))
        self.assertContains(salvo, 'Cadastrado')

        helena = Paciente.objetos.do(self.ana).get()
        self.assertEqual(
            (helena.nome_de_tratamento, helena.profissao, helena.modalidade, helena.cep),
            ('Lena', 'Engenheira', 'online', '30140071'))
        self.assertEqual(helena.caso_individual.valor_da_sessao(), 180)
        self.assertEqual(
            [(c.nome, c.parentesco, c.telefone, c.psicologo)
             for c in helena.contatos_de_emergencia.all()],
            [('Rosa Prado', 'mãe', '(31) 97777-6666', self.ana)])
        # A criação do paciente entra na trilha; o convite, não.
        self.assertTrue(historico_de(self.ana, helena).filter(acao='criar').exists())

        self.convite.refresh_from_db()
        self.assertEqual(
            (self.convite.situacao, self.convite.respostas, self.convite.paciente),
            ('cadastrado', {}, helena))
        self.assertEqual(self.client.get(self.revisar()).status_code, 404)

    def test_so_se_revisa_o_que_foi_respondido(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(self.revisar()).status_code, 404)

    def test_menor_de_idade_pede_o_responsavel_na_revisao(self):
        """O link não pergunta pelo responsável; a revisão passa pela mesma
        validação de qualquer cadastro, que o exige."""
        nascimento = (date.today() - timedelta(days=10 * 365)).isoformat()
        self.client.post(self.link(), {**FORMULARIO, 'data_nascimento': nascimento})
        self.client.force_login(self.ana)
        resposta = self.client.post(self.revisar(), envio_de(self.client.get(self.revisar())))
        self.assertContains(resposta, 'precisa de ao menos um responsável legal')
        self.assertFalse(Paciente.todos.exists())
        self.convite.refresh_from_db()
        self.assertEqual(self.convite.situacao, 'respondido')

    def test_cpf_de_quem_ja_e_paciente_vira_erro_no_campo(self):
        Paciente.todos.create(
            psicologo=self.ana, nome_completo='Helena Antiga', cpf='11144477735')
        self.client.post(self.link(), FORMULARIO)
        self.client.force_login(self.ana)
        resposta = self.client.post(self.revisar(), envio_de(self.client.get(self.revisar())))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'Já existe um paciente com este CPF.')
        self.convite.refresh_from_db()
        self.assertEqual(self.convite.situacao, 'respondido')

    def test_outro_psicologo_nao_ve_nao_revisa_nem_cancela(self):
        self.client.post(self.link(), FORMULARIO)
        self.client.force_login(self.bruno)
        self.assertNotContains(self.client.get(reverse('convites_de_cadastro')), 'Helena')
        self.assertEqual(self.client.get(self.revisar()).status_code, 404)
        cancelar = reverse('cancelar_convite_de_cadastro', args=[self.convite.pk])
        self.assertEqual(self.client.post(cancelar).status_code, 404)
        self.assertTrue(ConviteDeCadastro.todos.filter(pk=self.convite.pk).exists())

    def test_cancelar_apaga_o_link_e_a_resposta_mas_nao_o_que_ja_virou_cadastro(self):
        self.client.post(self.link(), FORMULARIO)
        self.client.force_login(self.ana)
        cancelar = reverse('cancelar_convite_de_cadastro', args=[self.convite.pk])
        self.client.post(cancelar)
        self.assertFalse(ConviteDeCadastro.todos.exists())

        aceito, _ = servicos.gerar_convite(self.ana)
        servicos.aceitar_convite(
            aceito, Paciente.todos.create(psicologo=self.ana, nome_completo='Helena Prado'))
        cancelar = reverse('cancelar_convite_de_cadastro', args=[aceito.pk])
        self.assertEqual(self.client.post(cancelar).status_code, 404)
        self.assertTrue(ConviteDeCadastro.todos.filter(pk=aceito.pk).exists())
