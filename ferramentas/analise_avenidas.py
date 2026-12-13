"""Raio-x das avenidas de BH por onde o Na Régua já passou.

Junta, por via (nome do OpenStreetMap): tremor (todos os dias), velocidade,
lentidão e congestionamento (trilha) e a ladeira mais forte (barômetro).

Uso: python3 -I analise_avenidas.py <pasta ruas> <pasta trilha> <saida.json>
Malha viária: geo/vias_bh.json (Overpass, vias motorway..tertiary com nome).
"""
import json
import math
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analise_trilha as trilha  # noqa: E402
import analise_tremor as tremor  # noqa: E402
import geo_bh  # noqa: E402

VIAS = Path(__file__).resolve().parent.parent / "geo" / "vias_bh.json"
GRADE_M = 100        # célula do índice espacial
MAX_DIST_M = 20      # avenida larga com canteiro: o GPS pode cair a ~15 m do eixo
MAX_ANG = 35         # diferença de direção aceita entre o carro e a via
ORDEM = {"expressa": 0, "arterial": 1, "coletora": 2}
# grafias diferentes do mesmo logradouro no OSM
APELIDOS = {"AVENIDA TEREZA CRISTINA": "AVENIDA TERESA CRISTINA"}


NOME_ORIGINAL = {}  # chave normalizada -> nome com acento, para exibir


def chave_via(nome):
    n = geo_bh.normalizar(nome)
    n = APELIDOS.get(n, n)
    NOME_ORIGINAL.setdefault(n, nome)
    return n


CLASSE = {"motorway": "expressa", "trunk": "expressa", "primary": "arterial",
          "secondary": "arterial", "tertiary": "coletora"}


