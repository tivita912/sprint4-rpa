"""Motor de regras (Sprint 3, Pilar 2): limiares R1 a R7, mensagens e isolamento de falhas por regra."""

import pytest

from rpa import normalizers as nz
from rpa.detector_anomalias import Desvio, ResultadoDeteccao
from rpa.motor_regras import ALERTA, CRITICO, INFO, MotorRegras, severidade_maxima
from tests.test_normalizacao import PLACA_MOTOR_001

ATIVO = {"tag": "MOTOR-001", **nz.normalizar_placa(PLACA_MOTOR_001)}
# contexto tecnico do MOTOR-001 gerado pelo enriquecimento (Classe F, ISO 10816 classe I)
CTX = {"temp_limite_classe_c": 155.0, "isolamento_letra": "F", "iso10816_classe": "I",
       "vib_zona_b_max": 1.8, "vib_zona_c_max": 4.5}
NORMAL = {"tensao": 220.0, "corrente": 12.4, "temperatura": 68.0, "rotacao": 1735, "vibracao": 1.1}
SEM_DESVIO = ResultadoDeteccao(tag="MOTOR-001")
motor = MotorRegras()


def _sev(**leitura):
    ocs = motor.avaliar({**NORMAL, **leitura}, ATIVO, CTX, SEM_DESVIO)
    return severidade_maxima(ocs), ocs


def test_leitura_normal_nao_gera_ocorrencia():
    sev, ocs = _sev()
    assert sev is None and ocs == []


@pytest.mark.parametrize("temp, esperado", [(92.9, None), (93.0, ALERTA), (111.5, ALERTA), (111.7, CRITICO)])
def test_r1_temperatura_x_classe_de_isolamento(temp, esperado):
    assert _sev(temperatura=temp)[0] == esperado


@pytest.mark.parametrize("vib, esperado", [(1.8, None), (1.81, ALERTA), (4.5, ALERTA), (4.51, CRITICO)])
def test_r2_vibracao_x_zonas_iso10816(vib, esperado):
    assert _sev(vibracao=vib)[0] == esperado


@pytest.mark.parametrize("i, esperado", [(15.1, None), (15.2, ALERTA), (17.2, ALERTA), (17.3, CRITICO)])
def test_r3_corrente_x_nominal_da_placa(i, esperado):
    assert _sev(corrente=i)[0] == esperado


@pytest.mark.parametrize("v, esperado", [(209.1, None), (208.9, ALERTA), (231.1, ALERTA), (197.9, CRITICO)])
def test_r4_tensao_x_nominal(v, esperado):
    assert _sev(tensao=v)[0] == esperado


@pytest.mark.parametrize("n, esperado", [(1679, None), (1678, ALERTA), (1626, CRITICO)])
def test_r5_rotacao_x_nominal(n, esperado):
    assert _sev(rotacao=n)[0] == esperado


def test_r1_mensagem_corrigida_na_sprint4():
    _, ocs = _sev(temperatura=111.9)
    msg = ocs[0].mensagem
    # antes: "acima do limite da classe F (155 °C; ... crítico >= 112 °C)" para 111,9 °C
    assert "acima do limite" not in msg
    assert "limiar crítico" in msg and "crítico >= 111.6 °C" in msg


def test_r3_calcula_carga_estimada():
    _, ocs = _sev(corrente=15.2)
    assert "carga estimada 112 %" in ocs[0].mensagem


def test_acoes_sugeridas_incluem_guia_de_troubleshooting():
    m = MotorRegras()
    m.guia = {"vibracao": [{"categoria": "vibracao", "sintoma": "s", "causa": "Bearing wear", "acao": "Replace bearing"}]}
    ocs = m.avaliar({**NORMAL, "vibracao": 3.0}, ATIVO, CTX, SEM_DESVIO)
    assert any("[guia: Bearing wear] Replace bearing" in a for a in ocs[0].acoes)


def test_r6_desvio_do_modelo_vira_alerta_quando_nao_ha_regra_fisica():
    det = ResultadoDeteccao(tag="MOTOR-001", desvios=[Desvio("temperatura", 75.0, 67.98, 1.51, 4.65, "acima")])
    ocs = motor.avaliar({**NORMAL, "temperatura": 75.0}, ATIVO, CTX, det)
    assert [(o.regra_id, o.origem, o.severidade) for o in ocs] == [("R6", "ml", ALERTA)]


def test_r6_nao_duplica_grandeza_ja_coberta_por_regra_fisica():
    det = ResultadoDeteccao(tag="MOTOR-001", desvios=[Desvio("temperatura", 95.0, 67.98, 1.51, 17.9, "acima")])
    ocs = motor.avaliar({**NORMAL, "temperatura": 95.0}, ATIVO, CTX, det)
    assert [o.regra_id for o in ocs] == ["R1"]


def test_r7_padrao_multivariado_e_apenas_informativo():
    det = ResultadoDeteccao(tag="MOTOR-001", anomalia_multivariada=True, score_isolation=-0.01)
    ocs = motor.avaliar(dict(NORMAL), ATIVO, CTX, det)
    assert [(o.regra_id, o.severidade) for o in ocs] == [("R7", INFO)]
    assert severidade_maxima(ocs) is None          # INFO nao muda o status


def test_contexto_ausente_usa_valores_padrao():
    ocs = motor.avaliar({**NORMAL, "temperatura": 112.0}, ATIVO, {}, SEM_DESVIO)
    assert ocs[0].severidade == CRITICO and "F (padrão)" in ocs[0].mensagem


def test_falha_em_uma_regra_nao_bloqueia_as_outras():
    ativo_quebrado = dict(ATIVO, corrente_nom="treze")          # dado corrompido no cadastro
    ocs = motor.avaliar({**NORMAL, "vibracao": 5.0}, ativo_quebrado, CTX, SEM_DESVIO)
    assert [o.regra_id for o in ocs] == ["R2"]                  # R3 falha e e registrada; R2 segue
