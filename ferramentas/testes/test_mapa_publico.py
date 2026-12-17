"""Testes da versão pública do mapa: o que é privado não pode chegar no site.

Rodar: pytest ferramentas/testes
"""
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mapa_publico as pub  # noqa: E402
import mapa_tremor_3d as m  # noqa: E402
from test_mapa_tremor_3d import MIN, X0, Y0, trecho, via  # noqa: E402

LONGE = [{"x": X0 + 90_000, "y": Y0, "raio": 1000}]


def rua_longa():
    return m.Malha([via([(0, 0), (400, 0)])])


def ida(x, t=0, **extra):
    return trecho(x, 0, x + 50, 0, t=t, **extra)


def test_pedaco_que_encosta_na_area_privada_some():
    zona = [{"x": X0, "y": Y0, "raio": 120}]
    d = pub.montar_publico(rua_longa(), [ida(x) for x in range(0, 400, 50)], zona)
    # pedaços começam em 0, 50, 100 (dentro) e 150 em diante (fora)
    assert len(d["ruas"]) == 5


def test_area_privada_no_meio_do_pedaco_tambem_apaga():
    assert pub.toca_zona([(X0, Y0), (X0 + 50, Y0)], [{"x": X0 + 25, "y": Y0, "raio": 5}])


def test_buraco_na_area_privada_some():
    ts = [ida(0, defeito="buraco_isolado"), ida(350, defeito="buraco_isolado")]
    assert len(pub.montar_publico(rua_longa(), ts, LONGE)["buracos"]) == 2
    assert len(pub.montar_publico(rua_longa(), ts, [{"x": X0, "y": Y0, "raio": 100}])["buracos"]) == 1


def test_numero_de_passagens_vira_faixa():
    d = pub.montar_publico(rua_longa(), [ida(0, t=i * 60 * MIN) for i in range(9)], LONGE)
    assert d["ruas"][0][pub.CAMPOS_RUA.index("conf")] == 2
    assert 9 not in d["ruas"][0][:-1]


def test_ordem_do_arquivo_nao_revela_o_trajeto():
    ida_e_volta = [ida(x, t=i * MIN) for i, x in enumerate((300, 0, 200, 100))]
    ao_contrario = [ida(x, t=i * MIN) for i, x in enumerate((100, 200, 0, 300))]
    assert pub.montar_publico(rua_longa(), ida_e_volta, LONGE) == pub.montar_publico(rua_longa(), ao_contrario, LONGE)


def test_saida_nao_tem_horario():
    t = 1797091200000
    texto = json.dumps(pub.montar_publico(rua_longa(), [ida(0, t=t, defeito="buraco_isolado")], LONGE))
    assert "17970" not in texto


def test_sem_zona_configurada_nao_gera(tmp_path):
    with pytest.raises(SystemExit):
        pub.ler_zonas(tmp_path / "nao-existe.json")
    vazio = tmp_path / "z.json"
    vazio.write_text("[]")
    with pytest.raises(SystemExit):
        pub.ler_zonas(vazio)


def test_centro_da_zona_fica_deslocado_mas_cobre_o_lugar_com_folga():
    for _ in range(200):
        z = pub.zona_deslocada(X0, Y0, 1000)
        d = math.dist((z["x"], z["y"]), (X0, Y0))
        assert 299 <= d <= 601  # o centro é arredondado para metro inteiro


def test_pagina_de_baixar_traz_todos_os_termos_do_app_e_escapa_html():
    termos = [{"titulo": "Coleta", "itens": ["GPS <b>", "Dia"]}, {"titulo": "Fim", "itens": ["Tchau"]}]
    html = pub.pagina_baixar("<!--VERSAO-->|<!--TAMANHO-->|<!--TERMOS-->", termos, "1.1", 6_684_895)
    assert html.startswith("1.1|6,7|")
    assert "GPS &lt;b&gt;" in html and "<b>" not in html
    assert html.count("<li>") == 3 and html.count("<h3>") == 2


def test_pagina_leva_as_analises_dentro():
    pagina = pub.pagina_mapa()
    assert "raiz.Analises = api" in pagina and "<!-- analises.js -->" not in pagina
