"""Análises do tremor das ruas (só dados de tremor + dados abertos da PBH).

1. Velocidade: quanto o tremor cresce com a velocidade (e o tremor corrigido).
2. Repetibilidade: quantas passagens bastam para confiar num trecho.
3. Mão de direção: ida e volta na mesma rua dão o mesmo tremor?
4. Buraco isolado x asfalto ruim (pico x tremor médio).
5. Território: bairro, regional, vila/favela, IVS e IPTU.

Uso: python3 -I analise_tremor.py <pasta ruas> <saida.json>
"""
import csv
import json
import math
import random
import statistics as st
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import geo_bh  # noqa: E402

CELULA_M = 40          # tamanho da célula (mesmo do mapa de tremor)
NOVA_PASSAGEM_S = 600  # 10 min separam duas passagens no mesmo lugar
VEL_REF = 40.0         # tremor corrigido = como se tivesse passado a 40 km/h
random.seed(7)


def carregar(pasta):
    """Trechos firmes de 50 m com posição UTM, rumo e hora."""
    out = []
    for arq in sorted(Path(pasta).glob("*.csv")):
        for l in csv.DictReader(open(arq)):
            if l["firme"] != "1" or float(l["kmh"]) < 15:
                continue
            la0, lo0, la1, lo1 = (float(l[k]) for k in ("lat0", "lon0", "lat1", "lon1"))
            x0, y0 = geo_bh.para_utm(la0, lo0)
            x1, y1 = geo_bh.para_utm(la1, lo1)
            out.append({
                "t": int(l["inicio"]), "kmh": float(l["kmh"]), "rms": float(l["rms"]),
                "pico": float(l["pico"]), "x": (x0 + x1) / 2, "y": (y0 + y1) / 2,
                "lat": (la0 + la1) / 2, "lon": (lo0 + lo1) / 2,
                "rumo": math.degrees(math.atan2(x1 - x0, y1 - y0)) % 360,
            })
    return out


def corr(a, b):
    return st.correlation(a, b) if len(a) > 2 else float("nan")


