#!/usr/bin/env python3
"""
Lentidão: a que velocidade o carro atravessa cada pedaço de 50 m, por período do dia, contando o tempo parado no trânsito.

Parada de passageiro não é trânsito e mostraria onde o Enzo parou. Por isso:
  - mais de 2 min parado no mesmo pedaço: o trecho é descartado, em qualquer rua;
  - rua de bairro: o tempo parado não conta, só a velocidade andando;
  - avenida e rua principal: conta (semáforo, fila);
  - a pé: mais de 3 min sem passar de 15 km/h, ou o começo e o fim nesse ritmo, é descartado.

Fontes: trilha do Na Régua (GPS a cada segundo, com hora) e, dos voluntários, a tabela velocidades (app 1.4 em diante),
que só diz a faixa do dia. O tremor não serve: ele ignora tudo abaixo de 15 km/h.
"""
import math
import statistics as st
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import geo_bh
import mapa_tremor_3d as m
import privacidade
import voluntarios

BH = timezone(timedelta(hours=-3))
PERIODOS = [("todos", "Qualquer horário"), ("manha", "Manhã, 6h às 10h"), ("tarde", "Tarde, 10h às 16h"),
            ("pico", "Pico, 16h às 20h"), ("noite", "Noite, 20h às 6h"), ("fds", "Fim de semana, 6h às 20h")]
# do mais lento ao mais rápido: (até km/h, cor, nome)
FAIXAS = [(10, "#f0249b", "quase parado"), (20, "#EF4444", "lento"), (30, "#F59E0B", "devagar"),
          (45, "#A3E635", "andando bem"), (float("inf"), "#16A34A", "livre")]
RUA_DE_BAIRRO = {"residential", "living_street", "unclassified", "service"}
DIAS = 90                # trânsito muda; e baixar a trilha de um ano todo dia estouraria o plano grátis do banco
TRECHO_M = 50
TRECHO_MAX_M = 125       # GPS pulou: não dá para saber por onde foi
PRECISAO_MAX_M = 25
SEM_SINAL_MS = 30_000
PARADO_KMH = 3
PARADA_MAX_S = 120
VELOCIDADE_MAX = 160
ARRANCADA_KMH = 15       # carro em fila passa disso de vez em quando; quem está a pé, nunca
A_PE_S = 180
FAIXAS_APP = ("manha", "tarde", "pico", "noite")  # posição = número que o app manda


def hora_periodo(hora):
    return "manha" if 6 <= hora < 10 else "tarde" if 10 <= hora < 16 else "pico" if 16 <= hora < 20 else "noite"


def periodo(t_ms):
    d = datetime.fromtimestamp(t_ms / 1000, BH)
    nome = hora_periodo(d.hour)
    return "fds" if d.weekday() >= 5 and nome != "noite" else nome


def pontos(minutos):
    """Linhas do banco -> (t, lat, lon, km/h, rumo, precisão), em ordem e só com GPS bom."""
    todos = ((linha["t"] + p[0], *p[1:6]) for linha in minutos for p in linha["dados"]["p"])
    return sorted(p for p in todos if None not in (p[1], p[2], p[3], p[5]) and p[5] <= PRECISAO_MAX_M)


