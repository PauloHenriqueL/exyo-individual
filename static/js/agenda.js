// Linha da hora atual na coluna de hoje da agenda.
function posicionarAgora() {
  const coluna = document.querySelector('.coluna-dia.hoje');
  if (!coluna) return;
  let linha = coluna.querySelector('.agora');
  if (!linha) {
    linha = document.createElement('div');
    linha.className = 'agora';
    linha.setAttribute('aria-hidden', 'true');
    coluna.append(linha);
  }
  const agora = new Date();
  const horas = agora.getHours() + agora.getMinutes() / 60 - Number(coluna.dataset.horaInicial);
  const topo = horas * Number(coluna.dataset.alturaHora);
  linha.hidden = topo < 0 || topo > coluna.scrollHeight;
  linha.style.top = `${topo}px`;
}

document.addEventListener('DOMContentLoaded', () => {
  posicionarAgora();
  setInterval(posicionarAgora, 60000);
});
