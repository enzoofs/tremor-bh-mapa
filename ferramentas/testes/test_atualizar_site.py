import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import atualizar_site as robo  # noqa: E402
import geo_bh  # noqa: E402

LAT, LON = -19.92, -43.94
LONGE = [{"x": 0, "y": 0, "raio": 1000}]


def site(n, buracos=()):
    return {"ruas": [[0, 0.5, 1, 0, [LON, LAT, LON, LAT - 0.0004]]] * n, "buracos": list(buracos)}


def zona_em(lat, lon):
    x, y = geo_bh.para_utm(lat, lon)
    return [{"x": x, "y": y, "raio": 1000}]


def test_libera_mapa_que_cresceu():
    robo.conferir(site(110), site(100), LONGE)


def test_para_se_rua_ou_buraco_cair_em_area_privada():
    with pytest.raises(SystemExit, match="área privada"):
        robo.conferir(site(100), site(100), zona_em(LAT, LON))
    with pytest.raises(SystemExit, match="área privada"):
        robo.conferir(site(100, [[0, 9, 1, -43.99, -19.86]]), site(100), zona_em(-19.86, -43.99))


def test_para_se_o_mapa_encolher_muito():
    with pytest.raises(SystemExit, match="encolheu"):
        robo.conferir(site(80), site(100), LONGE)
    robo.conferir(site(95), site(100), LONGE)  # voluntário pode apagar os dados dele


def test_confere_tambem_a_lentidao():
    lento = {"ruas": [[0, 1, [LON, LAT, LON, LAT - 0.0004], [[12.0, 0]]]] * 100}
    robo.conferir(lento, None, LONGE)  # primeira vez: ainda não há nada no ar
    with pytest.raises(SystemExit, match="área privada"):
        robo.conferir(lento, None, zona_em(LAT, LON))
    with pytest.raises(SystemExit, match="encolheu"):
        robo.conferir({"ruas": lento["ruas"][:50]}, lento, LONGE)


def test_para_sem_area_privada_configurada():
    with pytest.raises(SystemExit, match="área privada"):
        robo.conferir(site(100), site(100), [])


def test_espera_a_vercel_trocar_a_versao():
    respostas = iter([{"v": 1}, {"v": 1}, {"v": 2}])
    pausas = []
    assert robo.esperar_no_ar({"dados.json": '{"v": 2}'}, ler=lambda nome: next(respostas), dormir=pausas.append)
    assert len(pausas) == 2


def test_desiste_se_a_versao_nova_nunca_aparece():
    pausas = []
    assert not robo.esperar_no_ar({"dados.json": '{"v": 2}'}, ler=lambda nome: {"v": 1}, dormir=pausas.append)
    assert len(pausas) == robo.TENTATIVAS - 1
