#!/usr/bin/env python3
"""
Quais ruas são de calçamento, segundo a prefeitura. Calçamento treme mesmo sem estar estragado.

Fonte: camada PAVIMENTACAO do BHMap (PBH). O cadastro é velho (boa parte é de 1996) e foi descontinuado no portal de
dados abertos, então o site só mostra o aviso onde o nosso tremor também é alto.

Uso: python3 -I pisos.py <pavimentacao.json>     refaz nuvem/pisos.json.gz
"""
import gzip
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import mapa_tremor_3d as m  # noqa: E402

ARQUIVO = AQUI.parent / "nuvem" / "pisos.json.gz"  # fica no git: o robô da nuvem também usa
DE_PEDRA = ("Calçamento", "Bloquete")
MAX_DIST_M = 12
GRADE_M = 50


def resumir(bruto):
    """[[1 se calçamento, [x, y, x, y...]]], em metros inteiros. Trecho sem tipo ou sem desenho fica fora."""
    return [[int(f["properties"]["TP_PAV"] in DE_PEDRA), [round(c) for p in linha for c in p[:2]]]
            for f in bruto["features"] if f["geometry"] and f["properties"]["TP_PAV"] for linha in f["geometry"]["coordinates"]]


class Pisos:
    def __init__(self, linhas):
        self.grade = defaultdict(list)
        for calcamento, plano in linhas:
            pts = list(zip(plano[::2], plano[1::2]))
            for a, b in zip(pts, pts[1:]):
                if a != b:
                    self._indexar(a, b, calcamento)

    def _indexar(self, a, b, calcamento):
        for gx in range(int((min(a[0], b[0]) - MAX_DIST_M) // GRADE_M), int((max(a[0], b[0]) + MAX_DIST_M) // GRADE_M) + 1):
            for gy in range(int((min(a[1], b[1]) - MAX_DIST_M) // GRADE_M), int((max(a[1], b[1]) + MAX_DIST_M) // GRADE_M) + 1):
                self.grade[(gx, gy)].append((a, b, calcamento))

    def calcamento(self, pts):
        """A linha da prefeitura mais perto do meio do pedaço, na mesma direção dele, é de calçamento?"""
        x, y = m.ponto_em(pts, m.comprimento(pts) / 2)
        direcao = m.rumo(pts[0], pts[-1])
        perto = []
        for a, b, calcamento in self.grade.get((int(x // GRADE_M), int(y // GRADE_M)), ()):
            angulo = m.dif_ang(direcao, m.rumo(a, b))
            if min(angulo, 180 - angulo) <= m.MAX_ANG:
                dx, dy = b[0] - a[0], b[1] - a[1]
                t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)))
                perto.append((math.hypot(x - a[0] - t * dx, y - a[1] - t * dy), calcamento))
        distancia, calcamento = min(perto, default=(math.inf, 0))
        return bool(calcamento) and distancia <= MAX_DIST_M


def ler(arquivo=ARQUIVO):
    with gzip.open(arquivo, "rt", encoding="utf-8") as f:
        return Pisos(json.load(f))


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    linhas = resumir(json.loads(Path(sys.argv[1]).read_text()))
    ARQUIVO.write_bytes(gzip.compress(json.dumps(linhas, separators=(",", ":")).encode(), mtime=0))
    print(f"{len(linhas)} linhas, {sum(l[0] for l in linhas)} de calçamento, {ARQUIVO.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
