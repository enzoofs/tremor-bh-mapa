#!/usr/bin/env python3
"""
Robô do site: baixa os dois bancos (Na Régua e Tremor BH), refaz os dados do mapa e publica sozinho.
Roda às 4h pelo systemd (tremor-bh-site.timer) ou, se o PC estava desligado, assim que ele liga. Uma vez por dia de propósito: atualizar de hora em hora
mostraria por onde o carro está passando.

Só troca o dados.json (tremor) e o lentidao.json. Página, termos e APK só mudam quando alguém publica à mão.
Para sem publicar se aparecer algo em área privada ou se o mapa encolher demais.

Uso: python3 -I atualizar_site.py [--ensaio]     --ensaio faz tudo, menos publicar
"""
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import geo_bh  # noqa: E402
import mapa_publico  # noqa: E402
import meus_dados  # noqa: E402
import voluntarios  # noqa: E402

SITE = AQUI.parent / "site-publico"
NO_AR = "https://tremor-bh.vercel.app/"
VERCEL = ["npx", "--yes", "vercel@69.1.0", "deploy", "--prod", "--yes"]  # versão fixa: nada novo entra sozinho
MINIMO = 0.9  # voluntário pode apagar os dados dele, mas sumir mais de 10% é defeito
TENTATIVAS, PAUSA = 8, 15  # a Vercel leva alguns segundos para servir a versão nova: confere por até ~2 min


def ler_no_ar(arquivo, fresco=False):
    # fresco: endereço diferente a cada vez, para a borda da Vercel não devolver a cópia velha
    pedido = urllib.request.Request(NO_AR + arquivo + (f"?v={time.time_ns()}" if fresco else ""), headers={"Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(pedido, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as erro:
        if erro.code == 404:
            return None  # arquivo novo, ainda não publicado
        raise


def conferir(novo, atual, zonas):
    """Última barreira antes de publicar, olhando só o arquivo que vai para o ar."""
    linhas = [next(c for c in r if isinstance(c, list)) for r in novo["ruas"]]  # a 1ª lista de cada rua é o desenho dela
    pontos = [(c[i + 1], c[i]) for c in linhas for i in range(0, len(c), 2)]
    pontos += [(b[4], b[3]) for b in novo.get("buracos", [])]
    if not zonas or any(math.dist(geo_bh.para_utm(*p), (z["x"], z["y"])) <= z["raio"] for p in pontos for z in zonas):
        sys.exit("NÃO publiquei: há ponto em área privada ou nenhuma área configurada")
    if atual and len(novo["ruas"]) < MINIMO * len(atual["ruas"]):
        sys.exit(f"NÃO publiquei: o mapa encolheu de {len(atual['ruas'])} para {len(novo['ruas'])} pedaços")


def esperar_no_ar(textos, ler=lambda nome: ler_no_ar(nome, fresco=True), dormir=time.sleep):
    """True quando o site já serve todos os arquivos novos."""
    for tentativa in range(TENTATIVAS):
        if tentativa:
            dormir(PAUSA)
        if all(ler(nome) == json.loads(texto) for nome, texto in textos.items()):
            return True
    return False


def publicar(textos):
    anteriores = {nome: (SITE / nome).read_text() for nome in textos if (SITE / nome).exists()}
    for nome, texto in textos.items():
        (SITE / nome).write_text(texto)
    try:
        subprocess.run(VERCEL, cwd=SITE, check=True, timeout=600, env={**os.environ, "VERCEL_TELEMETRY_DISABLED": "1"})
    except (subprocess.SubprocessError, OSError) as erro:
        for nome, texto in anteriores.items():
            (SITE / nome).write_text(texto)
        sys.exit(f"a Vercel não publicou: {erro}")
    finally:
        (SITE / ".env.local").unlink(missing_ok=True)  # a CLI cria com um token dentro


def main():
    zonas = mapa_publico.ler_zonas()
    meus_dados.gravar(meus_dados.baixar())
    voluntarios.baixar()
    novos = {"dados.json": mapa_publico.gerar_dados(meus_dados.PASTA, zonas), "lentidao.json": mapa_publico.gerar_lentidao(zonas)}
    textos = {nome: mapa_publico.texto_dados(d) for nome, d in novos.items()}
    no_ar = {nome: ler_no_ar(nome) for nome in novos}
    for nome, dados in novos.items():
        conferir(dados, no_ar[nome], zonas)
        print(f"{nome}: {len((no_ar[nome] or {'ruas': []})['ruas'])} -> {len(dados['ruas'])} pedaços")
    if all(json.loads(textos[nome]) == no_ar[nome] for nome in novos):
        return print("nada novo para publicar")
    if sys.argv[1:] == ["--ensaio"]:
        return print("ensaio, não publiquei")
    publicar(textos)
    if not esperar_no_ar(textos):
        sys.exit(f"a Vercel aceitou, mas o site ainda mostra os dados antigos depois de {TENTATIVAS * PAUSA} s")
    print("publicado")


if __name__ == "__main__":
    main()
