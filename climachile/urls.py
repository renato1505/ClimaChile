from django.urls import path

from tablero.mapa import mapa_climatico
from tablero.views import tablero

urlpatterns = [
    path('', tablero, name='inicio'),
    path('detalle/', tablero, {'detalle': True}, name='detalle'),
    path('mapa/', mapa_climatico, name='mapa'),
]
