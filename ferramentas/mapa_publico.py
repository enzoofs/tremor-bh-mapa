#!/usr/bin/env python3
"""
Versão PÚBLICA do mapa de tremor: gera a pasta do site, pronta para hospedar.
Junta os dados do Enzo (Na Régua) com os dos voluntários (Tremor BH, ver voluntarios.py).

O que fica de fora, de propósito:
  - toda rua e todo buraco dentro das áreas de privacidade.json (casa e outros lugares);
  - data, hora e trajeto. Até a ordem das linhas é trocada, porque a original seguia o caminho do carro;
  - o número exato de passagens (sai só a faixa: 1, 2 ou 3, 4 ou mais);
  - leituras fora da malha de ruas (garagem, posto, estacionamento).

A página, os dados e os endereços são arquivos separados: os endereços só baixam se alguém usar a busca.

Uso:
  python3 -I mapa_publico.py --atualizar        baixa os dois bancos e gera site-publico/ (não publica)
  python3 -I mapa_publico.py <pasta ruas> <pasta do site>
  python3 -I mapa_publico.py --esconder <lat> <lon> [raio em metros]
"""
import html
import json
import math
import random
import shutil
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import analise_tremor as tremor  # noqa: E402
import bairros  # noqa: E402
import geo_bh  # noqa: E402
import lentidao  # noqa: E402
import mapa_tremor_3d as m  # noqa: E402
import meus_dados  # noqa: E402
import pisos  # noqa: E402
import voluntarios  # noqa: E402
from privacidade import toca_zona  # noqa: E402

ZONAS = AQUI.parent / "privacidade.json"  # nunca vai para a pasta do site
MODELO = AQUI / "mapa_publico.html"
BAIXAR = AQUI / "baixar.html"
MARCA = AQUI / "marca"  # logo, ícones, fonte e a imagem da prévia do link
APP = AQUI.parent.parent / "tremor-bh" / "app"
TERMOS = APP / "src" / "main" / "assets" / "termos.json"  # os mesmos que o app mostra
APK = APP / "build" / "outputs" / "apk" / "release"
RAIO_PADRAO_M = 1000
DESLOCA_M = (300, 600)  # o centro da área apagada não pode ser o lugar escondido

CAMPOS_RUA = ("nome", "rms", "conf", "mao2", "pontos", "calcamento")  # nome = posição na lista de nomes
CAMPOS_BURACO = ("nome", "pico", "repetido", "lon", "lat")


# ---------- áreas privadas ----------
def zona_deslocada(x, y, raio):
    sorteio = random.SystemRandom()
    ang, d = sorteio.uniform(0, 2 * math.pi), sorteio.uniform(*DESLOCA_M)
    return {"x": round(x + d * math.cos(ang)), "y": round(y + d * math.sin(ang)), "raio": raio}


def ler_zonas(arquivo=ZONAS):
    """Sem área configurada o programa para: melhor não gerar do que publicar a casa."""
    if not Path(arquivo).exists():
        sys.exit(f"falta {arquivo}: rode com --esconder antes de gerar o mapa público")
    zonas = json.loads(Path(arquivo).read_text())
    if not zonas:
        sys.exit(f"{arquivo} está vazio: nenhuma área protegida")
    return zonas


def esconder(lat, lon, raio):
    if raio <= DESLOCA_M[1]:
        sys.exit(f"raio precisa passar de {DESLOCA_M[1]} m para cobrir o lugar com folga")
    antigas = json.loads(ZONAS.read_text()) if ZONAS.exists() else []
    ZONAS.write_text(json.dumps([*antigas, zona_deslocada(*geo_bh.para_utm(lat, lon), raio)], indent=1))
    ZONAS.chmod(0o600)
    print(f"área de {raio} m adicionada; total: {len(antigas) + 1}")


# ---------- dados do site ----------
def montar_publico(malha, trechos, zonas, piso=None):
    grupos = [q for q in m.agrupar(malha, trechos) if not toca_zona(malha.pedacos[q["pedaco"]]["pts"], zonas)]
    pontos = [b for b in m.buracos(malha, trechos) if not toca_zona([b["p"], b["p"]], zonas)]
    nomes = sorted({malha.pedacos[q["pedaco"]]["nome"] for q in grupos} | {b["nome"] for b in pontos})
    indice = {nome: i for i, nome in enumerate(nomes)}
    ruas = [[indice[malha.pedacos[q["pedaco"]]["nome"]], round(q["rms"], 2), m.confianca(q["passagens"]),
             0 if malha.pedacos[q["pedaco"]]["unica"] else 1,
             [c for p in malha.pedacos[q["pedaco"]]["pts"][::q["sentido"]] for c in m.coord(p)],
             int(piso is not None and piso.calcamento(malha.pedacos[q["pedaco"]]["pts"]))] for q in grupos]
    marcas = [[indice[b["nome"]], b["pico"], int(b["vezes"] >= 2), *m.coord(b["p"])] for b in pontos]
    return {
        "nomes": nomes,
        "ruas": sorted(ruas, key=lambda r: (r[0], r[4])),  # ordem alfabética: a original seguia o trajeto
        "buracos": sorted(marcas),
        "faixas": [[None if limite == float("inf") else limite, c, nome] for limite, c, nome in m.FAIXAS],
        "ruim": m.LIMITE_RUIM,
    }