class Malha:
    """Vias em UTM com índice por grade para achar a mais próxima rápido."""

    def __init__(self):
        self.segs = []  # (x0, y0, x1, y1, nome, classe, rumo)
        self.grade = defaultdict(list)
        for w in json.loads(VIAS.read_text())["elements"]:
            nome, classe = w["tags"]["name"], CLASSE[w["tags"]["highway"]]
            pts = [geo_bh.para_utm(g["lat"], g["lon"]) for g in w["geometry"]]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                i = len(self.segs)
                self.segs.append((x0, y0, x1, y1, nome, classe, math.degrees(math.atan2(x1 - x0, y1 - y0)) % 360))
                for gx in range(int(min(x0, x1) // GRADE_M) - 1, int(max(x0, x1) // GRADE_M) + 2):
                    for gy in range(int(min(y0, y1) // GRADE_M) - 1, int(max(y0, y1) // GRADE_M) + 2):
                        self.grade[(gx, gy)].append(i)

    def achar(self, x, y, rumo=None):
        """Via mais próxima (até 20 m) que corre na mesma direção do carro."""
        melhor, dmin = None, MAX_DIST_M
        for i in self.grade.get((int(x // GRADE_M), int(y // GRADE_M)), ()):
            x0, y0, x1, y1, nome, classe, r = self.segs[i]
            if rumo is not None:
                dif = abs((rumo - r + 180) % 360 - 180)
                if MAX_ANG < dif < 180 - MAX_ANG:
                    continue
            dx, dy = x1 - x0, y1 - y0
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy or 1)))
            d = math.hypot(x - (x0 + t * dx), y - (y0 + t * dy))
            if d < dmin:
                melhor, dmin = (nome, classe, r), d
        return melhor


PONTOS = ["norte", "nordeste", "leste", "sudeste", "sul", "sudoeste", "oeste", "noroeste"]


def eixo_da_via(rumos):
    """Direção geral da via (0-180°): média circular dos rumos dobrados."""
    sx = sum(math.cos(math.radians(2 * r)) for r in rumos)
    sy = sum(math.sin(math.radians(2 * r)) for r in rumos)
    return (math.degrees(math.atan2(sy, sx)) / 2) % 180


def rotulo(rumo):
    return "rumo " + PONTOS[int(((rumo % 360) + 22.5) // 45) % 8]


def tremor_por_via(malha, pasta_ruas):
    seg = tremor.carregar(pasta_ruas)
    tremor.efeito_velocidade(seg)   # preenche rms_c
    tremor.tipos_defeito(seg)       # preenche defeito
    por = defaultdict(list)
    for s in seg:
        v = malha.achar(s["x"], s["y"], s["rumo"])
        if v:
            s["classe"] = v[1]
            por[chave_via(v[0])].append(s)
    # sentido pelo eixo geral da avenida (não pelo desenho de cada pedaço no OSM)
    for lista in por.values():
        eixo = eixo_da_via([s["rumo"] for s in lista])
        for s in lista:
            s["sentido"] = rotulo(eixo if math.cos(math.radians(s["rumo"] - eixo)) >= 0 else eixo + 180)
    return por


def trilha_por_via(malha, pasta_trilha):
    pts = trilha.carregar(pasta_trilha)
    _, estacionado = trilha.paradas_longas(pts)
    eps = trilha.juntar_anda_e_para(pts)
    for e in eps:
        e["tipo"] = trilha.classificar(e)
    alts = trilha.altitude_barometro(pts)
    lad = trilha.ladeiras(pts, alts)
    por = defaultdict(lambda: {"vel": [], "lento": 0, "n": 0, "cong_s": 0.0, "lad": []})
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        if i in estacionado or (b[0] - a[0]) / 1000 > trilha.BURACO_S:
            continue
        x, y = geo_bh.para_utm(a[1], a[2])
        # parado não tem rumo confiável: procura sem filtro de direção
        v = malha.achar(x, y, a[4] if a[3] >= 8 and a[4] is not None else None)
        if not v:
            continue
        d = por[chave_via(v[0])]
        d["n"] += 1
        d["lento"] += a[3] < trilha.LENTO_KMH
        if a[3] >= trilha.PARADO_KMH:
            d["vel"].append(a[3])
    for e in eps:
        if e["tipo"] == "congestionamento":
            x, y = geo_bh.para_utm(e["lat"], e["lon"])
            v = malha.achar(x, y)
            if v:
                por[chave_via(v[0])]["cong_s"] += e["dur"]
    for l in lad:
        meio = l["l"][len(l["l"]) // 2]
        x, y = geo_bh.para_utm(*meio)
        v = malha.achar(x, y)
        if v:
            por[chave_via(v[0])]["lad"].append(l["g"])
    return por


def montar(trem, tril, minimo_km=1.0):
    out = []
    for chave in set(trem) | set(tril):
        t, r = trem.get(chave, []), tril.get(chave)
        km_t = len(t) * 0.05
        km_r = (r["n"] * st.median(r["vel"]) / 3600) if r and r["vel"] else 0
        if km_t < minimo_km and km_r < minimo_km:
            continue
        nome = NOME_ORIGINAL.get(chave, chave)
        classes = [s["classe"] for s in t]
        item = {"via": nome, "classe": min(classes, key=ORDEM.get) if classes else None, "km_tremor": round(km_t, 1)}
        if len(t) >= 10:
            item["tremor"] = round(st.median(s["rms_c"] for s in t), 3)
            item["pct_ruim"] = round(100 * sum(s["defeito"] == "asfalto_ruim" for s in t) / len(t), 1)
            item["buracos"] = sum(s["defeito"] == "buraco_isolado" for s in t)
            item["dias"] = len({tremor.datetime.fromtimestamp(s["t"] / 1000).date() for s in t})
            sent = defaultdict(list)
            for s in t:
                sent[s["sentido"]].append(s["rms_c"])
            if len(sent) == 2 and all(len(v) >= 8 for v in sent.values()):
                item["sentidos"] = {k: round(st.median(v), 3) for k, v in sent.items()}
            pior = sorted(t, key=lambda s: -s["rms_c"])[:3]
            item["piores_pontos"] = [(round(s["lat"], 5), round(s["lon"], 5), round(s["rms_c"], 2)) for s in pior]
        if r and r["n"] >= 120:
            item["vel_mediana"] = round(st.median(r["vel"])) if r["vel"] else None
            item["pct_abaixo_15"] = round(100 * r["lento"] / r["n"])
            item["min_congestionado"] = round(r["cong_s"] / 60, 1)
            item["min_na_via"] = round(r["n"] / 60, 1)
        if r and r["lad"]:
            item["ladeira_max"] = max(r["lad"], key=abs)
        out.append(item)
    return sorted(out, key=lambda d: -(d.get("km_tremor", 0)))


def main(pasta_ruas, pasta_trilha, saida):
    malha = Malha()
    trem = tremor_por_via(malha, pasta_ruas)
    tril = trilha_por_via(malha, pasta_trilha)
    total = sum(len(v) for v in trem.values())
    vias = montar(trem, tril)
    Path(saida).write_text(json.dumps(vias, ensure_ascii=False, indent=1))
    print(f"{total} trechos de tremor caíram em {len(trem)} vias; {len(vias)} vias com 1+ km")
    for v in vias:
        print(json.dumps(v, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
