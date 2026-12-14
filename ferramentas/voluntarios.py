#!/usr/bin/env python3
"""
Voluntários do app Tremor BH: baixa do Supabase e prepara para entrar no mapa junto com os dados do Enzo.

Cada carro, celular e lugar onde ele fica (console, suporte) treme de um jeito, então cada aparelho é corrigido uma vez, e aí vale em qualquer rua:
  1. cruzou com o Enzo: compara as ruas que os dois mediram;
  2. cruzou com alguém já corrigido: usa essa pessoa como ponte;
  3. não cruzou com ninguém: iguala o meio das medições dele ao meio de todo mundo (mais grosseiro, mas entra).
Ninguém precisa passar onde o outro passou para a rua aparecer no mapa.

Moto fica guardada, mas fora do mapa, até haver dados para comparar com carro. Sem resposta (app 1.0 a 1.2) conta como carro.

Uso: python3 -I voluntarios.py     baixa tudo para voluntarios/medicoes.json
Chave secreta do Supabase (só no PC): ~/.segredos/tremor-bh-supabase.txt
"""
import json
import math
import statistics as st
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import analise_tremor as tremor  # noqa: E402
import geo_bh  # noqa: E402
import mapa_tremor_3d as m  # noqa: E402

URL = "https://keyqyopujifenlbgkofd.supabase.co"
CHAVE = Path.home() / ".segredos" / "tremor-bh-supabase.txt"
ARQUIVO = AQUI.parent / "voluntarios" / "medicoes.json"
PAGINA = 500

AREA = (-20.25, -44.35, -19.45, -43.60)  # BH e vizinhas: sul, oeste, norte, leste
MIN_EM_COMUM = 30         # pedaços de rua medidos pelos dois
FATOR = (0.25, 4.0)       # fora disso não é diferença de carro, é medição errada. Já veio um carro que treme 3x mais, e os dados batiam
MIN_SOZINHO = 100         # sem cruzar com ninguém: pedaços para o meio dele ser confiável (~5 km)
MAX_DISPERSAO = 0.5       # metade dos pedaços precisa bater dentro de ~50% depois de corrigir
HORA_MS = 3_600_000


# ---------- baixar ----------
def baixar_tabela(tabela):
    if not CHAVE.exists():
        sys.exit(f"falta a chave secreta em {CHAVE}")
    chave, lotes = CHAVE.read_text().strip(), []
    while True:
        url = f"{URL}/rest/v1/{tabela}?select=*&order=lote&limit={PAGINA}&offset={len(lotes)}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"apikey": chave}), timeout=60) as r:
                pagina = json.load(r)
        except urllib.error.HTTPError as erro:
            if erro.code == 404:
                print(f"a tabela {tabela} ainda não existe no banco")
                return []
            sys.exit(f"Supabase recusou: HTTP {erro.code} {erro.read()[:200]!r}")
        lotes += pagina
        if len(pagina) < PAGINA:
            return lotes


def baixar():
    lotes = baixar_tabela("medicoes")
    ARQUIVO.parent.mkdir(exist_ok=True)
    # sobrescreve: quem apagou os dados no app some daqui também
    ARQUIVO.write_text(json.dumps(lotes))
    print(f"{len(lotes)} lotes de {len({l['aparelho'] for l in lotes})} aparelhos em {ARQUIVO}")


def ler():
    return json.loads(ARQUIVO.read_text()) if ARQUIVO.exists() else []


# ---------- preparar ----------
def plausivel(r):
    if not isinstance(r, list) or len(r) != 9 or not all(type(n) in (int, float) and math.isfinite(n) for n in r):
        return False
    la0, lo0, la1, lo1, metros, kmh, rms, _, pico = r
    dentro = all(AREA[0] <= la <= AREA[2] and AREA[1] <= lo <= AREA[3] for la, lo in ((la0, lo0), (la1, lo1)))
    return dentro and 40 <= metros <= 120 and 15 <= kmh <= 160 and 0.03 <= rms <= 6 and rms <= pico <= 80


