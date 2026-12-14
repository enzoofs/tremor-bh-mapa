#!/usr/bin/env python3
"""
Dados do Enzo: baixa o tremor que o Na Régua manda sozinho para o Supabase (tabela lab_dados) e grava
um CSV por dia, no mesmo formato dos arquivos do celular. Dispensa cabo e reinstalar o app.

Uso: python3 -I meus_dados.py     baixa tudo para meus/ruas/
Chave secreta do Supabase (só no PC): ~/.segredos/na-regua-supabase.txt
"""
import gzip
import json
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

URL = "https://dqpejihkdnndaklzyqwa.supabase.co"
CHAVE = Path.home() / ".segredos" / "na-regua-supabase.txt"
PASTA = Path(__file__).resolve().parent.parent / "meus" / "ruas"
PAGINA = 1000
CAMPOS = "inicio,fim,lat0,lon0,lat1,lon1,metros,kmh,amostras,rms,p95,pico,giro_graus,firme"
BH = timezone(timedelta(hours=-3))


def baixar(tipo="tremor", dias=None):
    """Linhas do banco, uma por minuto. [dias] limita aos mais recentes."""
    desde = f"&t=gte.{int((time.time() - dias * 86_400) * 1000)}" if dias else ""
    if not CHAVE.exists():
        sys.exit(f"falta a chave secreta em {CHAVE}")
    chave, minutos = CHAVE.read_text().strip(), []
    while True:
        url = f"{URL}/rest/v1/lab_dados?select=t,dados&tipo=eq.{tipo}{desde}&order=t,id&limit={PAGINA}&offset={len(minutos)}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"apikey": chave, "Accept-Encoding": "gzip"}), timeout=60) as r:
                corpo = r.read()
                pagina = json.loads(gzip.decompress(corpo) if r.headers.get("Content-Encoding") == "gzip" else corpo)
        except urllib.error.HTTPError as erro:
            sys.exit(f"Supabase recusou: HTTP {erro.code} {erro.read()[:200]!r}")
        minutos += pagina
        if len(pagina) < PAGINA:
            return minutos


def por_dia(minutos):
    """{dia: trechos em ordem}. Um trecho é único pela hora em que começou."""
    unicos = {s[0]: s for linha in minutos for s in linha["dados"]["s"] if len(s) == len(CAMPOS.split(","))}
    dias = defaultdict(list)
    for t in sorted(unicos):
        dias[datetime.fromtimestamp(t / 1000, BH).strftime("%Y-%m-%d")].append(unicos[t])
    return dict(dias)


def gravar(minutos, pasta=PASTA):
    dias = por_dia(minutos)
    if not dias:
        sys.exit("o banco do Na Régua veio vazio: mantive os arquivos que já estavam aqui")
    pasta.mkdir(parents=True, exist_ok=True)
    for dia, trechos in dias.items():
        (pasta / f"{dia}.csv").write_text("\n".join([CAMPOS, *(",".join(map(str, s)) for s in trechos)]) + "\n")
    print(f"{sum(map(len, dias.values()))} trechos do Enzo em {len(dias)} dias, até {max(dias)}")


if __name__ == "__main__":
    gravar(baixar())
