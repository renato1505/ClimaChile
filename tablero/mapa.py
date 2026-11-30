import logging
from concurrent.futures import ThreadPoolExecutor
from statistics import mean

from django.core.cache import cache
from django.shortcuts import render

from .views import CIUDADES, ERRORES_DATOS, consultar_diario, contexto_filtros, validar_serie

logger = logging.getLogger(__name__)

METRICAS = {
    'temperatura': ('Temperatura media', '°C', 'temperature_2m_mean', mean),
    'precipitacion': ('Precipitación acumulada', 'mm', 'precipitation_sum', sum),
    'viento': ('Velocidad media del viento', 'km/h', 'wind_speed_10m_mean', mean),
}
CAMPOS_MAPA = ','.join(metrica[2] for metrica in METRICAS.values())
COLORES = ('#74acd0', '#296da4', '#17396a')
SIN_DATOS = '#687688'


def resumen_ciudad(slug, desde, hasta):
    clave = f'mapa-climatico:{slug}:{desde}:{hasta}'
    resumen = cache.get(clave)
    if resumen is not None:
        return resumen

    resumen = dict.fromkeys(METRICAS)
    try:
        diario = consultar_diario(slug, desde, hasta, CAMPOS_MAPA)
    except ERRORES_DATOS as exc:
        logger.warning('Datos del mapa no disponibles para %s: %s', slug, exc)
        return resumen

    for variable, (_, _, campo, agregar) in METRICAS.items():
        try:
            resumen[variable] = round(agregar(validar_serie(diario, campo)), 1)
        except ValueError as exc:
            logger.warning('Serie %s del mapa no disponible para %s: %s', campo, slug, exc)
    if all(valor is not None for valor in resumen.values()):
        cache.set(clave, resumen, timeout=3600)
    return resumen


def mapa_climatico(request):
    contexto = contexto_filtros(request, 'mapa')
    variable = contexto['variable']
    titulo, unidad, _, _ = METRICAS[variable]
    desde, hasta = (contexto[clave].isoformat() for clave in ('desde', 'hasta'))
    with ThreadPoolExecutor(max_workers=len(CIUDADES)) as executor:
        consultas = {slug: executor.submit(resumen_ciudad, slug, desde, hasta) for slug in CIUDADES}
        resumenes = {slug: consulta.result() for slug, consulta in consultas.items()}

    ciudades = []
    for slug, (nombre, latitud, longitud) in CIUDADES.items():
        resumen = resumenes[slug]
        ciudades.append({
            'slug': slug, 'nombre': nombre, 'latitud': latitud, 'longitud': longitud,
            'valor': resumen[variable],
            'mediciones': [
                {'nombre': nombre, 'unidad': unidad, 'valor': resumen[clave]}
                for clave, (nombre, unidad, _, _) in METRICAS.items()
            ],
        })

    disponibles = sorted(
        (ciudad for ciudad in ciudades if ciudad['valor'] is not None),
        key=lambda ciudad: -ciudad['valor'],
    )
    minimo = disponibles[-1]['valor'] if disponibles else None
    maximo = disponibles[0]['valor'] if disponibles else None
    distintos = minimo != maximo
    for ciudad in ciudades:
        valor = ciudad['valor']
        if valor is None:
            ciudad.update(color=SIN_DATOS, nivel='No disponible')
        elif distintos:
            indice = min(2, int(3 * (valor - minimo) / (maximo - minimo)))
            ciudad.update(color=COLORES[indice], nivel=('Bajo', 'Medio', 'Alto')[indice])
        else:
            ciudad.update(color=COLORES[1], nivel='Valor único')

    faltantes = [ciudad for ciudad in ciudades if ciudad['valor'] is None]
    leyenda = list(zip(COLORES, ('Bajo', 'Medio', 'Alto'))) if distintos else []
    if disponibles and not distintos:
        leyenda.append((COLORES[1], 'Valor único'))
    if faltantes:
        leyenda.append((SIN_DATOS, 'No disponible'))

    contexto.update(
        opciones=[(clave, datos[0], datos[1]) for clave, datos in METRICAS.items()],
        titulo_variable=titulo, unidad=unidad, marcadores=ciudades, comparacion=disponibles + faltantes,
        leyenda=leyenda, minimo=minimo, maximo=maximo, distintos=distintos,
        menores=[ciudad['nombre'] for ciudad in disponibles if ciudad['valor'] == minimo],
        mayores=[ciudad['nombre'] for ciudad in disponibles if ciudad['valor'] == maximo],
        disponibles=len(disponibles), faltantes=len(faltantes),
    )
    return render(request, 'tablero/mapa.html', contexto)
