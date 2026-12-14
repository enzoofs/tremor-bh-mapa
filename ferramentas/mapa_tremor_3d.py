#!/usr/bin/env python3
"""
Mapa 3D do tremor das ruas (Na Régua): relevo, satélite, prédios e tremor como parede.

Diferenças para o mapa_tremor.py:
  - cada leitura é colada no desenho real da rua (OpenStreetMap), em pedaços de ~50 m;
  - cada sentido da rua é um pedaço separado;
  - o valor é a mediana das passagens, e só 4+ passagens contam como confirmado;
  - buraco isolado (ponto) aparece separado de asfalto ruim (parede).

O HTML fica SÓ no PC: os trajetos mostram a casa do Enzo.

Uso: python3 -I mapa_tremor_3d.py <pasta ruas> <saida.html>
Malha viária: geo/vias_todas.json (Overpass, de motorway a residential).
"""
import csv
import json
import math
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import analise_tremor as tremor  # noqa: E402
import geo_bh  # noqa: E402
from mapa_tremor import FAIXAS as FAIXAS_2D  # noqa: E402

ENDERECOS = AQUI.parent / "geo" / "enderecos.json"  # gerado pelo enderecos.py
BUSCA = AQUI / "busca_endereco.js"
VIAS = AQUI.parent / "geo" / "vias_todas.json"
MODELO = AQUI / "mapa_tremor_3d.html"

# Mesmos cortes do mapa 2D; só o pior nível muda de cor, porque o vinho some no fundo escuro.
FAIXAS = [*FAIXAS_2D[:-1], (FAIXAS_2D[-1][0], "#f0249b", FAIXAS_2D[-1][2])]

PEDACO_M = 50            # tamanho de cada pedaço de rua
AMOSTRA_M = 5            # o trecho é testado contra a malha a cada 5 m
MAX_DIST_M = 20          # distância máxima entre o GPS e o eixo da rua
MAX_ANG = 35             # diferença de direção aceita entre o carro e a rua
GRADE_M = 100            # célula do índice espacial
COBERTURA_MIN = 0.5      # a passagem precisa cobrir metade do pedaço
NOVA_PASSAGEM_MS = tremor.NOVA_PASSAGEM_S * 1000
PASSAGENS_CONFIRMA = 4   # confiabilidade ~0,73 (ver analise_tremor.repetibilidade)
LIMITE_RUIM = 0.85       # mesmo corte do mapa 2D (p90 dos dados)
RAIO_BURACO_M = 40       # leituras de buraco mais perto que isso são o mesmo buraco
PISO_TREMOR = 0.3        # abaixo disso a parede fica no mínimo
METROS_POR_TREMOR = 90   # escala visual da parede, não é medida física


