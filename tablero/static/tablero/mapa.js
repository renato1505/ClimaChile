const mapaElemento = document.querySelector('#mapa-climatico');
const mapaEstado = document.querySelector('#map-status');
const mapaCiudades = JSON.parse(document.querySelector('#mapa-ciudades').textContent);
const formatoValor = new Intl.NumberFormat('es-CL', {
    minimumFractionDigits: 1, maximumFractionDigits: 1,
});

function textoMedicion({ valor, unidad }) {
    return valor === null ? 'No disponible' : formatoValor.format(valor) + ' ' + unidad;
}

function contenidoMarcador(ciudad) {
    const contenido = document.createElement('div');
    contenido.className = 'city-popup';
    const titulo = document.createElement('strong');
    titulo.textContent = ciudad.nombre;
    const mediciones = document.createElement('dl');
    for (const medicion of ciudad.mediciones) {
        const nombre = document.createElement('dt');
        const valor = document.createElement('dd');
        nombre.textContent = medicion.nombre;
        valor.textContent = textoMedicion(medicion);
        mediciones.append(nombre, valor);
    }
    contenido.append(titulo, mediciones);
    return contenido;
}

async function cargarMapa() {
    mapaEstado.hidden = false;
    const respuesta = await fetch(mapaElemento.dataset.geometria);
    if (!respuesta.ok) throw new Error('No se pudo cargar la cartografía');
    const geometria = await respuesta.json();
    mapaElemento.hidden = false;
    const mapa = L.map(mapaElemento, { minZoom: 3, maxZoom: 9, scrollWheelZoom: false });
    const ciudades = L.latLngBounds(mapaCiudades.map(({ latitud, longitud }) => [latitud, longitud]));
    const ajustar = () => mapa.fitBounds(ciudades, { padding: [33, 42], maxZoom: 7, animate: false });
    ajustar();
    mapa.attributionControl.addAttribution('<a href="https://www.naturalearthdata.com/">Natural Earth</a>');
    const paises = L.geoJSON(geometria, {
        interactive: false,
        style: ({ properties }) => properties.code === 'CHL'
            ? { color: '#477386', weight: 1.3, fillColor: '#cbdfd9', fillOpacity: 1 }
            : { color: '#bacbc9', weight: 1, fillColor: '#e8eddf', fillOpacity: 1 },
    }).addTo(mapa);

    const nombres = { CHL: 'CHILE', ARG: 'ARGENTINA', PER: 'PERÚ', BOL: 'BOLIVIA' };
    const etiquetas = [
        ['CHL', -30.2, -70.7], ['ARG', -36.7, -65.4],
        ['PER', -15.3, -73.7], ['BOL', -19.1, -64.8],
    ];
    for (const [codigo, latitud, longitud] of etiquetas) {
        L.marker([latitud, longitud], {
            interactive: false, keyboard: false, zIndexOffset: -1000,
            icon: L.divIcon({ className: 'country-label', html: nombres[codigo], iconSize: [86, 16] }),
        }).addTo(mapa);
    }

    const marcadores = new Map();
    for (const ciudad of mapaCiudades) {
        const nombreMarcador = ciudad.nombre + ' · ' + ciudad.nivel;
        const marcador = L.marker([ciudad.latitud, ciudad.longitud], {
            title: nombreMarcador, alt: nombreMarcador,
            icon: L.divIcon({ className: 'map-marker', iconSize: [20, 20] }),
        }).bindPopup(contenidoMarcador(ciudad)).addTo(mapa);
        marcador.getElement().style.setProperty('--dot', ciudad.color);
        marcador.getElement().setAttribute('aria-label', nombreMarcador);
        marcadores.set(ciudad.slug, marcador);
    }

    const chile = paises.getLayers().find(capa => capa.feature.properties.code === 'CHL');
    const continente = chile.getBounds();
    document.querySelector('[data-map-view="ciudades"]').addEventListener('click', ajustar);
    document.querySelector('[data-map-view="chile"]').addEventListener('click', () => {
        mapa.fitBounds([[continente.getSouth(), -77], [continente.getNorth(), -66]], { padding: [18, 18], animate: false });
    });
    document.querySelector('.map-controls').hidden = false;
    for (const boton of document.querySelectorAll('[data-city]')) {
        boton.hidden = false;
        boton.previousElementSibling.hidden = true;
        boton.addEventListener('click', () => {
            const marcador = marcadores.get(boton.dataset.city);
            mapa.setView(marcador.getLatLng(), Math.max(mapa.getZoom(), 6), { animate: false });
            marcador.openPopup();
            marcador.getElement().focus({ preventScroll: true });
            mapaElemento.scrollIntoView({ block: 'nearest' });
        });
    }
    mapaEstado.hidden = true;
}

cargarMapa().catch(() => {
    mapaElemento.hidden = true;
    mapaEstado.textContent = 'No se pudo cargar el mapa geográfico. La comparación por ciudad sigue disponible.';
});
