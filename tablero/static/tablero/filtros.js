const filtros = document.querySelector('[data-filtros]');
const estadoFiltros = filtros.querySelector('.filter-status');
const aplicar = filtros.querySelector('button[type="submit"]');

filtros.addEventListener('submit', () => {
    estadoFiltros.hidden = false;
    aplicar.disabled = true;
});
window.addEventListener('pageshow', () => {
    estadoFiltros.hidden = true;
    aplicar.disabled = false;
});
