"""
Prepara a base pra Sprint 3.

  1. cadastra os tres motores a partir dos JSON de placa em rpa/placas/ (mesmo
     formato e mesmo upsert da Sprint 2);
  2. gera 24 h de historico de operacao normal em medicoes (Sprint 1), com as
     leituras invalidas injetadas a cada 20 pontos e a flag valido;
  3. treina o modelo de anomalias (baseline + IsolationForest) em cima desse
     historico, que passa a ser o comportamento esperado de cada motor.

Uso:
    python -m rpa.seed_base            # cadastra e gera historico se ainda nao tiver
    python -m rpa.seed_base --reset    # apaga medicoes/eventos/status e recomeca do zero
"""

import argparse
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa import database as db
from rpa import normalizers as nz
from rpa import detector_anomalias as det
from rpa.config import CHECKPOINT, CSV_SENSORES, PLACAS_DIR, configurar_logging

log = configurar_logging("rpa_ocorrencias")

# perfil de operacao normal de cada motor (dentro dos ranges da Sprint 1)
# corrente ~90 % da nominal da placa; vibracao na zona B da ISO 10816 (classe I)
PERFIS = {
    "MOTOR-001": dict(tensao=220.0, corrente=12.4, temperatura=68.0, rotacao=1735, vibracao=1.10),
    "MOTOR-002": dict(tensao=221.0, corrente=10.0, temperatura=64.0, rotacao=1740, vibracao=1.00),
    "MOTOR-003": dict(tensao=219.0, corrente=7.9,  temperatura=62.0, rotacao=1745, vibracao=1.20),
}
RUIDO = dict(tensao=1.5, corrente=0.35, temperatura=1.5, rotacao=3, vibracao=0.10)
N_PONTOS, PASSO_MIN = 288, 5                      # 24 h a cada 5 min
FALHAS_SENSOR = [("tensao", 9999.99), ("temperatura", -50.0), ("vibracao", 99.99)]


def leitura_normal(perfil: dict, rng: random.Random) -> dict:
    return {
        "tensao": round(rng.gauss(perfil["tensao"], RUIDO["tensao"]), 2),
        "corrente": round(rng.gauss(perfil["corrente"], RUIDO["corrente"]), 2),
        "temperatura": round(rng.gauss(perfil["temperatura"], RUIDO["temperatura"]), 1),
        "rotacao": int(round(rng.gauss(perfil["rotacao"], RUIDO["rotacao"]))),
        "vibracao": round(max(0.2, rng.gauss(perfil["vibracao"], RUIDO["vibracao"])), 2),
    }


# 1) cadastro
def cadastrar_ativos(conn) -> int:
    n = 0
    for arq in sorted(PLACAS_DIR.glob("*.json")):
        payload = json.loads(arq.read_text(encoding="utf-8"))
        tag = payload["tag"].strip().upper()
        p = nz.normalizar_placa(payload.get("placa", {}))
        existia = conn.execute("SELECT 1 FROM ativos WHERE tag=?", (tag,)).fetchone() is not None
        conn.execute(
            """
            INSERT INTO ativos
                (tag, nome, tipo, area_id, fabricante, modelo, num_serie, potencia_kw, potencia_cv,
                 tensao_nominal, corrente_nom, rotacao_nom, frequencia, fator_potencia, rendimento,
                 isolamento, grau_protecao, origem_dados, atualizado_em)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'ocr_placa', datetime('now'))
            ON CONFLICT(tag) DO UPDATE SET
                nome=excluded.nome, tipo=excluded.tipo, area_id=excluded.area_id,
                fabricante=excluded.fabricante, modelo=excluded.modelo, num_serie=excluded.num_serie,
                potencia_kw=excluded.potencia_kw, potencia_cv=excluded.potencia_cv,
                tensao_nominal=excluded.tensao_nominal, corrente_nom=excluded.corrente_nom,
                rotacao_nom=excluded.rotacao_nom, frequencia=excluded.frequencia,
                fator_potencia=excluded.fator_potencia, rendimento=excluded.rendimento,
                isolamento=excluded.isolamento, grau_protecao=excluded.grau_protecao,
                atualizado_em=datetime('now')
            """,
            (tag, payload.get("nome"), payload.get("tipo"), payload.get("area_id"),
             p["fabricante"], p["modelo"], p["num_serie"], p["potencia_kw"], p["potencia_cv"],
             p["tensao_nominal"], p["corrente_nom"], p["rotacao_nom"], p["frequencia"],
             p["fator_potencia"], p["rendimento"], p["isolamento"], p["grau_protecao"]))
        ativo_id = conn.execute("SELECT id FROM ativos WHERE tag=?", (tag,)).fetchone()["id"]
        if not existia:
            conn.execute(
                "INSERT INTO placa_extracoes (tag, arquivo, confianca, dados_json, status, processado_em) "
                "VALUES (?,?,?,?,'processado',?)",
                (tag, arq.name, payload.get("confianca"), json.dumps(payload.get("placa", {}), ensure_ascii=False),
                 datetime.now().isoformat(timespec="seconds")))
        db.registrar_auditoria(conn, "ativo.atualizado" if existia else "ativo.criado", "ativos", ativo_id,
                               f"TAG {tag} <- placa {arq.name}", usuario="seed_base")
        log.info(f"{tag}: ativo {'atualizado' if existia else 'criado'} e vinculado à área {payload.get('area_id')}")
        n += 1
    return n


