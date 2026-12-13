#!/usr/bin/env python3
"""
Base de endereços para a busca do mapa 3D (rua + número -> coordenada).

Fonte: CNEFE do Censo 2022 (IBGE), um zip por cidade em geo/cnefe/. Só guarda rua, número,
bairro e coordenada: complemento, CEP e tipo de imóvel ficam de fora.

Uso (só quando trocar os zips): python3 -I enderecos.py
Gera geo/enderecos.json, que o mapa_tremor_3d.py embute no HTML.
"""
import csv
import io
import json
import re
import statistics as st
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import geo_bh  # noqa: E402

GEO = AQUI.parent / "geo"
SAIDA = GEO / "enderecos.json"
AREA = (-20.0154, -44.0534, -19.6104, -43.8809)  # mesma área da malha de ruas (sul, oeste, norte, leste)
NIVEIS_BONS = {"1", "2", "3", "4"}  # 5 e 6 são só o centro da localidade ou do setor
CELULA_GRAUS = 0.004    # ~400 m: trechos mais afastados que isso são ruas diferentes de mesmo nome
ESCALA = 100_000        # coordenada guardada com 5 casas (~1 m)
MAX_BAIRROS = 3


def chave(nome):
    return geo_bh.normalizar(nome)


def titulo(texto):
    """'SAGRADA FAMILIA' -> 'Sagrada Familia', com preposições em minúscula."""
    minusculas = {"Da", "De", "Do", "Das", "Dos", "E"}
    palavras = texto.title().split()
    return " ".join(p.lower() if i and p in minusculas else p for i, p in enumerate(palavras))


def ler_zips(pasta):
    """(cidade, linha do CSV) de todos os zips."""
    zips = sorted(Path(pasta).glob("*.zip"))
    if not zips:
        sys.exit(f"nenhum zip do CNEFE em {pasta}")
    for arq in zips:
        cidade = titulo(arq.stem.split("_", 1)[1].replace("_", " "))
        with zipfile.ZipFile(arq) as z, z.open(z.namelist()[0]) as f:
            for linha in csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"), delimiter=";"):
                yield cidade, linha


def interpretar(linha):
    """(nome da rua, número, lat, lon, bairro) ou None se não serve para a busca."""
    num = linha["NUM_ENDERECO"]
    if not num.isdigit() or int(num) == 0 or linha["NV_GEO_COORD"] not in NIVEIS_BONS:
        return None
    try:
        lat, lon = float(linha["LATITUDE"]), float(linha["LONGITUDE"])
    except ValueError:
        return None
    if not (AREA[0] <= lat <= AREA[2] and AREA[1] <= lon <= AREA[3]):
        return None
    nome = " ".join(linha[c] for c in ("NOM_TIPO_SEGLOGR", "NOM_TITULO_SEGLOGR", "NOM_SEGLOGR") if linha[c])
    return nome, int(num), lat, lon, linha["DSC_LOCALIDADE"]


def separar_ruas(pontos):
    """Separa ruas de mesmo nome: pontos em células vizinhas de ~400 m são a mesma rua."""
    celulas = defaultdict(list)
    for p in pontos:
        celulas[(int(p[1] // CELULA_GRAUS), int(p[2] // CELULA_GRAUS))].append(p)
    ruas, vistas = [], set()
    for inicio in celulas:
        if inicio in vistas:
            continue
        vistas.add(inicio)
        pilha, rua = [inicio], []
        while pilha:
            a, b = pilha.pop()
            rua.extend(celulas[(a, b)])
            for viz in ((a + i, b + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if viz in celulas and viz not in vistas:
                    vistas.add(viz)
                    pilha.append(viz)
        ruas.append(rua)
    return ruas


def compactar(pontos):
    """[número, lat, lon, ...] em diferenças do anterior: deixa o arquivo bem menor."""
    por_numero = defaultdict(list)
    for num, lat, lon, _ in pontos:
        por_numero[num].append((lat, lon))
    saida, antes = [], (0, 0, 0)
    for num in sorted(por_numero):
        atual = (num, *(round(st.median(c) * ESCALA) for c in zip(*por_numero[num])))
        saida.extend(a - b for a, b in zip(atual, antes))
        antes = atual
    return saida


def numeros(rua):
    """Desfaz o compactar(): [(número, lat, lon)]."""
    out, atual = [], (0, 0, 0)
    for i in range(0, len(rua["p"]), 3):
        atual = tuple(a + d for a, d in zip(atual, rua["p"][i:i + 3]))
        out.append((atual[0], atual[1] / ESCALA, atual[2] / ESCALA))
    return out


def montar(linhas, nomes_osm):
    """Uma entrada por rua: n = nome, b = bairros, c = cidade, p = números compactados."""
    por_rua = defaultdict(list)
    for cidade, linha in linhas:
        lido = interpretar(linha)
        if lido:
            por_rua[(cidade, re.sub(r"\s+", " ", lido[0]))].append(lido[1:])
    out = []
    for (cidade, nome), pontos in por_rua.items():
        for rua in separar_ruas(pontos):
            bairros = [titulo(b) for b, _ in Counter(p[3] for p in rua if p[3]).most_common(MAX_BAIRROS)]
            out.append({"n": nomes_osm.get(chave(nome), titulo(nome)), "b": ", ".join(bairros), "c": cidade, "p": compactar(rua)})
    return out


def nomes_do_osm():
    vias = json.loads((GEO / "vias_todas.json").read_text())["elements"]
    return {chave(v["tags"]["name"]): v["tags"]["name"] for v in vias if v["tags"].get("name")}


def main():
    ruas = montar(ler_zips(GEO / "cnefe"), nomes_do_osm())
    SAIDA.write_text(json.dumps(ruas, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(ruas)} ruas e {sum(len(r['p']) for r in ruas) // 3} números em {SAIDA} ({SAIDA.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
