document.documentElement.classList.add('js-anima');

document.addEventListener('DOMContentLoaded', () => {
  const botao = document.querySelector('.abrir-menu');
  const menu = document.getElementById('menu-site');
  botao.addEventListener('click', () => {
    const aberto = menu.classList.toggle('aberto');
    botao.setAttribute('aria-expanded', aberto);
  });
  menu.addEventListener('click', (e) => {
    if (e.target.closest('a')) { menu.classList.remove('aberto'); botao.setAttribute('aria-expanded', false); }
  });

  const observador = new IntersectionObserver((entradas) => {
    for (const entrada of entradas) {
      if (!entrada.isIntersecting) continue;
      entrada.target.classList.add('visivel');
      observador.unobserve(entrada.target);
    }
  }, { threshold: 0.15 });
  document.querySelectorAll('[data-revela]').forEach((el) => observador.observe(el));
});
