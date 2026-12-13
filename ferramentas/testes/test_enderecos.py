"""Testes da base de endereços (IBGE/CNEFE) usada na busca do mapa 3D."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import enderecos as e  # noqa: E402


def linha(num="100", lat="-19.93", lon="-43.97", nome="SILVA LOBO", tipo="AVENIDA", titulo="", bairro="GRAJAU", nivel="1"):
    return {"NOM_TIPO_SEGLOGR": tipo, "NOM_TITULO_SEGLOGR": titulo, "NOM_SEGLOGR": nome, "NUM_ENDERECO": num,
            "DSC_LOCALIDADE": bairro, "LATITUDE": lat, "LONGITUDE": lon, "NV_GEO_COORD": nivel}


def test_apartamentos_do_mesmo_numero_viram_um_ponto():
    ruas = e.montar([("Belo Horizonte", linha()) for _ in range(5)], {})
    assert len(ruas) == 1
    assert e.numeros(ruas[0]) == [(100, -19.93, -43.97)]


def test_ruas_de_mesmo_nome_distantes_ficam_separadas():
    ruas = e.montar([("Belo Horizonte", linha()), ("Belo Horizonte", linha(lat="-19.80", bairro="VENDA NOVA"))], {})
    assert sorted(r["b"] for r in ruas) == ["Grajau", "Venda Nova"]


def test_avenida_longa_continua_uma_so():
    linhas = [("Belo Horizonte", linha(num=str(i * 100 + 1), lat=f"{-19.93 - i * 0.001:.4f}")) for i in range(20)]
    assert len(e.montar(linhas, {})) == 1


def test_sem_numero_coordenada_ruim_ou_fora_da_area_fica_de_fora():
    ruins = [linha(num="0"), linha(num=""), linha(nivel="6"), linha(lat=""), linha(lat="-21.0")]
    assert e.montar([("Belo Horizonte", l) for l in ruins], {}) == []


def test_usa_o_nome_com_acento_do_openstreetmap():
    ruas = e.montar([("Belo Horizonte", linha(tipo="RUA", nome="JOSE RODRIGUES"))], {e.chave("Rua José Rodrigues"): "Rua José Rodrigues"})
    assert ruas[0]["n"] == "Rua José Rodrigues"
