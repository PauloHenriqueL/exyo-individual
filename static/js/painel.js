// Marca no painel o que já passou e a próxima sessão, pela hora do aparelho.
function marcarSessoes() {
  const agora = Date.now();
  const linhas = document.querySelectorAll('.sessoes-do-dia > li');
  let proxima = null;
  let aSeguir = 0;
  for (const li of linhas) {
    const passou = new Date(li.dataset.fim) <= agora;
    li.classList.toggle('passou', passou);
    li.classList.remove('proxima');
    li.querySelector('.selo-proxima').hidden = true;
    if (passou) continue;
    aSeguir += 1;
    if (!proxima) proxima = li;
  }
  if (proxima) {
    proxima.classList.add('proxima');
    proxima.querySelector('.selo-proxima').hidden = false;
  }
  const contador = document.querySelector('[data-a-seguir]');
  if (contador) contador.textContent = aSeguir;
}

document.addEventListener('DOMContentLoaded', () => {
  marcarSessoes();
  setInterval(marcarSessoes, 60000);
});
