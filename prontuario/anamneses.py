"""A anamnese por temas: o roteiro do psicólogo e as respostas de cada paciente."""

from django.db import transaction
from django.db.models import Max

from auditoria.api import Acao, registrar

from .models import Anamnese, RespostaDeAnamnese, TemaDeAnamnese
from .temas import TEMAS_SUGERIDOS


def roteiro(psicologo, *, com_arquivados: bool = False):
    """Os temas do psicólogo, na ordem dele. Na primeira vez, cria os sugeridos."""
    temas = TemaDeAnamnese.objetos.do(psicologo)
    if not temas.exists():
        for i, (titulo, ajuda) in enumerate(TEMAS_SUGERIDOS, 1):
            TemaDeAnamnese.todos.create(
                psicologo=psicologo, titulo=titulo, ajuda=ajuda, ordem=i * 10)
    return temas if com_arquivados else temas.filter(arquivado=False)


def anamnese_de(psicologo, paciente) -> Anamnese | None:
    return Anamnese.objetos.do(psicologo).filter(paciente=paciente).first()


def blocos(psicologo, anamnese: Anamnese | None) -> list[tuple[TemaDeAnamnese, str]]:
    """(tema, texto) a mostrar: o roteiro de hoje, mais os temas arquivados
    que este paciente já respondeu — arquivar não some com o que foi escrito."""
    temas = list(roteiro(psicologo))
    textos = {}
    if anamnese is not None:
        for resposta in anamnese.respostas.select_related('tema'):
            textos[resposta.tema_id] = resposta.texto
            if resposta.tema.arquivado and resposta.texto:
                temas.append(resposta.tema)
    temas.sort(key=lambda tema: (tema.ordem, tema.pk))
    return [(tema, textos.get(tema.pk, '')) for tema in temas]


@transaction.atomic
def salvar(psicologo, paciente, textos: dict[int, str]) -> Anamnese | None:
    """Grava o que foi escrito. `textos` é {id do tema: texto}.

    Anamnese que ainda não existe e chega sem uma linha escrita **não é
    criada**: abrir a tela e sair não deixa registro clínico vazio para trás.
    """
    textos = {tema_id: texto.strip() for tema_id, texto in textos.items()}
    anamnese = anamnese_de(psicologo, paciente)
    if anamnese is None:
        if not any(textos.values()):
            return None
        anamnese = Anamnese.todos.create(psicologo=psicologo, paciente=paciente)

    respostas = {r.tema_id: r for r in anamnese.respostas.select_related('tema')}
    temas = TemaDeAnamnese.objetos.do(psicologo).in_bulk(textos.keys() - respostas.keys())
    mexidos = []
    for tema_id, texto in textos.items():
        resposta = respostas.get(tema_id)
        if resposta is None:
            if texto:
                RespostaDeAnamnese.todos.create(
                    psicologo=psicologo, anamnese=anamnese, tema=temas[tema_id], texto=texto)
                mexidos.append(temas[tema_id].titulo)
        elif resposta.texto != texto:
            resposta.texto = texto
            resposta.save(update_fields=['texto', 'atualizado_em'])
            mexidos.append(resposta.tema.titulo)
    if mexidos:
        anamnese.save(update_fields=['atualizado_em'])
        # A trilha diz **quais temas** mudaram — o título é do roteiro do
        # psicólogo —, nunca o que foi escrito neles.
        registrar(Acao.ALTERAR, anamnese, mexidos)
    return anamnese


def criar_tema(psicologo, titulo: str, ajuda: str = '') -> TemaDeAnamnese:
    """Um tema novo, no fim do roteiro."""
    roteiro(psicologo)  # o sugerido nasce antes do primeiro tema próprio
    ultima = TemaDeAnamnese.objetos.do(psicologo).aggregate(maior=Max('ordem'))['maior']
    return TemaDeAnamnese.todos.create(
        psicologo=psicologo, titulo=titulo, ajuda=ajuda, ordem=ultima + 10)


def arquivar(tema: TemaDeAnamnese, *, arquivado: bool = True) -> None:
    tema.arquivado = arquivado
    tema.save(update_fields=['arquivado', 'atualizado_em'])


@transaction.atomic
def mover(tema: TemaDeAnamnese, *, para_cima: bool) -> None:
    """Troca a ordem com o vizinho: um passo de cada vez, que é como se
    organiza uma lista curta. Na ponta, não faz nada."""
    vizinhos = TemaDeAnamnese.objetos.do(tema.psicologo).filter(arquivado=False)
    vizinho = (vizinhos.filter(ordem__lt=tema.ordem).order_by('-ordem').first() if para_cima
               else vizinhos.filter(ordem__gt=tema.ordem).order_by('ordem').first())
    if vizinho is None:
        return
    tema.ordem, vizinho.ordem = vizinho.ordem, tema.ordem
    tema.save(update_fields=['ordem', 'atualizado_em'])
    vizinho.save(update_fields=['ordem', 'atualizado_em'])
