"""
Exporta o estado do Digital Twin pra interface.

Le data/monitor.db e gera interface-web/dados.js (window.DADOS = {...}), o
mesmo mecanismo da Sprint 2: a interface abre direto no navegador, sem
servidor, e recarrega o arquivo sozinha de tempos em tempos. O bot de
ocorrencias chama essa exportacao no fim de cada ciclo, e e assim que o status
muda na tela sem ninguem mexer.

Por ativo: cadastro + placa, contexto tecnico (scraping), baseline, status
atual e motivo, ultimas leituras, eventos recentes e acoes sugeridas. Geral:
log de eventos, historico de status e coletas de scraping.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa import database as db
from rpa.config import INTERFACE_DADOS, relativo
from rpa.status_ativo import ROTULOS

# posicao relativa de cada motor na planta esquematica (so pro desenho)
XY = {"MOTOR-001": [0.22, 0.55], "MOTOR-002": [0.55, 0.35], "MOTOR-003": [0.80, 0.65]}
N_LEITURAS, N_EVENTOS_ATIVO, N_EVENTOS_GLOBAL, N_STATUS = 80, 15, 80, 40


def _rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def montar(conn) -> dict:
    planta = dict(conn.execute("SELECT id, nome, uf FROM plantas LIMIT 1").fetchone() or {})
    areas = _rows(conn, "SELECT id, nome, sigla FROM areas")
    ativos = []
    for a in db.listar_ativos(conn):
        ctx = db.contexto_do_ativo(conn, a["id"])
        baseline = {r["grandeza"]: {"media": round(r["media"], 2), "desvio": round(r["desvio"], 3)}
                    for r in conn.execute("SELECT grandeza, media, desvio FROM baselines WHERE ativo_id=?", (a["id"],))}
        leituras = _rows(conn, "SELECT id, ts, tensao, corrente, temperatura, rotacao, vibracao, valido, observacao "
                               "FROM medicoes WHERE ativo_id=? ORDER BY id DESC LIMIT ?", (a["id"], N_LEITURAS))[::-1]
        eventos = _rows(conn, "SELECT id, ts, origem, regra_id, tipo, grandeza, valor, referencia, severidade, "
                              "mensagem, acoes_sugeridas, status_resultante FROM eventos WHERE ativo_id=? "
                              "ORDER BY id DESC LIMIT ?", (a["id"], N_EVENTOS_ATIVO))
        for e in eventos:
            e["acoes_sugeridas"] = json.loads(e["acoes_sugeridas"] or "[]")

        # acoes sugeridas = as do evento mais severo desde que o ativo entrou no status atual
        sugestoes, evento_ref = [], None
        if a.get("status") in ("ALERTA", "CRITICO"):
            desde = conn.execute("SELECT ts FROM status_historico WHERE ativo_id=? AND status_novo=? "
                                 "ORDER BY id DESC LIMIT 1", (a["id"], a["status"])).fetchone()
            desde = desde["ts"] if desde else "0000"
            candidatos = [e for e in eventos if e["severidade"] in ("ALERTA", "CRITICO") and e["ts"] >= desde]
            if candidatos:
                evento_ref = max(candidatos, key=lambda e: ({"ALERTA": 1, "CRITICO": 2}[e["severidade"]], e["id"]))
                sugestoes = evento_ref["acoes_sugeridas"]

        ativos.append({
            "id": a["id"], "tag": a["tag"], "nome": a["nome"], "tipo": a["tipo"], "areaId": a["area_id"],
            "xy": XY.get(a["tag"], [0.5, 0.5]),
            "status": a.get("status") or "NORMAL", "statusRotulo": ROTULOS.get(a.get("status") or "NORMAL"),
            "statusMotivo": a.get("status_motivo"), "statusAtualizadoEm": a.get("status_atualizado_em"),
            "placa": {k: a.get(k) for k in ("fabricante", "modelo", "num_serie", "potencia_kw", "potencia_cv",
                                            "tensao_nominal", "corrente_nom", "rotacao_nom", "frequencia",
                                            "fator_potencia", "rendimento", "isolamento", "grau_protecao")},
            "contexto": ctx, "baseline": baseline,
            "ultima": leituras[-1] if leituras else None, "leituras": leituras,
            "eventos": eventos, "sugestoes": sugestoes,
            "eventoReferencia": {k: evento_ref[k] for k in ("id", "ts", "tipo", "severidade", "mensagem")} if evento_ref else None,
        })

    eventos_globais = _rows(conn, "SELECT id, ts, tag, origem, regra_id, tipo, grandeza, valor, referencia, severidade, "
                                  "mensagem, status_resultante FROM eventos ORDER BY id DESC LIMIT ?", (N_EVENTOS_GLOBAL,))
    historico = _rows(conn, "SELECT ts, tag, status_anterior, status_novo, motivo FROM status_historico "
                            "ORDER BY id DESC LIMIT ?", (N_STATUS,))
    scraping = _rows(conn, "SELECT fonte_id, fonte, url, origem, status, registros, ts FROM scraping_coletas "
                           "WHERE id IN (SELECT MAX(id) FROM scraping_coletas GROUP BY fonte_id) ORDER BY fonte_id")
    contagem = {s: sum(1 for a in ativos if a["status"] == s) for s in ("NORMAL", "ALERTA", "CRITICO")}
    total_eventos = {r["severidade"]: r["n"] for r in
                     conn.execute("SELECT severidade, COUNT(*) AS n FROM eventos GROUP BY severidade")}
    return {
        "geradoEm": datetime.now().isoformat(timespec="seconds"),
        "planta": planta, "areas": areas, "ativos": ativos,
        "eventos": eventos_globais, "statusHistorico": historico, "scraping": scraping,
        "resumo": {"porStatus": contagem, "eventosPorSeveridade": total_eventos,
                   "totalMedicoes": conn.execute("SELECT COUNT(*) AS n FROM medicoes").fetchone()["n"]},
    }


def exportar(conn=None) -> Path:
    if conn is None:
        with db.conectar() as c:
            dados = montar(c)
    else:
        dados = montar(conn)
    INTERFACE_DADOS.parent.mkdir(parents=True, exist_ok=True)
    tmp = INTERFACE_DADOS.with_suffix(".js.tmp")
    tmp.write_text("window.DADOS = " + json.dumps(dados, ensure_ascii=False) + ";", encoding="utf-8")
    tmp.replace(INTERFACE_DADOS)                      # escreve num temporario e troca, pra interface nao ler pela metade
    return INTERFACE_DADOS


if __name__ == "__main__":
    from rpa.config import configurar_logging
    log = configurar_logging("rpa_ocorrencias")
    try:
        caminho = exportar()
        log.info(f"Estado exportado -> {relativo(caminho)}")
    except Exception as e:
        log.error(f"Exportação falhou: {e}")
        sys.exit(1)
