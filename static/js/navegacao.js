// Barra fina de progresso no topo, nas navegações que demoram (servidor
// acordando, tela pesada). Só aparece depois de 180 ms, para não piscar numa
// troca rápida. Sem JavaScript, o indicador do próprio navegador basta.
(function () {
  var barra = null, espera = null;

  function mostrar() {
    if (barra) return;
    barra = document.createElement('div');
    barra.className = 'barra-progresso';
    document.body.appendChild(barra);
    requestAnimationFrame(function () { barra.style.width = '82%'; });
  }

  // Download (PDF, DOCX) não troca de página: passado um tempo, o botão volta.
  function ocupar(botao) {
    botao.setAttribute('aria-busy', 'true');
    setTimeout(function () { botao.removeAttribute('aria-busy'); }, 8000);
  }

  function agendar() {
    clearTimeout(espera);
    espera = setTimeout(mostrar, 180);
  }

  document.addEventListener('click', function (evento) {
    if (evento.defaultPrevented || evento.button !== 0 ||
        evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return;
    var link = evento.target.closest('a[href]');
    if (!link || link.target === '_blank' || link.hasAttribute('download')) return;
    var href = link.getAttribute('href');
    if (href.charAt(0) === '#') return;
    if (new URL(link.href, location.href).origin !== location.origin) return;
    agendar();
    if (link.classList.contains('botao')) ocupar(link);
  });

  // O botão que enviou gira e não aceita outro clique: sem retorno, a pessoa
  // clica de novo (no login, com o servidor acordando, leva segundos).
  document.addEventListener('submit', function (evento) {
    if (evento.defaultPrevented) return;
    agendar();
    var botao = evento.submitter;
    if (botao && botao.classList.contains('botao') && !evento.target.target) {
      ocupar(botao);
    }
  });

  // Voltar pelo histórico restaura a página do cache, com a barra junto.
  window.addEventListener('pageshow', function () {
    clearTimeout(espera);
    if (barra) { barra.remove(); barra = null; }
    document.querySelectorAll('.botao[aria-busy="true"]').forEach(function (botao) {
      botao.removeAttribute('aria-busy');
    });
  });
})();
