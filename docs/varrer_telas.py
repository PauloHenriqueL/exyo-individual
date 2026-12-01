"""Varre as telas do app: um exemplo por padrão de URL, em 1440 e 390px."""
import json, re, sys
from pathlib import Path
from urllib.parse import urljoin, urlparse
from playwright.sync_api import sync_playwright

BASE = 'http://localhost:8003'
SAIDA = Path(sys.argv[1]); SAIDA.mkdir(parents=True, exist_ok=True)
SO = sys.argv[2:]  # opcional: só estas URLs
PULAR = re.compile(r'/(sair|exportar|baixar|apagar|excluir|remover|cancelar|estornar|isentar|'
                   r'desfazer|encerrar|retomar|duplicar|dispensar|vistas|disparar|webhook|'
                   r'transcrever|admin|pagar|receber|reenviar|gerar)\b|/(pdf|docx)/?$')


def padrao(path):
    return re.sub(r'/\d+', '/N', path)


def entrar(page):
    page.goto(BASE + '/entrar/')
    page.fill('input[name=username]', 'demo@exemplo.com.br')
    page.fill('input[name=password]', 'demo-hamilton-2026')
    page.click('form button')
    page.wait_for_load_state('networkidle')


relatorio = []
with sync_playwright() as p:
    nav = p.chromium.launch()
    ctx = nav.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    erros = []
    page.on('console', lambda m: m.type == 'error' and erros.append(m.text))
    page.on('pageerror', lambda e: erros.append(str(e)))
    entrar(page)
    # o tour de boas-vindas aparece uma vez só: marcar como visto
    fila = SO[:] if SO else ['/']
    vistos, urls = set(), []
    while fila:
        url = fila.pop(0)
        pad = padrao(urlparse(url).path)
        if pad in vistos:
            continue
        vistos.add(pad)
        r = page.goto(BASE + url)
        urls.append(url)
        if SO:
            continue
        for href in page.eval_on_selector_all('a[href]', 'as => as.map(a => a.getAttribute("href"))'):
            if not href or href.startswith(('#', 'mailto:', 'tel:', 'http', 'javascript')):
                continue
            path = urlparse(urljoin(BASE + url, href)).path
            if PULAR.search(path) or padrao(path) in vistos:
                continue
            fila.append(path)
    for largura, alt, nome in [(1440, 900, 'd'), (390, 844, 'm')]:
        page.set_viewport_size({'width': largura, 'height': alt})
        for url in urls:
            erros.clear()
            r = page.goto(BASE + url)
            page.wait_for_load_state('networkidle')
            larg = page.evaluate('document.documentElement.scrollWidth')
            arq = nome + '_' + (re.sub(r'[^a-z0-9]+', '_', url).strip('_') or 'painel') + '.png'
            page.screenshot(path=str(SAIDA / arq), full_page=True)
            relatorio.append({'url': url, 'w': largura, 'status': r.status if r else None,
                              'rola': larg > largura, 'scrollW': larg, 'erros': erros[:3], 'img': arq})
    nav.close()

(SAIDA / 'relatorio.json').write_text(json.dumps(relatorio, indent=1, ensure_ascii=False))
for x in relatorio:
    if x['status'] != 200 or x['rola'] or x['erros']:
        print(x['w'], x['status'], x['url'], 'ROLA %s' % x['scrollW'] if x['rola'] else '', x['erros'])
print(len(relatorio) // 2, 'telas')