def validar(linhas):
    """Qualquer um pode mandar lixo com a chave do app: só passa o que parece carro em rua de BH."""
    out = []
    for r in linhas if isinstance(linhas, list) else []:
        if not plausivel(r):
            continue
        a, b = geo_bh.para_utm(r[0], r[1]), geo_bh.para_utm(r[2], r[3])
        if not 15 <= math.dist(a, b) <= 125:
            continue
        out.append({"x0": a[0], "y0": a[1], "x1": b[0], "y1": b[1], "rumo": m.rumo(a, b), "kmh": r[5], "rms": r[6], "pico": r[8]})
    return out


def valores(malha, trechos):
    return {(q["pedaco"], q["sentido"]): q["rms"] for q in m.agrupar(malha, trechos) if q["rms"] > 0}


def em_comum(regua, dele):
    return [math.log(regua[k] / dele[k]) for k in regua.keys() & dele.keys()]


def fator_por_ruas(comuns):
    """Quanto corrigir, pelas ruas em comum. None se as medições não acompanham uma à outra (celular solto, dado falso)."""
    centro = st.median(comuns)
    fator = math.exp(centro)
    bate = st.median(abs(c - centro) for c in comuns) <= MAX_DISPERSAO
    return fator if bate and FATOR[0] <= fator <= FATOR[1] else None


def fator_pelo_meio(regua, dele):
    if len(dele) < MIN_SOZINHO:
        return None
    fator = st.median(regua.values()) / st.median(dele.values())
    return fator if FATOR[0] <= fator <= FATOR[1] else None


def corrigir(trechos, fator):
    return [{**s, "rms": s["rms"] * fator, "rms_c": s["rms_c"] * fator, "pico": s["pico"] * fator} for s in trechos]


def juntar(malha, meus, lotes, expoente):
    """Trechos dos voluntários já corrigidos, no formato do mapa. Não inclui os do Enzo."""
    motos = {l["aparelho"] for l in lotes if l.get("veiculo") == "moto"}
    lotes = [l for l in lotes if l.get("veiculo") != "moto"]
    por_aparelho = defaultdict(list)
    for n, lote in enumerate(sorted(lotes, key=lambda l: l["lote"])):
        # sem horário de verdade: o mesmo lote é uma passagem, e cada lote fica longe do outro (e das datas do Enzo)
        t = -(n + 1) * HORA_MS
        por_aparelho[lote["aparelho"]] += [
            {**s, "t": t, "rms_c": s["rms"] * (tremor.VEL_REF / s["kmh"]) ** expoente} for s in validar(lote["trechos"])]
    medidas = {a: valores(malha, ts) for a, ts in por_aparelho.items()}
    prontos, recusados, faltam = [], set(), set(por_aparelho)
    regua = valores(malha, meus)
    medicoes = defaultdict(list, {k: [x] for k, x in regua.items()})  # por pedaço: uma medição de cada aparelho
    while faltam:
        # sempre o que mais cruza com quem já está corrigido; cada um que entra vira ponte para os próximos
        comuns = {a: em_comum(regua, medidas[a]) for a in faltam}
        melhor = max(sorted(faltam), key=lambda a: len(comuns[a]))
        if len(comuns[melhor]) < MIN_EM_COMUM:
            break
        faltam = faltam - {melhor}
        fator = fator_por_ruas(comuns[melhor])
        if fator is None:
            recusados = recusados | {melhor}
            continue
        prontos = prontos + corrigir(por_aparelho[melhor], fator)
        for k, x in medidas[melhor].items():
            medicoes[k].append(x * fator)
            regua[k] = st.median(medicoes[k])
    esperando = len(recusados)
    for a in sorted(faltam):
        fator = fator_pelo_meio(regua, medidas[a])
        if fator is None:
            esperando += 1
        else:
            prontos = prontos + corrigir(por_aparelho[a], fator)
    return {"trechos": prontos, "aceitos": len(por_aparelho) - esperando, "esperando": esperando, "motos": len(motos)}


if __name__ == "__main__":
    baixar()
