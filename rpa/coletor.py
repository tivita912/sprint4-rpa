"""
Leitura incremental do CSV de sensores (herdado da Sprint 1).

Le data/sensor_raw.csv a partir da ultima linha processada, guardada em
data/checkpoint.txt. Se o bot reiniciar, continua de onde parou.
"""

import csv
import logging

from rpa.config import CHECKPOINT, CSV_SENSORES

log = logging.getLogger("rpa_ocorrencias")


def ler_checkpoint() -> int:
    if not CHECKPOINT.exists():
        return 0
    conteudo = CHECKPOINT.read_text().strip()
    return int(conteudo) if conteudo else 0


def salvar_checkpoint(numero_linha: int):
    CHECKPOINT.write_text(str(numero_linha))


def zerar_checkpoint():
    salvar_checkpoint(0)


def coletar_novos_registros() -> list[dict]:
    if not CSV_SENSORES.exists():
        log.warning(f"Arquivo CSV não encontrado: {CSV_SENSORES}")
        return []

    ultima_linha = ler_checkpoint()
    novos = []
    # utf-8-sig remove o BOM se existir (comum em CSV editado no Windows)
    with open(CSV_SENSORES, "r", newline="", encoding="utf-8-sig") as f:
        leitor = csv.DictReader(f)
        for i, linha in enumerate(leitor, start=1):
            if i <= ultima_linha:
                continue
            novos.append(linha)

    if novos:
        salvar_checkpoint(ultima_linha + len(novos))
    log.info(f"{len(novos)} registros coletados do CSV")
    return novos
