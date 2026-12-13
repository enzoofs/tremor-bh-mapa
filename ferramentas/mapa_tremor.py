#!/usr/bin/env python3
"""
Mapa do laboratório de ruas (tremor) do Na Régua.

Lê os CSVs de files/ruas/ puxados do celular e gera um HTML local com as ruas
coloridas pelo quanto o carro sacudiu. Fica SÓ no PC: a trilha mostra a casa do Enzo.

Uso:
    python3 mapa_tremor.py <pasta com os CSVs> <saida.html>
"""
import csv
import glob
import json
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

BH = timezone(timedelta(hours=-3))

# Faixas de tremor (rms vertical em m/s²), tiradas da distribuição dos 2 primeiros dias:
# p10 = 0,30 · mediana = 0,47 · p90 = 0,84 · p99 = 1,30
FAIXAS = [
    (0.40, "#16a34a", "lisa (< 0,40)"),
    (0.60, "#a3e635", "normal (0,40–0,60)"),
    (0.85, "#f59e0b", "ruim (0,60–0,85)"),
    (1.10, "#ef4444", "muito ruim (0,85–1,10)"),
    (99.0, "#7f1d1d", "buraqueira (> 1,10)"),
]
CELULA_GRAUS = 0.0004  # ~40 m: junta passagens no mesmo ponto
SEPARA_PASSAGEM_MS = 10 * 60 * 1000  # passagens com menos de 10 min de diferença contam como uma só


def ler_trechos(pasta):
    """Lê todos os CSVs do dia e devolve uma lista de dicts com números."""
    trechos = []
    for arquivo in sorted(glob.glob(os.path.join(pasta, "*.csv"))):
        with open(arquivo, newline="") as f:
            for linha in csv.DictReader(f):
                try:
                    trechos.append({k: float(v) for k, v in linha.items()})
                except (TypeError, ValueError):
                    print(f"linha quebrada ignorada em {arquivo}: {linha}", file=sys.stderr)
    return trechos


def cor(rms):
    return next(c for limite, c, _ in FAIXAS if rms < limite)


def celula(t):
    return (round((t["lat0"] + t["lat1"]) / 2 / CELULA_GRAUS), round((t["lon0"] + t["lon1"]) / 2 / CELULA_GRAUS))


def pontos_confirmados(firmes):
    """Pontos ruins que apareceram em 2+ passagens diferentes (mais confiáveis que uma leitura só)."""
    grupos = defaultdict(list)
    for t in firmes:
        grupos[celula(t)].append(t)
    saida = []
    for lista in grupos.values():
        lista = sorted(lista, key=lambda t: t["inicio"])
        passagens = [lista[0]]
        for t in lista[1:]:
            if t["inicio"] - passagens[-1]["inicio"] > SEPARA_PASSAGEM_MS:
                passagens.append(t)
        if len(passagens) < 2:
            continue
        mediana = statistics.median(p["rms"] for p in passagens)
        if mediana >= 0.85:
            saida.append({
                "lat": statistics.mean(p["lat0"] for p in passagens),
                "lon": statistics.mean(p["lon0"] for p in passagens),
                "rms": round(mediana, 2),
                "passagens": len(passagens),
                "pico": round(max(p["pico"] for p in passagens), 1),
            })
    return sorted(saida, key=lambda p: -p["rms"])


def montar_dados(trechos):
    linhas = []
    for t in trechos:
        quando = datetime.fromtimestamp(t["inicio"] / 1000, BH)
        linhas.append({
            "c": [[t["lat0"], t["lon0"]], [t["lat1"], t["lon1"]]],
            "cor": cor(t["rms"]),
            "firme": t["firme"] == 1,
            "txt": f"{quando:%d/%m %H:%M} · {t['kmh']:.0f} km/h<br>tremor {t['rms']:.2f} · pico {t['pico']:.1f} m/s²"
                   + ("" if t["firme"] == 1 else "<br><i>celular mexeu (giro {:.0f}°)</i>".format(t["giro_graus"])),
        })
    return linhas


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    pasta, saida = sys.argv[1], sys.argv[2]
    trechos = ler_trechos(pasta)
    if not trechos:
        sys.exit(f"nenhum trecho em {pasta}")
    firmes = [t for t in trechos if t["firme"] == 1]
    dados = {
        "linhas": montar_dados(trechos),
        "confirmados": pontos_confirmados(firmes),
        "faixas": [[c, nome] for _, c, nome in FAIXAS],
        "resumo": f"{len(trechos)} trechos · {sum(t['metros'] for t in trechos) / 1000:.0f} km · "
                  f"{100 * len(firmes) // len(trechos)}% com celular firme",
    }
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mapa_tremor.html")) as f:
        modelo = f.read()
    with open(saida, "w") as f:
        f.write(modelo.replace("/*DADOS*/null", json.dumps(dados, ensure_ascii=False)))
    print(f"mapa salvo em {saida} ({len(dados['confirmados'])} pontos ruins confirmados)")


if __name__ == "__main__":
    main()
