"""Pruebas de fallos sin red ni datos meteorológicos inventados."""
from datetime import date, timedelta
from statistics import mean
from unittest.mock import Mock, patch
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
import requests
from . import mapa, views

@override_settings(ALLOWED_HOSTS=['testserver'])
class DashboardErrorsTests(SimpleTestCase):
    def tearDown(self):
        views.consultar.cache_clear()

    def test_network_errors_are_visible_in_both_views(self):
        for path in ('/', '/detalle/'):
            for error in (requests.Timeout('timeout'), requests.ConnectionError('offline'), requests.HTTPError('503')):
                with self.subTest(path=path, error=type(error).__name__):
                    views.consultar.cache_clear()
                    with patch.object(views.requests, 'get', side_effect=error):
                        response=self.client.get(path)
                    self.assertContains(response, 'Datos no disponibles')
                    self.assertEqual(response.context['graficos'], [])
                    self.assertEqual(response.context['kpis'], [])
                    self.assertNotContains(response, 'data:image/png')

    def test_bad_json_is_handled(self):
        with patch.object(views.requests, 'get', return_value=Mock(json=Mock(side_effect=ValueError('JSON')))):
            self.assertContains(self.client.get('/'), 'Datos no disponibles')

    def test_missing_data_is_rejected_instead_of_becoming_zero(self):
        payloads=[[], {}, {'daily': []}, {'daily': {'time': ['2026-11-17']}},
                  {'daily': {'time': ['2026-11-17'], **{key: [None] for key in views.CAMPOS.split(',')}}}]
        for payload in payloads:
            with self.subTest(payload=payload):
                views.consultar.cache_clear()
                with patch.object(views.requests, 'get', return_value=Mock(json=Mock(return_value=payload))):
                    with self.assertRaises(ValueError):
                        views.consultar('santiago', '2026-11-17', '2026-11-17')

    def test_invalid_filters_fall_back(self):
        for value in ('abc', '0', '-1', '999'):
            with patch.object(views, 'consultar', side_effect=requests.Timeout):
                response=self.client.get('/detalle/', {'ciudad': 'desconocida', 'dias': value})
            self.assertEqual(response.context['ciudad'], 'todas')
            self.assertEqual(response.context['dias'], 14)

    def test_unexpected_date_order_is_rejected(self):
        with patch.object(views.requests, 'get', return_value=Mock(json=Mock(return_value={'daily': {'time': ['2026-11-18','2026-11-17']}}))):
            with self.assertRaises(ValueError):
                views.consultar('santiago', '2026-11-17', '2026-11-18')


@override_settings(ALLOWED_HOSTS=['testserver'])
class MapaClimaticoTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def datos_diarios(self, url, *, params, timeout):
        inicio = date.fromisoformat(params['start_date'])
        fin = date.fromisoformat(params['end_date'])
        dias = (fin - inicio).days + 1
        nivel = list(views.CIUDADES.values()).index(next(
            ciudad for ciudad in views.CIUDADES.values() if ciudad[1] == params['latitude']
        ))
        return Mock(json=Mock(return_value={'daily': {
            'time': [(inicio + timedelta(days=i)).isoformat() for i in range(dias)],
            'temperature_2m_mean': [nivel - 5 + i for i in range(dias)],
            'precipitation_sum': [nivel] * dias,
            'wind_speed_10m_mean': [10 + 2 * nivel + i for i in range(dias)],
        }}))

    def test_nueve_combinaciones_y_agregaciones(self):
        with patch.object(views.requests, 'get', side_effect=self.datos_diarios) as get:
            for variable, unidad in (('temperatura', '°C'), ('precipitacion', 'mm'), ('viento', 'km/h')):
                for dias in (7, 14, 30):
                    with self.subTest(variable=variable, dias=dias):
                        response = self.client.get('/mapa/', {'variable': variable, 'dias': dias, 'ciudad': 'temuco'})
                        self.assertContains(response, 'Mapa climático de Chile')
                        contexto = response.context
                        self.assertEqual(contexto['unidad'], unidad)
                        self.assertEqual((contexto['hasta'] - contexto['desde']).days + 1, dias)
                        self.assertEqual(contexto['menores'], ['Santiago'])
                        self.assertEqual(contexto['mayores'], ['Puerto Montt'])
                        self.assertEqual(len(contexto['leyenda']), 3)
                        for i, (marcador, ciudad) in enumerate(zip(contexto['marcadores'], views.CIUDADES.values(), strict=True)):
                            self.assertEqual((marcador['nombre'], marcador['latitud'], marcador['longitud']), ciudad)
                            esperado = {'temperatura': i - 5 + mean(range(dias)),
                                        'precipitacion': i * dias,
                                        'viento': 10 + 2 * i + mean(range(dias))}
                            self.assertEqual(marcador['valor'], esperado[variable])
                            self.assertEqual([m['valor'] for m in marcador['mediciones']], list(esperado.values()))
                        self.assertContains(response, 'ciudad=temuco&amp;dias=' + str(dias))
            self.assertEqual(get.call_count, 15)
            for llamada in get.call_args_list:
                self.assertIn('wind_speed_10m_mean', llamada.kwargs['params']['daily'])

    def test_filtros_invalidos_y_fallo_total(self):
        with patch.object(views.requests, 'get', side_effect=requests.Timeout):
            response = self.client.get('/mapa/', {'variable': 'desconocida', 'dias': '0'})
        self.assertContains(response, 'Datos no disponibles')
        self.assertEqual(response.context['variable'], 'temperatura')
        self.assertEqual(response.context['dias'], 14)
        self.assertEqual(response.context['faltantes'], 5)
        self.assertEqual(response.context['mayores'], [])
        self.assertTrue(all(m['valor'] is None for m in response.context['marcadores']))

    def test_serie_incompleta_no_invalida_las_otras_y_se_reintenta(self):
        def respuesta_parcial(url, **kwargs):
            respuesta = self.datos_diarios(url, **kwargs)
            if kwargs['params']['latitude'] == views.CIUDADES['santiago'][1]:
                respuesta.json.return_value['daily']['precipitation_sum'][0] = None
            return respuesta

        with patch.object(views.requests, 'get', side_effect=respuesta_parcial):
            response = self.client.get('/mapa/', {'variable': 'precipitacion'})
        self.assertContains(response, 'Datos incompletos')
        santiago = response.context['marcadores'][0]
        self.assertIsNone(santiago['valor'])
        self.assertIsNotNone(santiago['mediciones'][0]['valor'])
        self.assertEqual(response.context['menores'], ['Valparaíso'])
        self.assertEqual(response.context['comparacion'][-1]['slug'], 'santiago')
        with patch.object(views.requests, 'get', side_effect=self.datos_diarios) as get:
            response = self.client.get('/mapa/', {'variable': 'precipitacion'})
        self.assertEqual(get.call_count, 1)
        self.assertEqual(response.context['marcadores'][0]['valor'], 0)

    def test_empate_en_extremos_y_leyenda(self):
        with patch.object(mapa, 'resumen_ciudad', return_value=dict.fromkeys(mapa.METRICAS, 0)):
            response = self.client.get('/mapa/', {'variable': 'precipitacion'})
        contexto = response.context
        nombres = [ciudad[0] for ciudad in views.CIUDADES.values()]
        self.assertEqual(contexto['mayores'], nombres)
        self.assertEqual(contexto['menores'], nombres)
        self.assertEqual(contexto['leyenda'], [(mapa.COLORES[1], 'Valor único')])
