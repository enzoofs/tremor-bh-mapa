#!/usr/bin/env python3
"""
Bairros de BH para o resumo do mapa: contorno, moradores e vulnerabilidade.

Fontes (PBH): POP_DOMIC_BAIRRO_2022 do BHMap (bairros populares, Censo 2022) e o Índice de Vulnerabilidade da Saúde de 2012.
O tremor e a lentidão de cada bairro são calculados na página, só com os dados que já são públicos.

Uso: python3 -I bairros.py <bairros_2022.json> <ivs.csv>     refaz nuvem/bairros.json.gz
"""
import csv
import gzip
import json
import math
import sys
from collections import Counter
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import geo_bh  # noqa: E402

ARQUIVO = AQUI.parent / "nuvem" / "bairros.json.gz"  # fica no git: o robô da nuvem também usa
TOLERANCIA_M = 5


def _desvio(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    tamanho = math.hypot(dx, dy)
    return abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / tamanho if tamanho else math.dist(p, a)


def simplificar(pts):
    """Tira os pontos que mudam o desenho em menos de 5 m (Douglas-Peucker)."""
    manter, pilha = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while pilha:
        i, j = pilha.pop()
        if j - i < 2:
            continue
        k = max(range(i + 1, j), key=lambda n: _desvio(pts[n], pts[i], pts[j]))
        if _desvio(pts[k], pts[i], pts[j]) > TOLERANCIA_M:
            manter.add(k)
            pilha += [(i, k), (k, j)]
    return [p for n, p in enumerate(pts) if n in manter]


def dentro(x, y, aneis):
    """Par ou ímpar somando todos os anéis: serve para bairro com furo e para bairro em duas partes."""
    return sum(geo_bh._dentro_anel(x, y, anel) for anel in aneis) % 2 == 1


def ivs_do_bairro(aneis, setores):
    """[classe com mais moradores, % dos moradores avaliados que vivem nela], ou None."""
    moradores = Counter()
    for x, y, classe, populacao in setores:
        if classe != "Não Avaliado" and populacao and dentro(x, y, aneis):
            moradores[classe] += populacao
    if not moradores:
        return None
    classe, quantos = moradores.most_common(1)[0]
    return [classe, round(100 * quantos / sum(moradores.values()))]


def resumir(bruto, setores):
    """[[nome, moradores, ivs, [[lon, lat, lon, lat...]]]], em ordem alfabética."""
    out = []
    for f in bruto["features"]:
        aneis = [[tuple(p[:2]) for p in anel] for poligono in f["geometry"]["coordinates"] for anel in poligono]
        planos = [[round(c, 5) for p in simplificar(anel) for c in reversed(geo_bh.de_utm(*p))] for anel in aneis]
        out.append([f["properties"]["BAIRRO"], f["properties"]["POPULACAO"] or None, ivs_do_bairro(aneis, setores), planos])
    return sorted(out, key=lambda b: b[0])


def ler_setores(arquivo):
    """Cada setor do IVS vira um ponto: a média dos vértices do contorno."""
    out = []
    with open(arquivo, encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f):
            anel = geo_bh._aneis(linha["GEOMETRIA"])[0][0]
            out.append((sum(p[0] for p in anel) / len(anel), sum(p[1] for p in anel) / len(anel),
                        linha["IVS_2012"], int(float(linha["POPULACAO_TOTAL"] or 0))))
    return out


def gravar_no_site(site, arquivo=ARQUIVO):
    (Path(site) / "bairros.json").write_bytes(gzip.decompress(arquivo.read_bytes()))


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    lista = resumir(json.loads(Path(sys.argv[1]).read_text()), ler_setores(sys.argv[2]))
    texto = json.dumps(lista, ensure_ascii=False, separators=(",", ":"))
    ARQUIVO.write_bytes(gzip.compress(texto.encode(), mtime=0))
    print(f"{len(lista)} bairros, {sum(b[2] is None for b in lista)} sem IVS, {len(texto) // 1024} KB")


if __name__ == "__main__":
    main()