# 2) historico
def gerar_historico(conn, seed: int = 42) -> tuple[int, int]:
    rng = random.Random(seed)
    total = invalidas = 0
    agora = datetime.now()
    for a in db.listar_ativos(conn):
        perfil = PERFIS.get(a["tag"])
        if not perfil:
            continue
        ja_tem = conn.execute("SELECT COUNT(*) AS n FROM medicoes WHERE ativo_id=?", (a["id"],)).fetchone()["n"]
        if ja_tem:
            log.info(f"{a['tag']}: já possui {ja_tem} medições, histórico mantido")
            continue
        for i in range(N_PONTOS):
            ts = (agora - timedelta(minutes=(N_PONTOS - i) * PASSO_MIN)).isoformat(timespec="seconds")
            leitura = leitura_normal(perfil, rng)
            if (i + 1) % 20 == 0:                                 # falha de sensor, igual a Sprint 1
                g, v = FALHAS_SENSOR[(i // 20) % len(FALHAS_SENSOR)]
                leitura[g] = v
            reg = nz.validar_registro(leitura)
            invalidas += 0 if reg["valido"] else 1
            conn.execute(
                "INSERT INTO medicoes (ativo_id, tag, ts, tensao, corrente, temperatura, rotacao, vibracao, "
                "valido, observacao, processado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (a["id"], a["tag"], ts, reg["tensao"], reg["corrente"], reg["temperatura"], reg["rotacao"],
                 reg["vibracao"], 1 if reg["valido"] else 0, reg["observacao"],
                 datetime.now().isoformat(timespec="seconds")))
            total += 1
        conn.execute("UPDATE ativos SET status='NORMAL', status_motivo='histórico de baseline gerado', "
                     "status_atualizado_em=?, leituras_normais_seq=0 WHERE id=?",
                     (datetime.now().isoformat(timespec="seconds"), a["id"]))
        log.info(f"{a['tag']}: {N_PONTOS} medições de baseline geradas (24 h)")
    return total, invalidas


def resetar(conn):
    # ordem respeita as chaves estrangeiras: status_historico -> eventos -> medicoes
    for tabela in ("status_historico", "eventos", "baselines", "contexto_tecnico", "medicoes"):
        conn.execute(f"DELETE FROM {tabela}")
    conn.execute("UPDATE ativos SET status='NORMAL', status_motivo=NULL, leituras_normais_seq=0")
    for arq in (CSV_SENSORES, CHECKPOINT):
        if arq.exists():
            arq.unlink()
    log.info("Base de execução zerada (medições, eventos, status, baselines, CSV e checkpoint)")


def executar(reset: bool = False) -> dict:
    db.inicializar()
    with db.conectar() as conn:
        if reset:
            resetar(conn)
        n_ativos = cadastrar_ativos(conn)
        total, invalidas = gerar_historico(conn)
    treino = det.treinar()
    resumo = {"ativos": n_ativos, "medicoes_geradas": total, "invalidas": invalidas, "modelos": treino}
    log.info(f"Seed concluído: {n_ativos} ativos, {total} medições ({invalidas} inválidas), "
             f"modelos treinados para {len(treino)} ativo(s)")
    return resumo


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Cadastro dos ativos + histórico de baseline + treino do modelo")
    ap.add_argument("--reset", action="store_true", help="apaga medições, eventos, status e CSV antes de gerar")
    args = ap.parse_args()
    try:
        executar(reset=args.reset)
    except Exception as e:
        log.error(f"Seed falhou: {e}")
        sys.exit(1)
