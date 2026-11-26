"""Enriquecimento do contexto tecnico: placa (Sprint 2) x dados externos do scraping (Sprint 3)."""

from scraping import enriquecimento as enr


def _ctx(pipeline, tag):
    return {r["chave"]: r["valor"] for r in pipeline["contexto"] if r["tag"] == tag}


def test_quatorze_chaves_por_ativo(pipeline):
    for tag in ("MOTOR-001", "MOTOR-002", "MOTOR-003"):
        assert len(_ctx(pipeline, tag)) == 14


def test_contexto_do_motor_001(pipeline):
    c = _ctx(pipeline, "MOTOR-001")
    assert c["isolamento_letra"] == "F"
    assert float(c["temp_limite_classe_c"]) == 155.0
    assert c["polos"] == "4"
    assert float(c["ie3_rendimento_min_pct"]) == 89.5
    assert c["atende_ie3"] == "nao"                 # placa 87,5 % < mínimo IE3 89,5 %
    assert c["iso10816_classe"] == "I"
    assert (float(c["vib_zona_a_max"]), float(c["vib_zona_b_max"]), float(c["vib_zona_c_max"])) == (0.71, 1.8, 4.5)
    assert c["ip_solidos"].startswith("5") and c["ip_liquidos"].startswith("5")


def test_derivacoes_isoladas():
    assert enr.calcular_polos(1730, 60) == 4
    assert enr.calcular_polos(3530, 60) == 2
    assert enr.classe_iso10816(3.7) == "I"
    assert enr.classe_iso10816(30) == "II"
