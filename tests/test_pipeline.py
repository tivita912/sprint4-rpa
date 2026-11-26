"""
Teste ponta a ponta: o pipeline completo (scraping offline -> cadastro/baseline/treino ->
enriquecimento -> 60 rodadas simuladas -> bot) reproduz os numeros da execucao de
evidencia da Sprint 3, e o bot resiste a entradas ruins.
"""

import csv
import json
import sqlite3


def test_pipeline_termina_sem_erro(pipeline):
    assert pipeline["codigo_saida"] == 0


def test_cinco_fontes_coletadas(pipeline):
    coletas = pipeline["coletas"]
    assert len(coletas) == 5 and all(c["status"] == "ok" for c in coletas)
    assert sum(c["registros"] for c in coletas) == 230


def test_medicoes_baseline_mais_bot(pipeline):
    # 864 de baseline (288 x 3, 42 invalidas) + 180 do bot (2 invalidas)
    assert pipeline["medicoes"]["n"] == 864 + 180
    assert pipeline["medicoes"]["v"] == (864 - 42) + 178


def test_baseline_treinado_para_os_tres_motores(pipeline):
    tags = {b["tag"] for b in pipeline["baselines"]}
    assert tags == {"MOTOR-001", "MOTOR-002", "MOTOR-003"}
    assert all(b["n"] == 274 for b in pipeline["baselines"])


def test_eventos_iguais_a_sprint3(pipeline):
    assert pipeline["eventos_sev"] == {"ALERTA": 17, "CRITICO": 4, "INFO": 7}
    assert pipeline["eventos_origem"] == {"ml": 15, "regra": 11, "sistema": 2}


def test_transicoes_de_status(pipeline):
    t = [(x["tag"], x["status_anterior"], x["status_novo"]) for x in pipeline["transicoes"]]
    assert t == [("MOTOR-002", "NORMAL", "ALERTA"), ("MOTOR-001", "NORMAL", "ALERTA"),
                 ("MOTOR-003", "NORMAL", "ALERTA"), ("MOTOR-003", "ALERTA", "NORMAL"),
                 ("MOTOR-001", "ALERTA", "CRITICO"), ("MOTOR-002", "ALERTA", "CRITICO")]


def test_status_final(pipeline):
    assert {a["tag"]: a["status"] for a in pipeline["ativos"]} == \
        {"MOTOR-001": "CRITICO", "MOTOR-002": "CRITICO", "MOTOR-003": "NORMAL"}


def test_interface_recebe_o_estado(pipeline):
    js = pipeline["dados_js"]
    assert js.startswith("window.DADOS = ")
    dados = json.loads(js[len("window.DADOS = "):].rstrip(";"))
    assert [a["tag"] for a in dados["ativos"]] == ["MOTOR-001", "MOTOR-002", "MOTOR-003"]
    assert {a["tag"]: a["status"] for a in dados["ativos"]}["MOTOR-001"] == "CRITICO"
    assert len(dados["eventos"]) == 28


def test_cadastro_idempotente(pipeline):
    from rpa import database as db
    from rpa import seed_base
    with db.conectar() as conn:
        seed_base.cadastrar_ativos(conn)                 # reprocessa as tres placas
        n = conn.execute("SELECT COUNT(*) FROM ativos").fetchone()[0]
    assert n == 3                                        # upsert por TAG, sem duplicar (Sprint 2)


def test_bot_resiste_a_linha_malformada_e_tag_desconhecida(pipeline):
    from rpa.config import CSV_SENSORES
    from rpa.rpa_ocorrencias import BotOcorrencias
    with open(CSV_SENSORES, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["2026-11-26T12:00:00", "MOTOR-001", "abc", "12.4", "68", "1735", "1.1"])   # malformada
        w.writerow(["2026-11-26T12:00:00", "MOTOR-999", "220", "12.4", "68", "1735", "1.1"])   # TAG inexistente
        w.writerow(["2026-11-26T12:00:00", "MOTOR-003", "219", "7.9", "62", "1745", "1.2"])    # normal
    resumo = BotOcorrencias(exportar=False).ciclo()
    assert resumo["erros"] == 0
    assert resumo["lidos"] == 2 and resumo["validos"] == 1     # TAG desconhecida e ignorada
    con = sqlite3.connect(pipeline["db_path"])
    obs = con.execute("SELECT observacao FROM medicoes ORDER BY id DESC LIMIT 2").fetchall()
    con.close()
    assert any(o[0] and o[0].startswith("Erro ao converter") for o in obs)