# ---------- 1. velocidade ----------
def efeito_velocidade(seg):
    """Ajusta log(rms) = a + b*log(kmh): b é o expoente da velocidade."""
    ys = [math.log(s["rms"]) for s in seg if s["rms"] > 0]
    xs = [math.log(s["kmh"]) for s in seg if s["rms"] > 0]
    b, _ = st.linear_regression(xs, ys)
    faixas = defaultdict(list)
    for s in seg:
        faixas[min(int(s["kmh"] // 10) * 10, 60)].append(s["rms"])
    tabela = {f"{k}-{k + 10}": (len(v), round(st.median(v), 3)) for k, v in sorted(faixas.items())}
    for s in seg:
        s["rms_c"] = s["rms"] * (VEL_REF / s["kmh"]) ** b
    return {"expoente": round(b, 3), "por_faixa": tabela}


# ---------- passagens por célula ----------
def passagens(seg, campo="rms_c"):
    """Agrupa por célula de 40 m e separa passagens (>10 min de distância)."""
    cel = defaultdict(list)
    for s in seg:
        cel[(int(s["x"] // CELULA_M), int(s["y"] // CELULA_M))].append(s)
    out = {}
    for k, v in cel.items():
        v.sort(key=lambda s: s["t"])
        grupos = [[v[0]]]
        for s in v[1:]:
            if (s["t"] - grupos[-1][-1]["t"]) / 1000 > NOVA_PASSAGEM_S:
                grupos.append([s])
            else:
                grupos[-1].append(s)
        out[k] = [{"v": st.mean(s[campo] for s in g), "rumo": g[0]["rumo"], "t": g[0]["t"]} for g in grupos]
    return out


# ---------- 2. repetibilidade ----------
def repetibilidade(pas):
    """Confiabilidade de 1 passagem (r1) e Spearman-Brown para k passagens."""
    pares = [(p[0]["v"], p[1]["v"]) for p in pas.values() if len(p) >= 2]
    r1 = corr([a for a, _ in pares], [b for _, b in pares])
    sb = {k: round(k * r1 / (1 + (k - 1) * r1), 2) for k in (1, 2, 3, 4, 6, 8)}
    # passagens necessárias para confiabilidade 0,7 e 0,8
    precisa = {alvo: math.ceil(alvo * (1 - r1) / (r1 * (1 - alvo))) for alvo in (0.7, 0.8)}
    # conferência empírica: células com 4+ passagens, média de 2 x média das outras 2
    emp = [(st.mean(x["v"] for x in p[:2]), st.mean(x["v"] for x in p[2:4])) for p in pas.values() if len(p) >= 4]
    return {"celulas_2mais": len(pares), "r1": round(r1, 2), "spearman_brown": sb, "passagens_para": precisa,
            "empirico_2x2": {"celulas": len(emp), "r": round(corr(*zip(*emp)), 2) if len(emp) > 2 else None}}


# ---------- 3. mão de direção ----------
def mao_direcao(pas):
    """Compara pares de passagens no mesmo sentido com pares em sentidos opostos."""
    mesmo, oposto = [], []
    for p in pas.values():
        for i in range(len(p)):
            for j in range(i + 1, len(p)):
                d = abs((p[i]["rumo"] - p[j]["rumo"] + 180) % 360 - 180)
                if d < 45:
                    mesmo.append((p[i]["v"], p[j]["v"]))
                elif d > 135:
                    oposto.append((p[i]["v"], p[j]["v"]))
    dif = lambda ps: round(st.median(abs(a - b) for a, b in ps), 3) if ps else None
    return {"mesmo_sentido": {"pares": len(mesmo), "r": round(corr(*zip(*mesmo)), 2) if len(mesmo) > 2 else None, "dif_mediana": dif(mesmo)},
            "sentido_oposto": {"pares": len(oposto), "r": round(corr(*zip(*oposto)), 2) if len(oposto) > 2 else None, "dif_mediana": dif(oposto)}}


# ---------- 4. buraco isolado x asfalto ruim ----------
def tipos_defeito(seg):
    """Asfalto ruim: tremor médio alto no trecho todo. Buraco isolado: pico alto com média normal."""
    rms_lim = sorted(s["rms_c"] for s in seg)[int(0.9 * len(seg))]
    fator = [s["pico"] / s["rms"] for s in seg if s["rms"] > 0]
    fator_lim = sorted(fator)[int(0.95 * len(fator))]
    pico_lim = sorted(s["pico"] for s in seg)[int(0.9 * len(seg))]
    for s in seg:
        if s["rms_c"] >= rms_lim:
            s["defeito"] = "asfalto_ruim"
        elif s["pico"] >= pico_lim and s["pico"] / s["rms"] >= fator_lim:
            s["defeito"] = "buraco_isolado"
        else:
            s["defeito"] = None
    return {"limite_rms_corrigido(p90)": round(rms_lim, 3), "limite_pico(p90)": round(pico_lim, 2),
            "limite_pico/rms(p95)": round(fator_lim, 2),
            "asfalto_ruim": sum(s["defeito"] == "asfalto_ruim" for s in seg),
            "buraco_isolado": sum(s["defeito"] == "buraco_isolado" for s in seg)}


# ---------- 5. território ----------
def territorio(seg):
    camadas, iptu = geo_bh.carregar_camadas(), geo_bh.iptu_medio()
    for s in seg:
        b = camadas["bairro"].achar(s["x"], s["y"])
        o = camadas["oficial"].achar(s["x"], s["y"])
        r = camadas["regional"].achar(s["x"], s["y"])
        v = camadas["ivs"].achar(s["x"], s["y"])
        s["bairro"] = b["NOME"] if b else None
        s["tipo"] = o["TIPO"] if o else None
        s["regional"] = r["NOME_DISTRITO_SANITARIO"].title() if r else None
        s["ivs"] = v["IVS_2012"] if v else None
        s["iptu"] = iptu.get(geo_bh.normalizar(b["NOME"])) if b else None
    return seg


def bootstrap_mediana(seg, n=400):
    """IC 90% da mediana reamostrando blocos de 500 m (trechos vizinhos não são independentes)."""
    blocos = defaultdict(list)
    for s in seg:
        blocos[(int(s["x"] // 500), int(s["y"] // 500))].append(s["rms_c"])
    chaves = list(blocos)
    if len(chaves) < 3:
        return None
    meds = []
    for _ in range(n):
        amostra = [v for k in random.choices(chaves, k=len(chaves)) for v in blocos[k]]
        meds.append(st.median(amostra))
    meds.sort()
    return round(meds[int(0.05 * n)], 3), round(meds[int(0.95 * n)], 3)


def resumo_grupo(seg, chave, minimo_km=1.0):
    g = defaultdict(list)
    for s in seg:
        if s.get(chave):
            g[s[chave]].append(s)
    out = []
    for nome, v in g.items():
        km = len(v) * 0.05
        if km < minimo_km:
            continue
        out.append({"nome": nome, "km": round(km, 1), "trechos": len(v),
                    "mediana": round(st.median(s["rms_c"] for s in v), 3),
                    "ic90": bootstrap_mediana(v),
                    "pct_ruim": round(100 * sum(s["defeito"] == "asfalto_ruim" for s in v) / len(v), 1),
                    "buracos_por_km": round(sum(s["defeito"] == "buraco_isolado" for s in v) / km, 2),
                    "kmh": round(st.median(s["kmh"] for s in v)),
                    "blocos_500m": len({(int(s["x"] // 500), int(s["y"] // 500)) for s in v})})
    return sorted(out, key=lambda d: -d["mediana"])


def iptu_vs_tremor(seg):
    """Correlação por bairro entre IPTU médio e tremor (Spearman, bairros com 1+ km)."""
    linhas = [b for b in resumo_grupo(seg, "bairro") if b["nome"]]
    iptu = geo_bh.iptu_medio()
    pares = [(iptu[geo_bh.normalizar(b["nome"])], b["mediana"], b["nome"]) for b in linhas if geo_bh.normalizar(b["nome"]) in iptu]
    if len(pares) < 5:
        return None
    rank = lambda xs: [sorted(xs).index(x) for x in xs]
    r = corr(rank([p[0] for p in pares]), rank([p[1] for p in pares]))
    return {"bairros": len(pares), "spearman": round(r, 2)}


def main(pasta, saida):
    seg = carregar(pasta)
    dias = sorted({datetime.fromtimestamp(s["t"] / 1000).strftime("%d/%m") for s in seg})
    rel = {"dias": dias, "trechos_firmes": len(seg), "km": round(len(seg) * 0.05, 1)}
    rel["velocidade"] = efeito_velocidade(seg)
    pas = passagens(seg)
    rel["repetibilidade"] = repetibilidade(pas)
    rel["mao_direcao"] = mao_direcao(pas)
    rel["defeitos"] = tipos_defeito(seg)
    territorio(seg)
    rel["fora_de_bh_km"] = round(sum(s["regional"] is None for s in seg) * 0.05, 1)
    rel["regional"] = resumo_grupo(seg, "regional", 3)
    rel["ivs"] = resumo_grupo(seg, "ivs", 2)
    tipo = lambda s: "Vila/favela" if s["tipo"] == "Vila" else ("Conjunto habitacional" if s["tipo"] == "Conjunto Habitacional" else "Bairro formal")
    for s in seg:
        s["tipo_g"] = tipo(s) if s["tipo"] else None
    rel["tipo_ocupacao"] = resumo_grupo(seg, "tipo_g", 0.5)
    rel["bairros"] = resumo_grupo(seg, "bairro", 1.0)
    rel["iptu_x_tremor"] = iptu_vs_tremor(seg)
    Path(saida).write_text(json.dumps(rel, ensure_ascii=False, indent=1))
    # trechos para o mapa
    Path(saida).with_suffix(".trechos.json").write_text(json.dumps(
        [{k: s[k] for k in ("lat", "lon", "rms_c", "defeito", "bairro", "regional", "ivs")} for s in seg], ensure_ascii=False))
    print(json.dumps(rel, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
