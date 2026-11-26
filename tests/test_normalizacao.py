"""Validacao das leituras (Sprint 1) e normalizacao da placa do motor (Sprint 2)."""

import pytest

from rpa import normalizers as nz

PLACA_MOTOR_001 = {
    "fabricante": "weg", "modelo": "W22 IR3 Premium", "num_serie": "108.420.057-1",
    "potencia": "5 cv / 3,7 kW", "tensao": "220/380 V", "corrente": "13,8 A",
    "rotacao": "1.730 rpm", "frequencia": "60 Hz", "fp": "0,82", "rendimento": "87,5 %",
    "isolamento": "Classe F", "protecao": "IP55",
}


@pytest.mark.parametrize("grandeza, valor, valido", [
    ("tensao", 200.0, True), ("tensao", 250.0, True), ("tensao", 199.9, False), ("tensao", 9999.99, False),
    ("corrente", 0.0, True), ("corrente", 20.1, False),
    ("temperatura", -10.0, True), ("temperatura", -50.0, False), ("temperatura", 120.1, False),
    ("rotacao", 3600, True), ("rotacao", 3601, False),
    ("vibracao", 20.0, True), ("vibracao", 99.99, False),
])
def test_ranges_da_sprint1(grandeza, valor, valido):
    ok, obs = nz.validar_leitura(grandeza, valor)
    assert ok is valido
    assert (obs is None) is valido


def test_registro_invalido_e_marcado_e_nao_descartado():
    reg = nz.validar_registro({"timestamp": "2026-11-26T10:00:00", "tag": "MOTOR-001", "tensao": "9999.99",
                               "corrente": "12.4", "temperatura": "68", "rotacao": "1735", "vibracao": "1.1"})
    assert reg["valido"] is False
    assert reg["observacao"] == "tensao fora do range: 9999.99"   # mesmo texto da Sprint 1
    assert reg["tensao"] == 9999.99


def test_registro_malformado_nao_levanta_excecao():
    reg = nz.validar_registro({"tag": "MOTOR-001", "tensao": "abc", "corrente": "1", "temperatura": "1",
                               "rotacao": "1", "vibracao": "1"})
    assert reg["valido"] is False
    assert reg["observacao"].startswith("Erro ao converter valores")


def test_normalizacao_da_placa_motor_001():
    p = nz.normalizar_placa(PLACA_MOTOR_001)
    assert p["fabricante"] == "WEG"
    assert p["num_serie"] == "1084200571"
    assert p["potencia_kw"] == 3.7 and p["potencia_cv"] == 5.0
    assert p["tensao_nominal"] == 220.0          # tensao dupla 220/380 V: adota a de operacao
    assert p["corrente_nom"] == 13.8             # virgula decimal
    assert p["rotacao_nom"] == 1730              # separador de milhar pt-BR
    assert p["frequencia"] == 60
    assert p["fator_potencia"] == 0.82
    assert p["rendimento"] == 0.875              # percentual vira fracao
    assert p["grau_protecao"] == "IP55"


def test_potencia_so_em_cv_e_convertida():
    assert nz.potencia_kw("4 cv") == round(4 * 0.7355, 2)


def test_classe_de_isolamento():
    assert nz.classe_isolamento("Classe F") == "F"
    assert nz.classe_isolamento("ISOL. H") == "H"
    assert nz.classe_isolamento("") is None