# ---------- página de download ----------
def pagina_baixar(modelo, termos, versao, tamanho):
    blocos = "".join(
        f"<h3>{html.escape(s['titulo'])}</h3><ul>{''.join(f'<li>{html.escape(i)}</li>' for i in s['itens'])}</ul>" for s in termos)
    return (modelo.replace("<!--VERSAO-->", html.escape(versao))
            .replace("<!--TAMANHO-->", f"{tamanho / 1e6:.1f}".replace(".", ","))
            .replace("<!--TERMOS-->", blocos))


def config_vercel():
    return json.dumps({"cleanUrls": True, "redirects": [
        # endereço antigo: o app 1.1 ainda aponta para ele
        {"source": f"/{resto}", "has": [{"type": "host", "value": "mapa-tremores-bh.vercel.app"}],
         "destination": f"https://tremor-bh.vercel.app/{resto}", "permanent": False} for resto in ("", ":resto+")], "headers": [{"source": "/tremor-bh.apk", "headers": [
        {"key": "Content-Type", "value": "application/vnd.android.package-archive"},
        {"key": "Content-Disposition", "value": "attachment; filename=tremor-bh.apk"}]}]}, indent=1)


def pagina_mapa(modelo=None):
    """A página do mapa com o analises.js dentro: o robô republica a página, mas não baixaria um arquivo à parte."""
    modelo = MODELO.read_text() if modelo is None else modelo
    if "<!-- analises.js -->" not in modelo:
        sys.exit("a página do mapa perdeu a marca <!-- analises.js -->")
    return modelo.replace("<!-- analises.js -->", f"<script>\n{(AQUI / 'analises.js').read_text()}</script>")


def publicar_app(site):
    info = json.loads((APK / "output-metadata.json").read_text())["elements"][0]
    apk = APK / info["outputFile"]
    if "unsigned" in apk.name:
        sys.exit("o APK está sem assinatura: confira release.* em tremor-bh/local.properties")
    shutil.copyfile(apk, site / "tremor-bh.apk")
    (site / "baixar.html").write_text(
        pagina_baixar(BAIXAR.read_text(), json.loads(TERMOS.read_text()), info["versionName"], apk.stat().st_size))
    (site / "versao.json").write_text(json.dumps({"codigo": info["versionCode"], "nome": info["versionName"]}))  # o app confere se há versão nova
    (site / "vercel.json").write_text(config_vercel())


def gerar_lentidao(zonas):
    """Baixa a trilha direto do banco: ela tem o caminho completo, então não fica em arquivo."""
    malha = m.Malha(json.loads(m.VIAS.read_text())["elements"])
    meus = lentidao.trechos(lentidao.pontos(meus_dados.baixar("trilha", lentidao.DIAS)))
    if not meus:
        sys.exit("a trilha do Na Régua veio vazia")
    deles = lentidao.de_voluntarios(voluntarios.baixar_tabela("velocidades"))
    print(f"lentidão: {len(meus)} trechos do Enzo e {len(deles)} de voluntários")
    return lentidao.montar_publico(malha, meus + deles, zonas)


def gerar_dados(pasta, zonas):
    """Dados do site: os trechos do Enzo mais os dos voluntários, já sem as áreas privadas."""
    trechos = m.carregar(pasta)
    if not trechos:
        sys.exit(f"nenhum trecho firme em {pasta}")
    malha = m.Malha(json.loads(m.VIAS.read_text())["elements"])
    expoente = tremor.efeito_velocidade(trechos)["expoente"]
    extra = voluntarios.juntar(malha, trechos, voluntarios.ler(), expoente)
    trechos = trechos + extra["trechos"]
    print(f"voluntários: {extra['aceitos']} aparelho(s) no mapa, {extra['esperando']} esperando mais dados ou com medição estranha, {extra['motos']} de moto (fora do mapa)")
    tremor.tipos_defeito(trechos)
    return montar_publico(malha, trechos, zonas, pisos.ler())


def texto_dados(dados):
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def main():
    args = sys.argv[1:]
    if args[:1] == ["--esconder"] and len(args) in (3, 4):
        return esconder(float(args[1]), float(args[2]), int(args[3]) if len(args) == 4 else RAIO_PADRAO_M)
    if args == ["--atualizar"]:
        meus_dados.gravar(meus_dados.baixar())
        voluntarios.baixar()
        args = [meus_dados.PASTA, AQUI.parent / "site-publico"]
    if len(args) != 2:
        sys.exit(__doc__)
    zonas = ler_zonas()
    dados = gerar_dados(args[0], zonas)
    site = Path(args[1])
    site.mkdir(parents=True, exist_ok=True)
    (site / "dados.json").write_text(texto_dados(dados))
    (site / "lentidao.json").write_text(texto_dados(gerar_lentidao(zonas)))
    (site / "index.html").write_text(pagina_mapa())
    shutil.copyfile(m.BUSCA, site / "busca_endereco.js")
    for arquivo in MARCA.iterdir():
        shutil.copyfile(arquivo, site / arquivo.name)
    shutil.copyfile(m.ENDERECOS, site / "enderecos.json")
    bairros.gravar_no_site(site)
    publicar_app(site)
    print(f"site em {site}: {len(dados['ruas'])} pedaços de rua, {len(dados['buracos'])} buracos, {len(zonas)} área(s) apagada(s)")


if __name__ == "__main__":
    main()