def trechos(pts):
    """Corta a trilha a cada 50 m andados, com a duração e quanto dela foi parado."""
    out, inicio, anterior, parado, topo = [], None, None, 0.0, 0.0
    for p in pts:
        xy = geo_bh.para_utm(p[1], p[2])
        if inicio is None or p[0] - anterior[0] > SEM_SINAL_MS:
            inicio, anterior, parado, topo = (p[0], xy), p, 0.0, 0.0
            continue
        if p[3] < PARADO_KMH:
            parado += (p[0] - anterior[0]) / 1000
        anterior, topo = p, max(topo, p[3])
        metros = math.dist(inicio[1], xy)
        if metros < TRECHO_M:
            continue
        s = (p[0] - inicio[0]) / 1000
        if metros <= TRECHO_MAX_M and parado <= PARADA_MAX_S and s > 0 and metros / s * 3.6 <= VELOCIDADE_MAX:
            (x0, y0), (x1, y1) = inicio[1], xy
            out.append({"t": inicio[0], "periodo": periodo(inicio[0]), "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                        "rumo": m.rumo((x0, y0), (x1, y1)), "metros": metros, "s": s, "parado": parado, "topo": topo})
        inicio, parado, topo = (p[0], xy), 0.0, 0.0
    return sem_caminhada(out)


def sem_caminhada(lista):
    out, devagar, andou = [], [], False
    for s in lista:
        if s["topo"] < ARRANCADA_KMH:
            devagar.append(s)
            continue
        if andou and devagar and devagar[-1]["t"] + devagar[-1]["s"] * 1000 - devagar[0]["t"] <= A_PE_S * 1000:
            out += devagar
        out.append(s)
        devagar, andou = [], True
    return out


def agrupar(malha, lista):
    """Um registro por pedaço e sentido: para cada período, (km/h típico, confiança) ou None."""
    leituras = defaultdict(list)
    for s in lista:
        for (p, sentido), metros in malha.casar(s).items():
            segundos = s["s"] - s["parado"] if malha.pedacos[p]["tipo"] in RUA_DE_BAIRRO else s["s"]
            leituras[(p, sentido)].append((s["t"], metros, max(segundos, 1) * metros / s["metros"], s["periodo"]))
    out = []
    for (p, sentido), itens in leituras.items():
        minimo = m.comprimento(malha.pedacos[p]["pts"]) * m.COBERTURA_MIN
        passagens = [(sum(i[1] for i in g) / sum(i[2] for i in g) * 3.6, g[0][3])
                     for g in m.separar_passagens(itens) if sum(i[1] for i in g) >= minimo]
        if passagens:
            por_periodo = [[v for v, quando in passagens if nome in ("todos", quando)] for nome, _ in PERIODOS]
            out.append({"pedaco": p, "sentido": sentido,
                        "periodos": [(round(st.median(v)), m.confianca(len(v))) if v else None for v in por_periodo]})
    return sorted(out, key=lambda r: (r["pedaco"], r["sentido"]))


def plausivel(r):
    if not isinstance(r, list) or len(r) != 8 or not all(type(n) in (int, float) and math.isfinite(n) for n in r):
        return False
    la0, lo0, la1, lo1, metros, s, parado, faixa = r
    sul, oeste, norte, leste = voluntarios.AREA
    dentro = all(sul <= la <= norte and oeste <= lo <= leste for la, lo in ((la0, lo0), (la1, lo1)))
    return (dentro and 40 <= metros <= TRECHO_MAX_M and s >= 1 and 0 <= parado <= min(s, PARADA_MAX_S)
            and metros / s * 3.6 <= VELOCIDADE_MAX and faixa in range(len(FAIXAS_APP)))


def de_voluntarios(lotes):
    """Trechos dos voluntários no mesmo formato. Moto fica de fora: ela passa entre os carros parados."""
    out = []
    for n, lote in enumerate(sorted(lotes, key=lambda l: l["lote"])):
        try:
            fim_de_semana = date.fromisoformat(lote["dia"]).weekday() >= 5
        except (TypeError, ValueError):
            continue
        if lote.get("veiculo") == "moto" or not isinstance(lote["trechos"], list):
            continue
        for r in filter(plausivel, lote["trechos"]):
            a, b = geo_bh.para_utm(r[0], r[1]), geo_bh.para_utm(r[2], r[3])
            if not 15 <= math.dist(a, b) <= TRECHO_MAX_M:
                continue
            faixa = FAIXAS_APP[int(r[7])]
            # sem hora de verdade: cada lote é uma passagem, longe das outras
            out.append({"t": -(n + 1) * voluntarios.HORA_MS, "periodo": "fds" if fim_de_semana and faixa != "noite" else faixa,
                        "x0": a[0], "y0": a[1], "x1": b[0], "y1": b[1], "rumo": m.rumo(a, b),
                        "metros": math.dist(a, b), "s": r[5], "parado": r[6]})
    return out


def montar_publico(malha, lista, zonas):
    grupos = [r for r in agrupar(malha, lista) if not privacidade.toca_zona(malha.pedacos[r["pedaco"]]["pts"], zonas)]
    nomes = sorted({malha.pedacos[r["pedaco"]]["nome"] for r in grupos})
    indice = {nome: i for i, nome in enumerate(nomes)}
    ruas = [[indice[malha.pedacos[r["pedaco"]]["nome"]], 0 if malha.pedacos[r["pedaco"]]["unica"] else 1,
             [c for p in malha.pedacos[r["pedaco"]]["pts"][::r["sentido"]] for c in m.coord(p)],
             [list(v) if v else 0 for v in r["periodos"]]] for r in grupos]
    return {"nomes": nomes, "periodos": [nome for _, nome in PERIODOS],
            "faixas": [[None if limite == float("inf") else limite, cor, nome] for limite, cor, nome in FAIXAS],
            "ruas": sorted(ruas, key=lambda r: (r[0], r[2]))}
