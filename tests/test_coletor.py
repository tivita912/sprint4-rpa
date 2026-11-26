"""Coleta incremental com checkpoint (Sprint 1): reinicio continua de onde parou, sem duplicar."""

import csv

from rpa import coletor
from rpa.config import CHECKPOINT, CSV_SENSORES

CAB = ["timestamp", "tag", "tensao", "corrente", "temperatura", "rotacao", "vibracao"]


def _escrever(linhas, modo="a"):
    CSV_SENSORES.parent.mkdir(parents=True, exist_ok=True)
    novo = modo == "w"
    with open(CSV_SENSORES, modo, newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(CAB)
        w.writerows(linhas)


def test_checkpoint_le_apenas_linhas_novas():
    backup_csv = CSV_SENSORES.read_bytes() if CSV_SENSORES.exists() else None
    backup_ck = CHECKPOINT.read_text() if CHECKPOINT.exists() else None
    try:
        _escrever([["2026-11-26T10:00:00", "MOTOR-001", 220, 12, 68, 1735, 1.1]] * 3, modo="w")
        coletor.zerar_checkpoint()
        assert len(coletor.coletar_novos_registros()) == 3
        assert coletor.ler_checkpoint() == 3
        assert coletor.coletar_novos_registros() == []          # nada novo: nao rele
        _escrever([["2026-11-26T10:00:05", "MOTOR-002", 221, 10, 64, 1740, 1.0]] * 2)
        novos = coletor.coletar_novos_registros()
        assert len(novos) == 2 and novos[0]["tag"] == "MOTOR-002"
        assert coletor.ler_checkpoint() == 5
    finally:
        if backup_csv is not None:
            CSV_SENSORES.write_bytes(backup_csv)
        elif CSV_SENSORES.exists():
            CSV_SENSORES.unlink()
        if backup_ck is not None:
            CHECKPOINT.write_text(backup_ck)
        elif CHECKPOINT.exists():
            CHECKPOINT.unlink()


def test_csv_ausente_devolve_lista_vazia():
    backup = CSV_SENSORES.read_bytes() if CSV_SENSORES.exists() else None
    try:
        if CSV_SENSORES.exists():
            CSV_SENSORES.unlink()
        assert coletor.coletar_novos_registros() == []          # avisa no log e segue, sem excecao
    finally:
        if backup is not None:
            CSV_SENSORES.write_bytes(backup)
