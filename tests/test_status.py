"""Maquina de estados do ativo: subida imediata e descida com histerese de 3 leituras."""

from rpa.motor_regras import ALERTA, CRITICO, INFO, Ocorrencia
from rpa.status_ativo import LEITURAS_PARA_NORMALIZAR, decidir_status


def oc(sev):
    return Ocorrencia("RX", "regra", "teste", sev, f"ocorrencia {sev}")


def test_subida_e_imediata():
    assert decidir_status("NORMAL", 0, [oc(ALERTA)])[0] == "ALERTA"
    assert decidir_status("NORMAL", 0, [oc(CRITICO)])[0] == "CRITICO"
    assert decidir_status("ALERTA", 0, [oc(CRITICO)])[0] == "CRITICO"


def test_info_nao_altera_status():
    assert decidir_status("NORMAL", 0, [oc(INFO)])[0] == "NORMAL"


def test_descida_so_depois_de_tres_leituras_consecutivas():
    status, seq = "CRITICO", 0
    historico = []
    for _ in range(LEITURAS_PARA_NORMALIZAR):
        status, seq, _motivo = decidir_status(status, seq, [])
        historico.append(status)
    assert historico == ["CRITICO", "CRITICO", "NORMAL"]


def test_leitura_ruim_no_meio_zera_a_contagem():
    status, seq, _ = decidir_status("ALERTA", 0, [])
    status, seq, _ = decidir_status(status, seq, [])
    assert (status, seq) == ("ALERTA", 2)
    status, seq, _ = decidir_status(status, seq, [oc(ALERTA)])
    assert (status, seq) == ("ALERTA", 0)


def test_status_desconhecido_e_tratado_como_normal():
    assert decidir_status(None, 0, [])[0] == "NORMAL"
