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
    if (new URL(link.href, location.href).origin === location.origin) agendar();
  });

  document.addEventListener('submit', function (evento) {
    if (!evento.defaultPrevented) agendar();
  });

  // Voltar pelo histórico restaura a página do cache, com a barra junto.
  window.addEventListener('pageshow', function () {
    clearTimeout(espera);
    if (barra) { barra.remove(); barra = null; }
  });
})();
