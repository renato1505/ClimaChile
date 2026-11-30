"""Prueba las tres vistas en Edge. Puede guardar capturas en una carpeta local."""
import argparse
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def abrir(pagina, url):
    respuesta = pagina.goto(url, wait_until='load', timeout=120_000)
    esperado = urlsplit(url)
    recibido = urlsplit(respuesta.url)
    assert respuesta.status == 200 and recibido[:3] == esperado[:3], respuesta.url


def ventana(contexto, incidencias):
    pagina = contexto.new_page()
    pagina.on('pageerror', lambda error: incidencias.append(str(error)))
    pagina.on('console', lambda evento: incidencias.append(evento.text) if evento.type == 'error' else None)
    pagina.on('response', lambda respuesta: incidencias.append(f'{respuesta.status} {respuesta.url}')
              if respuesta.status >= 400 and '/static/tablero/' in respuesta.url else None)
    return pagina


def captura(pagina, destino, nombre):
    if destino:
        pagina.screenshot(path=destino / nombre, full_page=True, animations='disabled')


def cabe_en_pantalla(pagina):
    ancho = pagina.evaluate('document.documentElement.scrollWidth - window.innerWidth')
    assert ancho <= 1, f'Desbordamiento horizontal de {ancho}px'


def mapa_interactivo(pagina, unidad):
    expect(pagina.locator('#map-status')).to_be_hidden()
    expect(pagina.locator('#mapa-climatico')).to_be_visible(timeout=12_000)
    expect(pagina.locator('.leaflet-overlay-pane path')).to_have_count(7)
    expect(pagina.locator('.map-marker')).to_have_count(5)
    expect(pagina.locator('.city-list li')).to_have_count(5)
    expect(pagina.get_by_label('Leyenda de colores')).to_contain_text(unidad)
    mapa = pagina.locator('#mapa-climatico').bounding_box()
    for marcador in pagina.locator('.map-marker').all():
        posicion = marcador.bounding_box()
        assert mapa['x'] <= posicion['x'] <= mapa['x'] + mapa['width'] - posicion['width']
        assert mapa['y'] <= posicion['y'] <= mapa['y'] + mapa['height'] - posicion['height']
        assert marcador.evaluate('(el) => getComputedStyle(el).backgroundColor') != 'rgba(0, 0, 0, 0)'
    cabe_en_pantalla(pagina)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', help='URL local o pública')
    parser.add_argument('--capturas', type=Path)
    parser.add_argument('--github', help='URL del apartado del README publicado')
    args = parser.parse_args()
    base = args.base.rstrip('/')
    destino = args.capturas
    if destino:
        destino.mkdir(parents=True, exist_ok=True)
    incidencias = []

    with sync_playwright() as reproducir:
        navegador = reproducir.chromium.launch(channel='msedge')
        escritorio = navegador.new_context(viewport={'width': 1440, 'height': 1050}, locale='es-CL')
        pagina = ventana(escritorio, incidencias)
        abrir(pagina, base + '/')
        expect(pagina.get_by_role('heading', name='Panorama del clima')).to_be_visible()
        expect(pagina.locator('.chart img')).to_have_count(2)
        cabe_en_pantalla(pagina)
        captura(pagina, destino, '01-vista-general.png')

        pagina.get_by_role('link', name='Vista de detalle').click(timeout=120_000)
        expect(pagina.get_by_role('heading', name='Exploración detallada')).to_be_visible(timeout=90_000)
        expect(pagina.locator('.chart img')).to_have_count(3)
        cabe_en_pantalla(pagina)
        captura(pagina, destino, '02-vista-detalle.png')

        pagina.get_by_role('link', name='Mapa climático').click(timeout=120_000)
        expect(pagina.get_by_role('heading', name='Mapa climático de Chile')).to_be_visible(timeout=90_000)
        mapa_interactivo(pagina, '°C')
        pagina.get_by_role('button', name='Ver Chile continental').click()
        expect(pagina.locator('[data-map-view="chile"]')).to_be_visible()
        pagina.wait_for_function("""() => {
            const y = [...document.querySelectorAll('.map-marker')].map(el => el.getBoundingClientRect().y);
            return Math.max(...y) - Math.min(...y) < 180;
        }""")
        captura(pagina, destino, '03-mapa-climatico.png')
        pagina.get_by_role('button', name='Ver ciudades').click()
        pagina.wait_for_function("""() => {
            const y = [...document.querySelectorAll('.map-marker')].map(el => el.getBoundingClientRect().y);
            return Math.max(...y) - Math.min(...y) > 180;
        }""")
        captura(pagina, destino, '04-mapa-temperatura.png')

        for variable, dias, unidad, nombre in (
            ('precipitacion', '30', 'mm', '05-mapa-precipitaciones.png'),
            ('viento', '7', 'km/h', '06-mapa-viento.png'),
        ):
            pagina.select_option('[name=variable]', variable)
            pagina.select_option('[name=dias]', dias)
            with pagina.expect_navigation(timeout=120_000):
                pagina.get_by_role('button', name='Aplicar filtros').click()
            consulta = parse_qs(urlsplit(pagina.url).query)
            assert consulta['variable'] == [variable] and consulta['dias'] == [dias]
            mapa_interactivo(pagina, unidad)
            captura(pagina, destino, nombre)

        marcador = pagina.locator('.map-marker[title^="Santiago"]')
        marcador.click()
        popup = pagina.locator('.leaflet-popup')
        expect(popup).to_contain_text('Santiago')
        expect(popup).to_contain_text('°C')
        expect(popup).to_contain_text('mm')
        expect(popup).to_contain_text('km/h')
        captura(pagina, destino, '07-marcador-santiago.png')
        pagina.get_by_role('button', name='Mostrar Puerto Montt en el mapa').click()
        expect(popup.filter(has_text='Puerto Montt')).to_be_visible()
        pagina.get_by_role('link', name='Vista general').click(timeout=120_000)
        expect(pagina.get_by_role('heading', name='Panorama del clima')).to_be_visible(timeout=90_000)
        assert parse_qs(urlsplit(pagina.url).query)['dias'] == ['7']

        movil = navegador.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True, locale='es-CL')
        telefono = ventana(movil, incidencias)
        for ruta, titulo in (('/', 'Panorama del clima'), ('/detalle/', 'Exploración detallada')):
            abrir(telefono, base + ruta + '?ciudad=temuco&dias=30')
            expect(telefono.get_by_role('heading', name=titulo)).to_be_visible()
            cabe_en_pantalla(telefono)
        abrir(telefono, base + '/mapa/?variable=temperatura&dias=14')
        mapa_interactivo(telefono, '°C')
        captura(telefono, destino, '08-version-movil.png')
        telefono.locator('.map-marker[title^="Concepción"]').tap()
        expect(telefono.locator('.leaflet-popup')).to_contain_text('Concepción')
        assert not incidencias, incidencias

        if args.github:
            repositorio = escritorio.new_page()
            abrir(repositorio, args.github)
            titulo = repositorio.get_by_role('heading', name='Cambios de la segunda iteración', exact=True)
            expect(titulo).to_be_visible(timeout=30_000)
            titulo.evaluate("""(el) => {
                el.scrollIntoView({block: 'start', behavior: 'instant'});
                window.scrollBy({top: -24, behavior: 'instant'});
            }""")
            expect(titulo).to_be_in_viewport()
            if destino:
                repositorio.screenshot(path=destino / '09-github-segunda-iteracion.png', animations='disabled')
        navegador.close()
    print('OK Edge: escritorio y móvil, navegación, filtros, marcadores, leyenda y consola.', flush=True)


if __name__ == '__main__':
    main()
