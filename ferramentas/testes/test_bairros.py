"""Testes do arquivo de bairros. Rodar: pytest ferramentas/testes"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bairros  # noqa: E402
import geo_bh  # noqa: E402

X, Y = 610_000, 7_797_000
QUADRADO = [[X, Y], [X + 500, Y + 1], [X + 1000, Y], [X + 1000, Y + 1000], [X, Y + 1000], [X, Y]]


def test_simplifica_sem_perder_os_cantos():
    anel = bairros.simplificar([tuple(p) for p in QUADRADO])
    assert anel == [tuple(p) for i, p in enumerate(QUADRADO) if i != 1]


def test_ivs_e_a_classe_com_mais_moradores_e_ignora_nao_avaliado():
    setores = [(X + 10, Y + 10, "Baixo", 300), (X + 20, Y + 20, "Médio", 100), (X + 30, Y + 30, "Não Avaliado", 900), (X + 5000, Y, "Elevado", 999)]
    assert bairros.ivs_do_bairro([QUADRADO], setores) == ["Baixo", 75]
    assert bairros.ivs_do_bairro([QUADRADO], []) is None


def test_resumo_sai_em_lon_lat_e_populacao_zero_vira_vazio():
    f = {"properties": {"BAIRRO": "Teste", "POPULACAO": 0}, "geometry": {"type": "MultiPolygon", "coordinates": [[QUADRADO]]}}
    [(nome, pop, ivs, [anel])] = bairros.resumir({"features": [f]}, [])
    lat, lon = geo_bh.de_utm(X, Y)
    assert (nome, pop, ivs) == ("Teste", None, None)
    assert anel[:2] == [round(lon, 5), round(lat, 5)] and len(anel) == 10