# ---------- geometria ----------
def comprimento(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def dif_ang(a, b):
    return abs((a - b + 180) % 360 - 180)


def rumo(a, b):
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360


def ponto_em(pts, d):
    """Ponto a d metros do começo da linha."""
    for a, b in zip(pts, pts[1:]):
        s = math.dist(a, b)
        if d <= s and s > 0:
            return (a[0] + (b[0] - a[0]) * d / s, a[1] + (b[1] - a[1]) * d / s)
        d -= s
    return pts[-1]


def dividir(pts):
    """Corta a linha em pedaços iguais de ~50 m, mantendo as curvas."""
    total = comprimento(pts)
    n = max(1, round(total / PEDACO_M))
    acum = [0.0]
    for a, b in zip(pts, pts[1:]):
        acum.append(acum[-1] + math.dist(a, b))
    cortes = [total * i / n for i in range(n + 1)]
    return [[ponto_em(pts, ini)] + [p for p, d in zip(pts, acum) if ini + 0.01 < d < fim - 0.01] + [ponto_em(pts, fim)]
            for ini, fim in zip(cortes, cortes[1:])]


def deslocar(pts, d):
    """Desloca a linha d metros para a direita de quem anda nela."""
    out = []
    for i, p in enumerate(pts):
        a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        s = math.dist(a, b) or 1
        out.append((p[0] + (b[1] - a[1]) / s * d, p[1] - (b[0] - a[0]) / s * d))
    return out


def parede(pts, afasta, largura):
    """Polígono fechado que acompanha a rua, do lado direito de quem dirige."""
    anel = deslocar(pts, afasta - largura / 2) + deslocar(pts, afasta + largura / 2)[::-1]
    return anel + [anel[0]]


def altura(rms):
    return round(3 + max(0.0, rms - PISO_TREMOR) * METROS_POR_TREMOR, 1)


# ---------- malha viária ----------
class Malha:
    """Ruas cortadas em pedaços de ~50 m, com índice por grade para busca rápida."""

    def __init__(self, vias):
        self.pedacos = []
        self.arestas = []  # (x0, y0, x1, y1, rumo, índice do pedaço, sentidos aceitos)
        self.grade = defaultdict(list)
        for via in vias:
            self._incluir(via)

    def _incluir(self, via):
        tags = via.get("tags", {})
        pts = [geo_bh.para_utm(g["lat"], g["lon"]) for g in via["geometry"] if g]
        if len(pts) < 2 or comprimento(pts) == 0:
            return
        mao = tags.get("oneway")
        if mao == "-1":
            pts = pts[::-1]
        unica = mao in ("yes", "1", "true", "-1") or tags.get("junction") == "roundabout"
        for linha in dividir(pts):
            p = len(self.pedacos)
            self.pedacos.append({"nome": tags.get("name") or tags.get("ref") or "rua sem nome", "pts": linha, "unica": unica,
                                 "tipo": tags.get("highway", "")})
            for a, b in zip(linha, linha[1:]):
                if math.dist(a, b) > 0:
                    self._indexar((*a, *b, rumo(a, b), p, (1,) if unica else (1, -1)))

    def _indexar(self, aresta):
        x0, y0, x1, y1 = aresta[:4]
        i = len(self.arestas)
        self.arestas.append(aresta)
        for gx in range(int((min(x0, x1) - MAX_DIST_M) // GRADE_M), int((max(x0, x1) + MAX_DIST_M) // GRADE_M) + 1):
            for gy in range(int((min(y0, y1) - MAX_DIST_M) // GRADE_M), int((max(y0, y1) + MAX_DIST_M) // GRADE_M) + 1):
                self.grade[(gx, gy)].append(i)

    def mais_perto(self, x, y, rumo_carro):
        """(pedaço, sentido) da rua mais próxima que corre na direção do carro, ou None."""
        melhor, dmin = None, MAX_DIST_M
        for i in self.grade.get((int(x // GRADE_M), int(y // GRADE_M)), ()):
            x0, y0, x1, y1, r, p, sentidos = self.arestas[i]
            sentido = 1 if dif_ang(rumo_carro, r) <= MAX_ANG else -1 if dif_ang(rumo_carro, r + 180) <= MAX_ANG else 0
            if sentido not in sentidos:
                continue
            dx, dy = x1 - x0, y1 - y0
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
            d = math.hypot(x - x0 - t * dx, y - y0 - t * dy)
            if d < dmin:
                melhor, dmin = (p, sentido), d
        return melhor

    def casar(self, s):
        """Quantos metros do trecho caem em cada (pedaço, sentido)."""
        total = math.hypot(s["x1"] - s["x0"], s["y1"] - s["y0"])
        n = max(1, round(total / AMOSTRA_M))
        fracoes = [(i + 0.5) / n for i in range(n)]
        achados = (self.mais_perto(s["x0"] + (s["x1"] - s["x0"]) * f, s["y0"] + (s["y1"] - s["y0"]) * f, s["rumo"]) for f in fracoes)
        return {k: v * total / n for k, v in Counter(a for a in achados if a).items()}


# ---------- passagens ----------
def separar_passagens(itens):
    """Separa leituras [(t, ...)] em passagens: mais de 10 min entre uma e outra."""
    grupos = []
    for item in sorted(itens, key=lambda i: i[0]):
        if grupos and item[0] - grupos[-1][-1][0] <= NOVA_PASSAGEM_MS:
            grupos[-1].append(item)
        else:
            grupos.append([item])
    return grupos


def confianca(passagens):
    """0 = uma leitura só · 1 = 2 ou 3 passagens · 2 = 4+ (confiável)."""
    return 2 if passagens >= PASSAGENS_CONFIRMA else 1 if passagens >= 2 else 0


def situacao(rms, passagens):
    if rms < LIMITE_RUIM:
        return None
    return ("uma_leitura", "suspeito", "confirmado")[confianca(passagens)]


def agrupar(malha, trechos):
    """Um registro por pedaço de rua e sentido, com a mediana das passagens."""
    leituras = defaultdict(list)
    for s in trechos:
        for chave, metros in malha.casar(s).items():
            leituras[chave].append((s["t"], metros, s["rms_c"]))
    out = []
    for (p, sentido), itens in leituras.items():
        pedaco = malha.pedacos[p]
        minimo = comprimento(pedaco["pts"]) * COBERTURA_MIN
        valores = [sum(m * v for _, m, v in g) / sum(m for _, m, _ in g)
                   for g in separar_passagens(itens) if sum(m for _, m, _ in g) >= minimo]
        if valores:
            out.append({"pedaco": p, "sentido": sentido, "passagens": len(valores), "rms": round(st.median(valores), 3),
                        "min": round(min(valores), 2), "max": round(max(valores), 2)})
    return out


def buracos(malha, trechos):
    """Junta leituras de buraco isolado no mesmo lugar e sentido, e conta em quantas passagens apareceu."""
    por_chave = {(q["pedaco"], q["sentido"]): q["passagens"] for q in agrupar(malha, trechos)}
    grupos = []
    for s in sorted((s for s in trechos if s["defeito"] == "buraco_isolado"), key=lambda s: -s["pico"]):
        meio = ((s["x0"] + s["x1"]) / 2, (s["y0"] + s["y1"]) / 2)
        g = next((g for g in grupos if math.dist(g["p"], meio) <= RAIO_BURACO_M and dif_ang(g["rumo"], s["rumo"]) < 45), None)
        if g:
            g["itens"].append((s["t"],))
        else:
            grupos.append({"p": meio, "rumo": s["rumo"], "pico": s["pico"], "itens": [(s["t"],)], "casado": malha.casar(s)})
    out = []
    for g in grupos:
        vezes = len(separar_passagens(g["itens"]))
        chave = max(g["casado"], key=g["casado"].get, default=None)
        out.append({"p": g["p"], "pico": round(g["pico"], 1), "vezes": vezes,
                    "nome": malha.pedacos[chave[0]]["nome"] if chave else "rua fora da malha",
                    "passagens": max(vezes, por_chave.get(chave, 0))})
    return out


# ---------- entrada e saída ----------
def carregar(pasta):
    """Trechos com celular firme e 15+ km/h (mesmo filtro do analise_tremor), com as duas pontas."""
    out = []
    for arq in sorted(Path(pasta).glob("*.csv")):
        with open(arq, newline="") as f:
            for n, l in enumerate(csv.DictReader(f), 2):
                try:
                    if l["firme"] != "1" or float(l["kmh"]) < 15:
                        continue
                    a = geo_bh.para_utm(float(l["lat0"]), float(l["lon0"]))
                    b = geo_bh.para_utm(float(l["lat1"]), float(l["lon1"]))
                    out.append({"t": int(l["inicio"]), "kmh": float(l["kmh"]), "rms": float(l["rms"]), "pico": float(l["pico"]),
                                "x0": a[0], "y0": a[1], "x1": b[0], "y1": b[1], "rumo": rumo(a, b)})
                except (TypeError, ValueError) as erro:
                    print(f"linha {n} ignorada em {arq.name}: {erro}", file=sys.stderr)
    return out


def coord(p):
    lat, lon = geo_bh.de_utm(*p)
    return [round(lon, 6), round(lat, 6)]


def colecao(feicoes):
    return {"type": "FeatureCollection",
            "features": [{"type": "Feature", "geometry": {"type": t, "coordinates": c}, "properties": p} for t, c, p in feicoes]}


def json_seguro(dados):
    """JSON para dentro de <script>: escapa '<' para um nome de rua não fechar a tag."""
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def cor(rms):
    return next(c for limite, c, _ in FAIXAS if rms < limite)


def montar(malha, trechos):
    grupos = agrupar(malha, trechos)
    linhas, paredes = [], []
    for q in grupos:
        pedaco = malha.pedacos[q["pedaco"]]
        pts = pedaco["pts"][::q["sentido"]]
        props = {"nome": pedaco["nome"], "rms": q["rms"], "n": q["passagens"], "min": q["min"], "max": q["max"],
                 "conf": confianca(q["passagens"]), "cor": cor(q["rms"]), "h": altura(q["rms"]),
                 "sit": situacao(q["rms"], q["passagens"]), "mao2": 0 if pedaco["unica"] else 1}
        linhas.append(("LineString", [coord(p) for p in pts], props))
        paredes.append(("Polygon", [[coord(p) for p in parede(pts, 0 if pedaco["unica"] else 4, 5)]], props))
    fora = [s for s in trechos if not malha.casar(s)]
    pontos = buracos(malha, trechos)
    sits = Counter(situacao(q["rms"], q["passagens"]) for q in grupos)
    confs = Counter(confianca(q["passagens"]) for q in grupos)
    return {
        "linhas": colecao(linhas),
        "paredes": colecao(paredes),
        "fora": colecao([("LineString", [coord((s["x0"], s["y0"])), coord((s["x1"], s["y1"]))],
                          {"rms": round(s["rms_c"], 2), "cor": cor(s["rms_c"])}) for s in fora]),
        "buracos": colecao([("Point", coord(b["p"]), {k: b[k] for k in ("nome", "pico", "vezes", "passagens")}) for b in pontos]),
        "faixas": [[c, nome] for _, c, nome in FAIXAS],
        "resumo": {"trechos": len(trechos), "km": round(sum(math.hypot(s["x1"] - s["x0"], s["y1"] - s["y0"]) for s in trechos) / 1000),
                   "pedacos": len(grupos), "fora": len(fora), "buracos": len(pontos),
                   "buracos_repetidos": sum(b["vezes"] >= 2 for b in pontos),
                   "conf": [confs[i] for i in range(3)],
                   "confirmados": sits["confirmado"], "suspeitos": sits["suspeito"], "uma_leitura": sits["uma_leitura"]},
    }


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for arquivo in (VIAS, ENDERECOS):
        if not arquivo.exists():
            sys.exit(f"falta o arquivo {arquivo}")
    trechos = carregar(sys.argv[1])
    if not trechos:
        sys.exit(f"nenhum trecho firme em {sys.argv[1]}")
    tremor.efeito_velocidade(trechos)  # preenche rms_c
    tremor.tipos_defeito(trechos)      # preenche defeito
    dados = montar(Malha(json.loads(VIAS.read_text())["elements"]), trechos)
    html = (MODELO.read_text()
            .replace("/*BUSCA*/", BUSCA.read_text())
            .replace("/*ENDERECOS*/[]", json_seguro(json.loads(ENDERECOS.read_text())))
            .replace("/*DADOS*/null", json_seguro(dados)))
    Path(sys.argv[2]).write_text(html)
    print(f"mapa salvo em {sys.argv[2]}\n{json.dumps(dados['resumo'], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
