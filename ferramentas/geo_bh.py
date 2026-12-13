"""Geografia de BH sem dependências: converte lat/lon <-> UTM 23S e acha bairro, regional e IVS.

Fontes (dados abertos da PBH, licença CC-BY), baixadas em geo/pbh/:
  - bairros_pop.csv : bairros populares (nomes do dia a dia: Savassi, Buritis...)
  - bairros.csv   : bairros oficiais (TIPO distingue Bairro, Vila, Conjunto...)
  - iptu_bairro.csv : IPTU lançado por bairro em 2026 (termômetro do valor dos imóveis)
  - distritos.csv : distritos sanitários (mesmo recorte das regionais)
  - ivs.csv       : Índice de Vulnerabilidade da Saúde 2012 por setor censitário
Coordenadas das fontes: SIRGAS 2000 / UTM zona 23S (metros).
"""
import csv
import math
from pathlib import Path

csv.field_size_limit(10**9)
PASTA = Path(__file__).resolve().parent.parent / "geo" / "pbh"

# Elipsoide GRS80 (SIRGAS 2000), UTM zona 23 sul
_A, _F = 6378137.0, 1 / 298.257222101
_E2 = _F * (2 - _F)
_K0, _LON0, _FN, _FE = 0.9996, math.radians(-45.0), 10_000_000.0, 500_000.0


def para_utm(lat, lon):
    """lat/lon (graus) -> (x, y) em metros na UTM 23S. Fórmulas de Snyder."""
    phi, lam = math.radians(lat), math.radians(lon)
    ep2 = _E2 / (1 - _E2)
    n = _A / math.sqrt(1 - _E2 * math.sin(phi) ** 2)
    t, c = math.tan(phi) ** 2, ep2 * math.cos(phi) ** 2
    a = math.cos(phi) * (lam - _LON0)
    m = _A * ((1 - _E2 / 4 - 3 * _E2**2 / 64 - 5 * _E2**3 / 256) * phi
              - (3 * _E2 / 8 + 3 * _E2**2 / 32 + 45 * _E2**3 / 1024) * math.sin(2 * phi)
              + (15 * _E2**2 / 256 + 45 * _E2**3 / 1024) * math.sin(4 * phi)
              - (35 * _E2**3 / 3072) * math.sin(6 * phi))
    x = _FE + _K0 * n * (a + (1 - t + c) * a**3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * a**5 / 120)
    y = _FN + _K0 * (m + n * math.tan(phi) * (a * a / 2 + (5 - t + 9 * c + 4 * c * c) * a**4 / 24
                                              + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * a**6 / 720))
    return x, y


def de_utm(x, y):
    """(x, y) UTM 23S -> (lat, lon) em graus. Usado só para desenhar os polígonos no mapa."""
    ep2 = _E2 / (1 - _E2)
    m = (y - _FN) / _K0
    mu = m / (_A * (1 - _E2 / 4 - 3 * _E2**2 / 64 - 5 * _E2**3 / 256))
    e1 = (1 - math.sqrt(1 - _E2)) / (1 + math.sqrt(1 - _E2))
    phi1 = (mu + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu) + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
            + (151 * e1**3 / 96) * math.sin(6 * mu))
    n1 = _A / math.sqrt(1 - _E2 * math.sin(phi1) ** 2)
    t1, c1 = math.tan(phi1) ** 2, ep2 * math.cos(phi1) ** 2
    r1 = _A * (1 - _E2) / (1 - _E2 * math.sin(phi1) ** 2) ** 1.5
    d = (x - _FE) / (n1 * _K0)
    lat = phi1 - (n1 * math.tan(phi1) / r1) * (d * d / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 * c1 - 9 * ep2) * d**4 / 24
                                              + (61 + 90 * t1 + 298 * c1 + 45 * t1 * t1 - 252 * ep2 - 3 * c1 * c1) * d**6 / 720)
    lon = _LON0 + (d - (1 + 2 * t1 + c1) * d**3 / 6 + (5 - 2 * c1 + 28 * t1 - 3 * c1 * c1 + 8 * ep2 + 24 * t1 * t1) * d**5 / 120) / math.cos(phi1)
    return math.degrees(lat), math.degrees(lon)


def _aneis(wkt):
    """Lê POLYGON/MULTIPOLYGON em WKT e devolve a lista de polígonos, cada um uma lista de anéis."""
    corpo = wkt[wkt.index("("):].strip()
    polys = []
    for bloco in corpo.replace("MULTIPOLYGON", "").split(")),"):
        aneis = []
        for anel in bloco.split("),"):
            pts = anel.replace("(", "").replace(")", "").strip()
            aneis.append([tuple(map(float, p.split())) for p in pts.split(",") if p.strip()])
        polys.append(aneis)
    return polys


def _dentro_anel(x, y, anel):
    """Ray casting clássico."""
    dentro, j = False, len(anel) - 1
    for i in range(len(anel)):
        xi, yi = anel[i]
        xj, yj = anel[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            dentro = not dentro
        j = i
    return dentro


class Camada:
    """Conjunto de polígonos com atributos; busca com pré-filtro por retângulo."""

    def __init__(self, arquivo, campos, sep=","):
        self.itens = []
        for linha in csv.DictReader(open(PASTA / arquivo, encoding="utf-8-sig"), delimiter=sep):
            polys = _aneis(linha["GEOMETRIA"])
            xs = [p[0] for poly in polys for p in poly[0]]
            ys = [p[1] for poly in polys for p in poly[0]]
            attrs = {k: linha[k] for k in campos}
            self.itens.append((min(xs), min(ys), max(xs), max(ys), polys, attrs))

    def achar(self, x, y):
        for x0, y0, x1, y1, polys, attrs in self.itens:
            if x0 <= x <= x1 and y0 <= y <= y1:
                for aneis in polys:
                    # dentro do anel externo e fora dos buracos
                    if _dentro_anel(x, y, aneis[0]) and not any(_dentro_anel(x, y, b) for b in aneis[1:]):
                        return attrs
        return None


def normalizar(nome):
    """Nome de bairro sem acento e em maiúsculas, para casar tabelas diferentes."""
    import unicodedata
    sem = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return " ".join(sem.upper().replace("-", " ").split())


def iptu_medio():
    """IPTU médio por imóvel em 2026, por bairro (R$). Os números vêm com '⠀' e milhar com ponto."""
    out = {}
    for l in csv.DictReader(open(PASTA / "iptu_bairro.csv", encoding="utf-8-sig"), delimiter=";"):
        num = lambda v: float(v.replace("\u2800", "").replace(".", "").replace(",", ".").strip() or 0)
        qtd, total = num(l["QDE_LANCAMENTOS"]), num(l["VALOR_TOTAL_LANCADO"])
        if qtd >= 50:  # bairro com poucos imóveis dá média instável
            out[normalizar(l["BAIRRO"])] = total / qtd
    return out


def carregar_camadas():
    return {
        "bairro": Camada("bairros_pop.csv", ["NOME"], sep=";"),
        "oficial": Camada("bairros.csv", ["NOME", "TIPO"]),
        "regional": Camada("distritos.csv", ["NOME_DISTRITO_SANITARIO"]),
        "ivs": Camada("ivs.csv", ["IVS_2012", "POPULACAO_TOTAL"]),
    }
