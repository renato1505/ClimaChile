"""Contrasta las nueve combinaciones del mapa con consultas directas a Open-Meteo."""
import argparse
from datetime import datetime, timedelta
from html.parser import HTMLParser
import json
from statistics import mean
from zoneinfo import ZoneInfo

import requests

API = 'https://archive-api.open-meteo.com/v1/archive'
CIUDADES = {
    'santiago': ('Santiago', -33.45, -70.66),
    'valparaiso': ('Valparaíso', -33.05, -71.62),
    'concepcion': ('Concepción', -36.83, -73.05),
    'temuco': ('Temuco', -38.74, -72.60),
    'puerto_montt': ('Puerto Montt', -41.47, -72.94),
}
VARIABLES = (
    ('temperatura', 'temperature_2m_mean', mean, '°C'),
    ('precipitacion', 'precipitation_sum', sum, 'mm'),
    ('viento', 'wind_speed_10m_mean', mean, 'km/h'),
)


class DatosMapa(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.marcadores = None
        self.fechas = []
        self.orden = []
        self.extremos = []
        self.en_extremos = False
        self.en_script = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        if tag == 'button' and 'data-city' in atributos:
            self.orden.append(atributos['data-city'])
        if tag == 'dl' and atributos.get('class') == 'map-extremes':
            self.en_extremos = True
        if tag == 'script' and atributos.get('id') == 'mapa-ciudades':
            self.en_script = True
        if tag == 'time':
            self.fechas.append(atributos['datetime'])

    def handle_endtag(self, tag):
        if tag == 'dl':
            self.en_extremos = False
        if tag == 'script':
            self.en_script = False

    def handle_data(self, data):
        if self.en_extremos:
            self.extremos.append(data)
        if self.en_script:
            self.marcadores = json.loads(data)


def consultar_referencias(inicio, fin):
    referencias = {}
    fechas = [(inicio + timedelta(days=i)).isoformat() for i in range((fin - inicio).days + 1)]
    for slug, (_, latitud, longitud) in CIUDADES.items():
        respuesta = requests.get(API, params={
            'latitude': latitud, 'longitude': longitud, 'start_date': inicio.isoformat(),
            'end_date': fin.isoformat(), 'timezone': 'America/Santiago',
            'daily': ','.join(variable[1] for variable in VARIABLES),
            'temperature_unit': 'celsius', 'precipitation_unit': 'mm', 'wind_speed_unit': 'kmh',
        }, timeout=30)
        respuesta.raise_for_status()
        diario = respuesta.json()['daily']
        assert diario['time'] == fechas
        referencias[slug] = diario
    return referencias


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', help='URL local o pública de ClimaChile')
    args = parser.parse_args()
    base = args.base.rstrip('/')
    hasta = datetime.now(ZoneInfo('America/Santiago')).date() - timedelta(days=7)
    referencias = consultar_referencias(hasta - timedelta(days=29), hasta)

    for variable, _, _, unidad in VARIABLES:
        for dias in (7, 14, 30):
            respuesta = requests.get(base + '/mapa/', params={'dias': dias, 'variable': variable}, timeout=90)
            respuesta.raise_for_status()
            assert respuesta.url.startswith(base + '/mapa/')
            html = respuesta.text
            assert 'Mapa climático de Chile' in html
            assert 'Datos no disponibles' not in html and 'Datos incompletos' not in html
            assert f'value="{variable}" selected' in html and f'value="{dias}" selected' in html
            datos = DatosMapa(html)
            assert datos.fechas == [(hasta - timedelta(days=dias - 1)).isoformat(), hasta.isoformat()]
            assert len(datos.marcadores) == len(CIUDADES)
            esperados = {}
            for marcador in datos.marcadores:
                slug = marcador['slug']
                assert (marcador['nombre'], marcador['latitud'], marcador['longitud']) == CIUDADES[slug]
                for medicion, (clave, campo, agregar, unidad_medicion) in zip(marcador['mediciones'], VARIABLES, strict=True):
                    esperado = round(agregar(referencias[slug][campo][-dias:]), 1)
                    assert medicion['valor'] == esperado, (slug, clave, dias, medicion, esperado)
                    assert medicion['unidad'] == unidad_medicion
                    if clave == variable:
                        esperados[slug] = esperado
                        assert marcador['valor'] == esperado
            assert esperados.keys() == CIUDADES.keys()
            minimo, maximo = min(esperados.values()), max(esperados.values())
            assert f'Leyenda · {unidad}' in html
            assert datos.orden == sorted(CIUDADES, key=lambda slug: -esperados[slug])
            mayores, menores = ' '.join(datos.extremos).split('Menor valor', 1)
            for slug, esperado in esperados.items():
                nombre = CIUDADES[slug][0]
                assert (nombre in mayores) == (esperado == maximo)
                assert (nombre in menores) == (esperado == minimo)
            for marcador in datos.marcadores:
                if minimo == maximo:
                    nivel = 'Valor único'
                else:
                    fraccion = (marcador['valor'] - minimo) / (maximo - minimo)
                    nivel = ('Bajo', 'Medio', 'Alto')[min(2, int(3 * fraccion))]
                assert marcador['nivel'] == nivel
            print(f'OK mapa: {variable}, {dias} días, cinco coordenadas y métricas contrastadas', flush=True)


if __name__ == '__main__':
    main()
