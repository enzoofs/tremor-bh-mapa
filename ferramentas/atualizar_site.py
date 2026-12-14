#!/usr/bin/env python3
"""
Robô do site: baixa os dois bancos (Na Régua e Tremor BH), refaz os dados do mapa e publica sozinho.
Roda às 4h pelo systemd (tremor-bh-site.timer) ou, se o PC estava desligado, assim que ele liga. Uma vez por dia de propósito: atualizar de hora em hora
mostraria por onde o carro está passando.

Só troca o dados.json. Página, termos e APK só mudam quando alguém publica à mão.
Para sem publicar se aparecer algo em área privada ou se o mapa encolher demais.

Uso: python3 -I atualizar_site.py [--ensaio]     --ensaio faz tudo, menos publicar
"""
import json
import math
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import geo_bh  # noqa: E402
import mapa_publico  # noqa: E402
import meus_dados  # noqa: E402
import voluntarios  # noqa: E402

SITE = AQUI.parent / "site-publico"
NO_AR = "https://tremor-bh.vercel.app/dados.json"
VERCEL = ["npx", "--yes", "vercel@69.1.0", "deploy", "--prod", "--yes"]  # versão fixa: nada novo entra sozinho
MINIMO = 0.9  # voluntário pode apagar os dados dele, mas sumir mais de 10% é defeito


def ler_no_ar():
    pedido = urllib.request.Request(NO_AR, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(pedido, timeout=60) as r:
        return json.load(r)


def conferir(novo, atual, zonas):
    """Última barreira antes de publicar, olhando só o arquivo que vai para o ar."""
    pontos = [(r[4][i + 1], r[4][i]) for r in novo["ruas"] for i in range(0, len(r[4]), 2)]
    pontos += [(b[4], b[3]) for b in novo["buracos"]]
    if not zonas or any(math.dist(geo_bh.para_utm(*p), (z["x"], z["y"])) <= z["raio"] for p in pontos for z in zonas):
        sys.exit("NÃO publiquei: há ponto em área privada ou nenhuma área configurada")
    if len(novo["ruas"]) < MINIMO * len(atual["ruas"]):
        sys.exit(f"NÃO publiquei: o mapa encolheu de {len(atual['ruas'])} para {len(novo['ruas'])} pedaços")


def publicar(texto):
    arquivo = SITE / "dados.json"
    anterior = arquivo.read_text()
    arquivo.write_text(texto)
    try:
        subprocess.run(VERCEL, cwd=SITE, check=True, timeout=600, env={**os.environ, "VERCEL_TELEMETRY_DISABLED": "1"})
    except (subprocess.SubprocessError, OSError) as erro:
        arquivo.write_text(anterior)
        sys.exit(f"a Vercel não publicou: {erro}")
    finally:
        (SITE / ".env.local").unlink(missing_ok=True)  # a CLI cria com um token dentro


def main():
    zonas = mapa_publico.ler_zonas()
    meus_dados.gravar(meus_dados.baixar())
    voluntarios.baixar()
    novo, atual = mapa_publico.gerar_dados(meus_dados.PASTA, zonas), ler_no_ar()
    conferir(novo, atual, zonas)
    resumo = f"{len(atual['ruas'])} -> {len(novo['ruas'])} pedaços, {len(atual['buracos'])} -> {len(novo['buracos'])} buracos"
    texto = mapa_publico.texto_dados(novo)
    if json.loads(texto) == atual:
        return print("nada novo para publicar")
    if sys.argv[1:] == ["--ensaio"]:
        return print(f"ensaio, não publiquei: {resumo}")
    publicar(texto)
    if ler_no_ar() != json.loads(texto):
        sys.exit("a Vercel aceitou, mas o site ainda mostra os dados antigos")
    print(f"publicado: {resumo}")


if __name__ == "__main__":
    main()
