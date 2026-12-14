"""Testes da velocidade por rua e horário: trânsito conta, parada de passageiro não."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import geo_bh  # noqa: E402
import lentidao as l  # noqa: E402
import mapa_tremor_3d as m  # noqa: E402
from test_mapa_tremor_3d import X0, Y0, via  # noqa: E402

QUINTA_17H = int(datetime(2026, 12, 10, 17, 0, tzinfo=l.BH).timestamp() * 1000)


def malha(tipo="primary"):
    v = via([(0, 0), (500, 0)])
    return m.Malha([{**v, "tags": {**v["tags"], "highway": tipo}}])


def viagem(t0=QUINTA_17H, para_em=None, segundos=0, kmh=36.0):
    """Anda 500 m em linha reta, um ponto por segundo, com uma parada opcional."""
    pts, t, x = [], t0, 0.0
    while x <= 500:
        pts.append((t, *geo_bh.de_utm(X0 + x, Y0), kmh, 90, 5))
        if para_em is not None and x >= para_em:
            pts += [(t + 1000 * (i + 1), *geo_bh.de_utm(X0 + x, Y0), 0.0, 90, 5) for i in range(segundos)]
            t, para_em = t + 1000 * segundos, None
        t, x = t + 1000, x + kmh / 3.6
    return pts


def velocidades(pts, tipo="primary", periodo=0):
    return [r["periodos"][periodo][0] for r in l.agrupar(malha(tipo), l.trechos(pts)) if r["periodos"][periodo]]


def test_rua_livre_mostra_a_velocidade_do_carro():
    v = velocidades(viagem())
    assert len(v) >= 8 and all(abs(x - 36) < 3 for x in v)


def test_fila_na_avenida_conta_o_tempo_parado():
    assert min(velocidades(viagem(para_em=240, segundos=60))) < 10


def test_parada_em_rua_de_bairro_nao_aparece():
    assert min(velocidades(viagem(para_em=240, segundos=60), "residential")) > 25


def test_parada_de_mais_de_2_min_some_ate_na_avenida():
    assert min(velocidades(viagem(para_em=240, segundos=150))) > 25


def test_periodos():
    dia = lambda d, h: l.periodo(int(datetime(2026, 12, d, h, 30, tzinfo=l.BH).timestamp() * 1000))
    assert [dia(10, h) for h in (5, 6, 10, 16, 20, 23)] == ["noite", "manha", "tarde", "pico", "noite", "noite"]
    assert [dia(12, h) for h in (9, 17, 22)] == ["fds", "fds", "noite"]


def test_cada_passagem_conta_uma_vez_e_fica_no_seu_periodo():
    noite = int(datetime(2026, 12, 10, 22, 0, tzinfo=l.BH).timestamp() * 1000)
    linhas = l.agrupar(malha(), l.trechos(viagem()) + l.trechos(viagem(noite, kmh=54.0)))
    meio = linhas[4]["periodos"]
    nomes = [p for p, _ in l.PERIODOS]
    assert abs(meio[nomes.index("pico")][0] - 36) < 4 and abs(meio[nomes.index("noite")][0] - 54) < 5
    assert meio[0][1] == 1 and meio[nomes.index("pico")][1] == 0  # 2 passagens no total, 1 em cada período
    assert meio[nomes.index("manha")] is None


def test_buraco_no_gps_nao_vira_lentidao():
    pts = viagem()
    assert min(velocidades(pts[:20] + [(p[0] + 600_000, *p[1:]) for p in pts[25:]])) > 25


def linha(x, s=10, parado=0, faixa=2, metros=50):
    return [*geo_bh.de_utm(X0 + x, Y0), *geo_bh.de_utm(X0 + x + 50, Y0), metros, s, parado, faixa]


def lote(linhas, dia="2026-12-10", veiculo="carro", nome="a"):
    return {"lote": nome, "aparelho": "x", "dia": dia, "veiculo": veiculo, "trechos": linhas}


def test_voluntario_entra_no_periodo_que_mandou():
    r = l.agrupar(malha(), l.de_voluntarios([lote([linha(50 * i) for i in range(9)])]))
    nomes = [p for p, _ in l.PERIODOS]
    assert abs(r[3]["periodos"][nomes.index("pico")][0] - 18) < 1
    fds = l.agrupar(malha(), l.de_voluntarios([lote([linha(50 * i) for i in range(9)], dia="2026-12-12")]))
    assert fds[3]["periodos"][nomes.index("pico")] is None and fds[3]["periodos"][nomes.index("fds")]


def test_voluntario_com_lixo_ou_de_moto_fica_de_fora():
    lixo = [linha(0, s=0), linha(0, faixa=9), linha(0, s=300, parado=200), linha(0, s=10, parado=20), linha(0, s=0.5), [1, 2], "x", linha(0, metros=float("nan"))]
    assert l.de_voluntarios([lote(lixo)]) == []
    assert l.de_voluntarios([lote([linha(0)], veiculo="moto"), lote([linha(0)], dia="ontem")]) == []


def test_publico_respeita_area_privada_e_nao_leva_hora():
    ma, ts = malha(), l.trechos(viagem())
    livre = l.montar_publico(ma, ts, [{"x": 0, "y": 0, "raio": 10}])
    assert len(livre["ruas"]) >= 8 and str(QUINTA_17H)[:7] not in str(livre)
    assert l.montar_publico(ma, ts, [{"x": X0 + 250, "y": Y0, "raio": 1000}])["ruas"] == []


def a_pe(t0, metros, x0=0):
    n = int(metros / 1.4)
    return [(t0 + 1000 * i, *geo_bh.de_utm(X0 + x0 + 1.4 * i, Y0), 5.0, 90, 5) for i in range(n)]


def test_caminhada_nao_vira_rua_lenta():
    assert l.trechos(a_pe(QUINTA_17H, 450)) == []
    # estacionou e seguiu a pé: só sobra a parte de carro
    carro = viagem()
    misto = l.trechos(carro + a_pe(carro[-1][0] + 1000, 400))
    assert misto and all(s["metros"] / s["s"] * 3.6 > 25 for s in misto)


def test_engarrafamento_com_arrancadas_continua_contando():
    pts, t, x = viagem(), None, 500.0
    t = pts[-1][0]
    for ciclo in range(8):  # 8 min de anda-e-para: 40 s parado, 20 s a 18 km/h
        for i in range(60):
            t += 1000
            x += 5.0 if i >= 40 else 0
            pts.append((t, *geo_bh.de_utm(X0 + x, Y0), 18.0 if i >= 40 else 0.0, 90, 5))
    lentos = [s for s in l.trechos(pts) if s["metros"] / s["s"] * 3.6 < 10]
    assert len(lentos) == 8  # um por ciclo: os 50 m que pegaram a parada
