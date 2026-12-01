"""Montagem da grade semanal da agenda.

Geometria e sobreposição de eventos. Não conhece models: recebe objetos com
`inicio`, `fim`, `data` e `de_fundo`, e devolve posição. Assim serve tanto para
`Sessao` quanto para `Bloqueio`.
"""

from datetime import date, timedelta

from core.datas import minutos_do_dia  # noqa: F401  (reexportado para servicos)

HORA_INICIAL = 7
HORA_FINAL = 21
ALTURA_HORA = 58  # px por hora, precisa casar com o CSS


def posicionar(eventos: list) -> list:
    """Distribui eventos sobrepostos em colunas lado a lado.

    Agrupa por cadeia de sobreposição (A cruza B, B cruza C → os três no mesmo
    grupo) e, dentro do grupo, encaixa cada evento na primeira coluna livre.
    Eventos de fundo não entram aqui: ocupam a largura toda, atrás.
    """
    ordenados = sorted(
        eventos,
        key=lambda e: (minutos_do_dia(e.inicio), -minutos_do_dia(e.fim)),
    )

    saida: list = []
    grupo: list = []
    fim_do_grupo = -1

    def fechar():
        nonlocal grupo, fim_do_grupo
        largura = max((e.coluna + 1 for e in grupo), default=1)
        for e in grupo:
            e.colunas = largura
        saida.extend(grupo)
        grupo = []
        fim_do_grupo = -1

    for evento in ordenados:
        inicio = minutos_do_dia(evento.inicio)
        fim = minutos_do_dia(evento.fim)

        if grupo and inicio >= fim_do_grupo:
            fechar()

        ocupadas = {e.coluna for e in grupo if minutos_do_dia(e.fim) > inicio}
        coluna = 0
        while coluna in ocupadas:
            coluna += 1

        evento.coluna = coluna
        evento.colunas = 1
        grupo.append(evento)
        fim_do_grupo = max(fim_do_grupo, fim)

    if grupo:
        fechar()
    return saida


def geometria(evento, janela: dict) -> dict:
    """Posição e tamanho do bloco, já como texto pronto para o CSS.

    Devolvemos string, e não float, de propósito: com LANGUAGE_CODE='pt-br' o
    Django localiza números no template e escreve `top:290,0px` — vírgula
    decimal, que é CSS inválido e faz o navegador descartar a regra inteira.
    Valor de CSS não é número para leitura humana.
    """
    hora_inicial = janela['hora_inicial']
    topo = (minutos_do_dia(evento.inicio) - hora_inicial * 60) / 60 * ALTURA_HORA
    altura = max(
        22,
        (minutos_do_dia(evento.fim) - minutos_do_dia(evento.inicio)) / 60 * ALTURA_HORA,
    )
    largura_pct = 100 / evento.colunas
    return {
        'topo': f'{topo:.1f}',
        'altura': f'{altura - 2:.1f}',
        'esquerda': f'{evento.coluna * largura_pct:.4f}',
        'largura': f'{largura_pct:.4f}',
        'cabe_intervalo': altura > 34,
    }
