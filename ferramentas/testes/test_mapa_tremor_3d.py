"""Testes do mapa 3D: casar trecho com a rua, separar sentidos, contar passagens e confiança.

Rodar: pytest ferramentas/testes
"""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import geo_bh  # noqa: E402
import mapa_tremor_3d as m  # noqa: E402

X0, Y0 = 610000.0, 7795000.0  # ponto qualquer de BH em UTM
MIN = 60_000


def via(pontos, oneway=None, nome="Rua Teste", highway="residential", wid=1):
    """Via do OSM a partir de deslocamentos em metros."""
    geo = [geo_bh.de_utm(X0 + x, Y0 + y) for x, y in pontos]
    tags = {"highway": highway, "name": nome}
    if oneway:
        tags["oneway"] = oneway
    return {"id": wid, "tags": tags, "geometry": [{"lat": a, "lon": b} for a, b in geo]}


def trecho(x0, y0, x1, y1, t=0, rms=0.5, defeito=None):
    rumo = math.degrees(math.atan2(x1 - x0, y1 - y0)) % 360
    return {"t": t, "x0": X0 + x0, "y0": Y0 + y0, "x1": X0 + x1, "y1": Y0 + y1, "rumo": rumo,
            "rms_c": rms, "pico": 2.0, "kmh": 40.0, "defeito": defeito}


def test_divide_via_em_pedacos_de_50m():
    malha = m.Malha([via([(0, 0), (30, 0), (200, 0)])])
    assert len(malha.pedacos) == 4
    assert [round(m.comprimento(p["pts"])) for p in malha.pedacos] == [50, 50, 50, 50]


def test_trecho_cola_na_rua_paralela_a_ele_e_nao_na_transversal():
    malha = m.Malha([via([(0, 0), (50, 0)], nome="Certa"), via([(25, -50), (25, 50)], nome="Transversal", wid=2)])
    achados = malha.casar(trecho(0, 4, 50, 4))
    assert {malha.pedacos[i]["nome"] for i, _ in achados} == {"Certa"}


def test_trecho_longe_de_qualquer_rua_nao_casa():
    assert m.Malha([via([(0, 0), (50, 0)])]).casar(trecho(0, 40, 50, 40)) == {}


def test_mao_unica_so_aceita_o_sentido_dela():
    malha = m.Malha([via([(0, 0), (50, 0)], oneway="yes")])
    assert malha.casar(trecho(0, 0, 50, 0))
    assert malha.casar(trecho(50, 0, 0, 0)) == {}


def test_oneway_menos_um_inverte_a_mao():
    malha = m.Malha([via([(0, 0), (50, 0)], oneway="-1")])
    assert malha.casar(trecho(50, 0, 0, 0))
    assert malha.casar(trecho(0, 0, 50, 0)) == {}


def test_cada_sentido_e_um_trecho_separado():
    malha = m.Malha([via([(0, 0), (50, 0)])])
    r = m.agrupar(malha, [trecho(0, 0, 50, 0, rms=0.4), trecho(50, 0, 0, 0, t=60 * MIN, rms=0.9)])
    assert sorted((q["passagens"], q["rms"]) for q in r) == [(1, 0.4), (1, 0.9)]


def test_passagens_proximas_no_tempo_contam_uma_vez():
    malha = m.Malha([via([(0, 0), (50, 0)])])
    r = m.agrupar(malha, [trecho(0, 0, 50, 0, t=t * MIN) for t in (0, 5, 30)])
    assert r[0]["passagens"] == 2


def test_tremor_do_pedaco_e_a_mediana_das_passagens():
    malha = m.Malha([via([(0, 0), (50, 0)])])
    r = m.agrupar(malha, [trecho(0, 0, 50, 0, t=i * 60 * MIN, rms=v) for i, v in enumerate((0.4, 0.5, 2.0))])
    assert r[0]["rms"] == 0.5


def test_raspar_na_ponta_do_pedaco_nao_conta_como_passagem():
    malha = m.Malha([via([(0, 0), (100, 0)])])
    r = m.agrupar(malha, [trecho(0, 0, 55, 0)])
    assert len(r) == 1


@pytest.mark.parametrize("n,nivel", [(1, 0), (2, 1), (3, 1), (4, 2), (9, 2)])
def test_confianca_exige_4_passagens(n, nivel):
    assert m.confianca(n) == nivel


def test_situacao_so_confirma_ruim_com_4_passagens():
    assert m.situacao(0.9, 4) == "confirmado"
    assert m.situacao(0.9, 2) == "suspeito"
    assert m.situacao(0.9, 1) == "uma_leitura"
    assert m.situacao(0.5, 4) is None


def test_buraco_repetido_junta_num_ponto_com_contagem():
    malha = m.Malha([via([(0, 0), (50, 0)])])
    ts = [trecho(0, 0, 50, 0, t=0, defeito="buraco_isolado"), trecho(0, 0, 50, 0, t=60 * MIN, defeito="buraco_isolado"),
          trecho(0, 0, 50, 0, t=120 * MIN)]
    b = m.buracos(malha, ts)
    assert len(b) == 1
    assert (b[0]["vezes"], b[0]["passagens"]) == (2, 3)


def test_parede_fica_do_lado_direito_de_quem_dirige():
    # indo para leste, a direita é o sul (y menor)
    anel = m.parede([(0, 0), (50, 0)], afasta=5, largura=4)
    assert anel[0] == anel[-1]
    assert all(-7.01 <= y <= -2.99 for _, y in anel)


def test_altura_cresce_com_o_tremor_e_rua_lisa_fica_no_chao():
    assert m.altura(0.3) < m.altura(0.6) < m.altura(1.2)
    assert m.altura(0.2) == m.altura(0.3)


def test_json_embutido_nao_fecha_a_tag_script():
    assert "</script>" not in m.json_seguro({"nome": "</script><b>"})
