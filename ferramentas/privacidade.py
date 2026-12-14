"""Áreas privadas (casa e outros lugares): nada dentro delas vai para o site, nem tremor nem lentidão."""
import math

import mapa_tremor_3d as m

PASSO_ZONA_M = 5


def toca_zona(pts, zonas):
    """Alguma parte da linha está dentro de uma área privada?"""
    n = max(1, math.ceil(m.comprimento(pts) / PASSO_ZONA_M))
    total = m.comprimento(pts)
    amostras = [m.ponto_em(pts, total * i / n) for i in range(n + 1)]
    return any(math.dist(p, (z["x"], z["y"])) <= z["raio"] for p in amostras for z in zonas)
