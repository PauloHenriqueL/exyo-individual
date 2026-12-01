"""Endereço e perfil do paciente, e o formato de telefone e CEP por país."""

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.urls import reverse

from core.enderecos import formatar_cep, no_brasil
from pacientes.models import Paciente

from .test_cadastro import BaseAutenticada


class FormatoPorPais(SimpleTestCase):
    """`Paciente.clean()` — só em memória."""

    def test_no_brasil_valem_as_regras_de_sempre(self):
        for campo, valor in [('celular', '+44 20 7946 0958 123'), ('telefone', '123'),
                             ('cep', 'SW1A 1AA'), ('cep', '3014-071')]:
            with self.subTest(campo=campo, valor=valor):
                with self.assertRaises(ValidationError) as erro:
                    Paciente(nome_completo='Daqui', **{campo: valor}).clean()
                self.assertIn(campo, erro.exception.message_dict)

    def test_no_brasil_o_cep_fica_so_com_os_numeros_e_a_mascara_do_telefone_fica(self):
        paciente = Paciente(nome_completo='Daqui', cep='30140-071',
                            celular='(31) 98888-7777', telefone='3133334444')
        paciente.clean()
        self.assertEqual((paciente.cep, paciente.celular), ('30140071', '(31) 98888-7777'))
        self.assertEqual(formatar_cep(paciente.cep), '30140-071')

    def test_fora_do_brasil_aceita_o_formato_do_pais_e_guarda_o_estado_em_texto(self):
        paciente = Paciente(
            nome_completo='Emma Clarke', pais='Reino Unido', celular='+44 20 7946 0958',
            cep='SW1A 1AA', logradouro='Downing Street', numero='10', cidade='Londres',
            estado_exterior='Inglaterra', uf='MG')
        paciente.clean()
        self.assertEqual((paciente.cep, paciente.uf, paciente.estado_exterior),
                         ('SW1A 1AA', '', 'Inglaterra'))
        self.assertEqual(paciente.endereco_em_uma_linha,
                         'Downing Street, 10 · Londres - Inglaterra · SW1A 1AA · Reino Unido')

    def test_pais_em_branco_conta_como_brasil_e_limpa_o_estado_de_fora(self):
        paciente = Paciente(nome_completo='Sem País', pais='', uf='MG', estado_exterior='Sobrou')
        paciente.clean()
        self.assertEqual((paciente.uf, paciente.estado_exterior), ('MG', ''))
        with self.assertRaises(ValidationError):
            Paciente(nome_completo='Outro', pais='', cep='SW1A 1AA').clean()
        for pais in ('', 'Brasil', ' brasil ', 'BR', 'Brazil', None):
            self.assertTrue(no_brasil(pais), pais)
        self.assertFalse(no_brasil('Portugal'))

    def test_absurdo_continua_recusado_la_fora(self):
        for campo, valor in [('celular', '12345'), ('telefone', '1234567890123456'),
                             ('cep', 'codigo longo demais')]:
            with self.subTest(campo=campo, valor=valor):
                with self.assertRaises(ValidationError):
                    Paciente(nome_completo='De Fora', pais='Portugal', **{campo: valor}).clean()


class NoCadastro(BaseAutenticada):
    ENDERECO = {
        'pais': 'Brasil', 'cep': '30140-071', 'logradouro': 'Rua da Bahia',
        'numero': '1200', 'complemento': 'apto 301', 'bairro': 'Lourdes',
        'cidade': 'Belo Horizonte', 'uf': 'MG',
    }
    PERFIL = {
        'profissao': 'Engenheira', 'estado_civil': 'casado',
        'documento_estrangeiro': 'GB123456', 'medicamento': 'Nenhum',
        'data_primeira_sessao': '2026-03-02',
    }

    def test_nada_do_que_e_novo_e_obrigatorio(self):
        self.client.post(reverse('novo_paciente'), self.dados())
        paciente = Paciente.objetos.do(self.ana).get()
        self.assertEqual((paciente.endereco_em_uma_linha, paciente.profissao), ('', ''))

    def test_endereco_e_perfil_sao_gravados_e_aparecem_na_ficha(self):
        self.client.post(reverse('novo_paciente'), self.dados(**self.ENDERECO, **self.PERFIL))
        paciente = Paciente.objetos.do(self.ana).get()
        self.assertEqual(
            paciente.endereco_em_uma_linha,
            'Rua da Bahia, 1200 · apto 301 · Lourdes · Belo Horizonte - MG · 30140-071')
        self.assertEqual(str(paciente.data_primeira_sessao), '2026-03-02')

        ficha = self.client.get(reverse('ficha_paciente', args=[paciente.pk]))
        for trecho in ('Rua da Bahia, 1200', 'Engenheira', 'Casado(a)', 'GB123456',
                       'Medicamento em uso', '02/03/2026'):
            with self.subTest(trecho=trecho):
                self.assertContains(ficha, trecho)

    def test_as_secoes_novas_so_abrem_quando_ha_o_que_mostrar(self):
        vazio = self.client.get(reverse('novo_paciente')).context['formulario']
        self.assertFalse(vazio.endereco_preenchido or vazio.perfil_preenchido)

        self.client.post(reverse('novo_paciente'), self.dados(**self.ENDERECO))
        paciente = Paciente.objetos.do(self.ana).get()
        resposta = self.client.get(reverse('editar_paciente', args=[paciente.pk]))
        formulario = resposta.context['formulario']
        self.assertTrue(formulario.endereco_preenchido)
        self.assertFalse(formulario.perfil_preenchido)
        self.assertContains(resposta, 'value="30140-071"')  # o CEP volta com a máscara

    def test_telefone_e_cep_fora_do_formato_viram_erro_no_campo(self):
        resposta = self.client.post(reverse('novo_paciente'), self.dados(
            celular='123', cep='SW1A 1AA'))
        formulario = resposta.context['formulario']
        self.assertEqual({'celular', 'cep'}, set(formulario.errors))
        self.assertTrue(formulario.endereco_preenchido)
        self.assertFalse(Paciente.objetos.do(self.ana).exists())

    def test_quem_mora_fora_e_cadastrado_com_o_formato_do_pais(self):
        self.client.post(reverse('novo_paciente'), self.dados(
            pais='Reino Unido', cep='SW1A 1AA', celular='+44 20 7946 0958',
            cidade='Londres', estado_exterior='Inglaterra', uf='MG'))
        paciente = Paciente.objetos.do(self.ana).get()
        self.assertEqual((paciente.cep, paciente.uf, paciente.estado_exterior),
                         ('SW1A 1AA', '', 'Inglaterra'))
