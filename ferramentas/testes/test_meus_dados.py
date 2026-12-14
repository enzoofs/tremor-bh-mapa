import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mapa_tremor_3d as m  # noqa: E402
import meus_dados  # noqa: E402

T = 1797166800000  # 13/12/2026 10:00 em BH
DIA = 24 * 3_600_000


def trecho(t, firme=1):
    return [t, t + 5000, -19.92, -43.94, -19.9204, -43.94, 50.0, 36.0, 250, 0.5, 0.9, 2.0, 1.0, firme]


def minuto(*trechos):
    return {"t": trechos[0][0], "dados": {"s": list(trechos)}}


def test_separa_por_dia_em_ordem_e_sem_repetir():
    dias = meus_dados.por_dia([minuto(trecho(T + DIA)), minuto(trecho(T + 9000), trecho(T)), minuto(trecho(T))])
    assert [len(v) for v in dias.values()] == [2, 1]
    assert [s[0] for s in next(iter(dias.values()))] == [T, T + 9000]


def test_ignora_linha_com_campos_faltando():
    assert meus_dados.por_dia([minuto(trecho(T)[:5])]) == {}


def test_arquivo_gravado_e_lido_pelo_mapa(tmp_path):
    meus_dados.gravar([minuto(trecho(T), trecho(T + 9000, firme=0))], tmp_path / "ruas")
    lidos = m.carregar(tmp_path / "ruas")
    assert [(s["t"], s["kmh"], s["rms"]) for s in lidos] == [(T, 36.0, 0.5)]  # o solto fica de fora


def test_banco_vazio_nao_apaga_o_que_ja_tinha(tmp_path):
    meus_dados.gravar([minuto(trecho(T))], tmp_path)
    with pytest.raises(SystemExit):
        meus_dados.gravar([], tmp_path)
    assert len(list(tmp_path.glob("*.csv"))) == 1
