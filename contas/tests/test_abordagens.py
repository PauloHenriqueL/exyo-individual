"""O catálogo fechado de abordagens e de outras áreas (ADR-107)."""

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase

from contas import abordagens

Psicologo = get_user_model()


class Catalogo(SimpleTestCase):
    def test_nenhum_codigo_repetido_e_outra_e_o_ultimo(self):
        for catalogo in (abordagens.ABORDAGENS, abordagens.AREAS):
            codigos = [codigo for codigo, _ in catalogo]
            self.assertEqual(len(codigos), len(set(codigos)))
            self.assertEqual(codigos[-1], abordagens.OUTRA)

    def test_avaliacao_neuropsicologica_e_area_e_nao_abordagem(self):
        """Nas duas listas, a mesma pessoa contaria duas vezes e nenhum número fecharia."""
        self.assertIn('AVALIACAO_NEUROPSICOLOGICA', dict(abordagens.AREAS))
        self.assertNotIn('AVALIACAO_NEUROPSICOLOGICA', dict(abordagens.ABORDAGENS))

    def test_descrever_usa_a_ordem_do_catalogo_e_poe_o_escrito_no_fim(self):
        texto = abordagens.descrever(
            ['TERAPIA_DO_ESQUEMA', abordagens.OUTRA, 'GESTALT'],
            abordagens.ABORDAGENS, 'Esquizoanálise')
        self.assertEqual(texto, 'Gestalt-terapia, Terapia do esquema, Esquizoanálise')

    def test_descrever_ignora_o_escrito_se_outra_nao_estiver_marcada(self):
        texto = abordagens.descrever(['GESTALT'], abordagens.ABORDAGENS, 'Esquizoanálise')
        self.assertEqual(texto, 'Gestalt-terapia')


class AbordagemDescrita(SimpleTestCase):
    """O texto que vai para o prompt da síntese e para os documentos do prontuário."""

    def test_monta_o_texto_a_partir_dos_codigos(self):
        psicologo = Psicologo(abordagens=['TCC', 'OUTRA'], abordagem_outra='EMDR')
        self.assertEqual(psicologo.abordagem_descrita,
                         'Terapia cognitivo-comportamental (TCC), EMDR')

    def test_sem_abordagem_o_texto_e_vazio(self):
        """O prontuário cai então no rótulo genérico, "Psicologia Clínica"."""
        self.assertEqual(Psicologo().abordagem_descrita, '')
