"""
Maquina de estados do status de saude do ativo (Sprint 3).

Estados: NORMAL -> ALERTA -> CRITICO (na interface aparece como "Critico / Manutencao").

  - subida e imediata: uma leitura com ocorrencia ALERTA/CRITICO ja muda o status;
  - descida tem histerese: so volta pra um nivel mais baixo depois de
    LEITURAS_PARA_NORMALIZAR leituras seguidas naquele nivel, pra nao ficar
    piscando com uma leitura boa no meio de uma falha.

Toda mudanca vai pra status_historico (com motivo e evento que causou), pra
ativos.status e pra trilha de auditoria da Sprint 2.
"""

import logging
from datetime import datetime

from rpa import database as db
from rpa.motor_regras import ORDEM_SEVERIDADE, Ocorrencia, severidade_maxima

log = logging.getLogger("rpa_ocorrencias")

LEITURAS_PARA_NORMALIZAR = 3
ORDEM_STATUS = {db.STATUS_NORMAL: 0, db.STATUS_ALERTA: 1, db.STATUS_CRITICO: 2}
ROTULOS = {db.STATUS_NORMAL: "Operação Normal", db.STATUS_ALERTA: "Alerta",
           db.STATUS_CRITICO: "Crítico / Manutenção"}


def decidir_status(status_atual: str, seq_normais: int, ocorrencias: list[Ocorrencia]) -> tuple[str, int, str]:
    """Devolve (novo_status, nova_sequencia, motivo)."""
    status_atual = status_atual if status_atual in ORDEM_STATUS else db.STATUS_NORMAL
    sev = severidade_maxima(ocorrencias)
    nivel_leitura = sev if sev else db.STATUS_NORMAL

    if ORDEM_STATUS[nivel_leitura] >= ORDEM_STATUS[status_atual]:
        motivo = "; ".join(o.mensagem for o in ocorrencias if o.severidade == sev) if sev else "leitura dentro do esperado"
        return nivel_leitura, 0, motivo

    # leitura em nivel mais baixo que o status atual: aplica a histerese
    seq = seq_normais + 1
    if seq >= LEITURAS_PARA_NORMALIZAR:
        return nivel_leitura, 0, (f"{seq} leituras consecutivas em nível "
                                  f"{ROTULOS[nivel_leitura]}, status rebaixado automaticamente")
    return status_atual, seq, f"aguardando normalização ({seq}/{LEITURAS_PARA_NORMALIZAR})"


def aplicar_status(conn, ativo: dict, novo_status: str, seq: int, motivo: str, ts: str,
                   evento_id: int | None = None) -> bool:
    """Grava o status; devolve True se mudou de estado."""
    atual = ativo.get("status") or db.STATUS_NORMAL
    mudou = novo_status != atual
    conn.execute("UPDATE ativos SET leituras_normais_seq=? WHERE id=?", (seq, ativo["id"]))
    if mudou:
        agora = datetime.now().isoformat(timespec="seconds")
        conn.execute("UPDATE ativos SET status=?, status_motivo=?, status_atualizado_em=? WHERE id=?",
                     (novo_status, motivo[:500], agora, ativo["id"]))
        conn.execute("INSERT INTO status_historico (ts, ativo_id, tag, status_anterior, status_novo, motivo, evento_id) "
                     "VALUES (?,?,?,?,?,?,?)", (ts, ativo["id"], ativo["tag"], atual, novo_status, motivo[:500], evento_id))
        db.registrar_auditoria(conn, "status.alterado", "ativos", ativo["id"],
                               f"{atual} -> {novo_status}: {motivo[:200]}", usuario="rpa_ocorrencias")
        log.warning(f"{ativo['tag']}: status {atual} -> {novo_status} ({ROTULOS[novo_status]})")
    ativo["status"], ativo["leituras_normais_seq"] = novo_status, seq
    return mudou
