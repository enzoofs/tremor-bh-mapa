"""Testes da entrada dos voluntários no mapa: validar, calibrar e separar passagens.

Rodar: pytest ferramentas/testes
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import geo_bh  # noqa: E402
import mapa_tremor_3d as m  # noqa: E402
import voluntarios as v  # noqa: E402
from test_mapa_tremor_3d import X0, Y0, trecho, via  # noqa: E402

N = 40  # pedaços em comum, acima do mínimo


def malha():
    return m.Malha([via([(0, 0), (50 * N, 0)])])


def linha(x, rms=0.5, kmh=40, metros=50, pico=2.0):
    a, b = geo_bh.de_utm(X0 + x, Y0), geo_bh.de_utm(X0 + x + 50, Y0)
    return [*a, *b, metros, kmh, rms, rms * 2, pico]


def lote(linhas, aparelho="a", nome="l1"):
    return {"lote": nome, "aparelho": aparelho, "trechos": linhas}


def meus():
    return [trecho(50 * i, 0, 50 * i + 50, 0, rms=0.4 + 0.01 * i) for i in range(N)]


def test_celular_que_treme_o_dobro_e_corrigido():
    dele = lote([linha(50 * i, rms=2 * (0.4 + 0.01 * i)) for i in range(N)])
    r = v.juntar(malha(), meus(), [dele], expoente=0)
    assert r["aceitos"] == 1
    assert abs(r["trechos"][10]["rms_c"] - 0.5) < 0.02


def malha_dupla():
    """Duas ruas longas e separadas: a minha (y=0) e uma onde nunca passei (y=1000)."""
    return m.Malha([via([(0, 0), (50 * 120, 0)]), via([(0, 1000), (50 * 120, 1000)], nome="Longe", wid=2)])


def longe(x, **k):
    a, b = geo_bh.de_utm(X0 + x, Y0 + 1000), geo_bh.de_utm(X0 + x + 50, Y0 + 1000)
    return [*a, *b, *linha(0, **k)[4:]]


def test_rua_onde_nunca_passei_entra_no_mapa():
    dele = lote([longe(50 * i, rms=0.9) for i in range(110)])
    r = v.juntar(malha_dupla(), meus(), [dele], expoente=0)
    assert (r["aceitos"], r["esperando"]) == (1, 0)
    # sem rua em comum: o meio do celular dele vira o meio do meu
    assert abs(r["trechos"][0]["rms_c"] - 0.595) < 0.02


def test_quem_cruzou_com_voluntario_calibrado_usa_ele_como_ponte():
    ponte = lote([linha(50 * i, rms=2 * (0.4 + 0.01 * i)) for i in range(N)] + [longe(50 * i, rms=1.0) for i in range(N)], "b", "l1")
    novo = lote([longe(50 * i, rms=0.8) for i in range(N)], "c", "l2")  # nunca cruzou comigo
    r = v.juntar(malha_dupla(), meus(), [ponte, novo], expoente=0)
    assert r["aceitos"] == 2
    assert all(abs(s["rms_c"] - 0.5) < 0.03 for s in r["trechos"] if s["y0"] > Y0 + 500)


def test_aparelho_com_muito_pouco_dado_espera_juntar_mais():
    r = v.juntar(malha_dupla(), meus(), [lote([longe(50 * i) for i in range(10)])], expoente=0)
    assert (r["aceitos"], r["esperando"]) == (0, 1)


def test_medicao_que_nao_acompanha_a_minha_e_recusada():
    # nada a ver com a rua: alterna muito baixo e muito alto
    dele = lote([linha(50 * i, rms=0.1 if i % 2 else 3.0) for i in range(N)])
    assert v.juntar(malha(), meus(), [dele], expoente=0)["aceitos"] == 0


def test_lotes_diferentes_contam_como_passagens_diferentes():
    ls = [lote([linha(50 * i, rms=0.4 + 0.01 * i) for i in range(N)], nome=f"l{k}") for k in range(3)]
    r = v.juntar(malha(), meus(), ls, expoente=0)
    assert {q["passagens"] for q in m.agrupar(malha(), r["trechos"])} == {3}


def test_lixo_e_descartado():
    ruins = [linha(0, rms=99), linha(0, kmh=400), linha(0, metros=5000), [1, 2, 3], ["x"] * 9, None,
             [0, 0, 0, 0, 50, 40, 0.5, 1, 2], linha(0, rms=float("nan")), linha(0, rms=True)]
    assert v.validar(ruins) == []
    assert len(v.validar([linha(0)])) == 1
    assert v.validar("texto") == []


def test_moto_fica_guardada_fora_do_mapa():
    linhas = [linha(50 * i, rms=2 * (0.4 + 0.01 * i)) for i in range(N)]
    r = v.juntar(malha(), meus(), [{**lote(linhas), "veiculo": "moto"}], expoente=0)
    assert (r["trechos"], r["aceitos"], r["motos"]) == ([], 0, 1)


def test_mesma_pessoa_de_carro_e_de_moto_so_entra_de_carro():
    linhas = [linha(50 * i, rms=2 * (0.4 + 0.01 * i)) for i in range(N)]
    moto = [linha(50 * i, rms=5) for i in range(N)]
    r = v.juntar(malha(), meus(), [{**lote(linhas), "veiculo": "carro"}, {**lote(moto, nome="l2"), "veiculo": "moto"}], expoente=0)
    assert len(r["trechos"]) == N
    assert abs(r["trechos"][10]["rms_c"] - 0.5) < 0.02


def test_sem_resposta_conta_como_carro_e_tremer_3x_mais_e_aceito():
    dele = lote([linha(50 * i, rms=3 * (0.4 + 0.01 * i), pico=9) for i in range(N)])
    r = v.juntar(malha(), meus(), [{**dele, "veiculo": None}], expoente=0)
    assert (r["aceitos"], r["motos"]) == (1, 0)
