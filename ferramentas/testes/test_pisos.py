"""Testes do tipo de piso: só marca calçamento quando a linha da prefeitura é a da própria rua.

Rodar: pytest ferramentas/testes
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mapa_publico as pub  # noqa: E402
import pisos  # noqa: E402
from test_mapa_publico import LONGE, ida, rua_longa  # noqa: E402
from test_mapa_tremor_3d import X0, Y0  # noqa: E402

RUA = [(X0, Y0), (X0 + 50, Y0)]


def linha(calcamento, *pts):
    return [calcamento, [c for x, y in pts for c in (X0 + x, Y0 + y)]]


def test_marca_a_rua_de_calcamento_mesmo_desenhada_ao_contrario():
    assert pisos.Pisos([linha(1, (0, 3), (50, 3))]).calcamento(RUA)
    assert pisos.Pisos([linha(1, (50, 3), (0, 3))]).calcamento(RUA)


def test_transversal_de_calcamento_nao_conta():
    assert not pisos.Pisos([linha(1, (25, -40), (25, 40)), linha(0, (0, 8), (50, 8))]).calcamento(RUA)


def test_vale_a_linha_mais_perto_e_longe_nao_conta():
    assert not pisos.Pisos([linha(1, (0, 9), (50, 9)), linha(0, (0, 2), (50, 2))]).calcamento(RUA)
    assert not pisos.Pisos([linha(1, (0, 30), (50, 30))]).calcamento(RUA)
    assert not pisos.Pisos([]).calcamento(RUA)


def test_converte_o_arquivo_da_prefeitura():
    def item(tipo, coords):
        return {"properties": {"TP_PAV": tipo}, "geometry": {"type": "MultiLineString", "coordinates": coords}}
    bruto = {"features": [item("Calçamento", [[[1.4, 2.6], [3, 4]]]), item("Asfalto", [[[5, 6], [7, 8]]]),
                          item(None, [[[1, 1], [2, 2]]]), {"properties": {"TP_PAV": "Asfalto"}, "geometry": None}]}
    assert pisos.resumir(bruto) == [[1, [1, 3, 3, 4]], [0, [5, 6, 7, 8]]]


def test_site_recebe_a_marca_no_fim_de_cada_rua():
    i = pub.CAMPOS_RUA.index("calcamento")
    com = pub.montar_publico(rua_longa(), [ida(0)], LONGE, pisos.Pisos([linha(1, (0, 0), (400, 0))]))
    assert [r[i] for r in com["ruas"]] == [1]
    assert [r[i] for r in pub.montar_publico(rua_longa(), [ida(0)], LONGE)["ruas"]] == [0]
