"""
Caminhos e logging usados por todos os modulos.

Mesmas convencoes das sprints anteriores: banco em data/monitor.db, CSV dos
sensores em data/sensor_raw.csv com checkpoint em data/checkpoint.txt e log em
logs/execucao.log no formato "timestamp - nivel - mensagem".
"""

import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Sprint 4: os caminhos de saida podem ser trocados por variavel de ambiente. O padrao continua
# o mesmo das sprints anteriores; os testes automatizados usam uma pasta temporaria para nao
# sujar data/, logs/ nem as evidencias versionadas em scraping/saida/.
DATA_DIR = Path(os.environ.get("FORZY_DATA_DIR", ROOT / "data"))
LOG_DIR = Path(os.environ.get("FORZY_LOG_DIR", ROOT / "logs"))
DB_PATH = DATA_DIR / "monitor.db"

# entrada de telemetria (mesmo formato do simulador da Sprint 1)
CSV_SENSORES = DATA_DIR / "sensor_raw.csv"
CHECKPOINT = DATA_DIR / "checkpoint.txt"

# modelos treinados pelo detector de anomalias
MODELOS_DIR = DATA_DIR / "modelos"

# web scraping
SCRAPING_SAIDA = Path(os.environ.get("FORZY_SCRAPING_SAIDA", ROOT / "scraping" / "saida"))
SCRAPING_CACHE = ROOT / "scraping" / "cache_html"

# JSON da placa dos motores (mesmo formato da Sprint 2)
PLACAS_DIR = ROOT / "rpa" / "placas"

# arquivo que a interface le (gerado por rpa/exportar_estado.py)
INTERFACE_DADOS = Path(os.environ.get("FORZY_INTERFACE_DADOS", ROOT / "interface-web" / "dados.js"))

FORMATO_LOG = "%(asctime)s - %(levelname)s - %(message)s"


def relativo(caminho: Path) -> str:
    """Caminho relativo a raiz do projeto para os logs (ou absoluto, se estiver fora dela)."""
    try:
        return str(Path(caminho).resolve().relative_to(ROOT))
    except ValueError:
        return str(caminho)


def configurar_logging(nome: str, arquivo: str = "execucao.log") -> logging.Logger:
    """Logger com saida em logs/<arquivo> e no console, em UTF-8."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # o console do Windows pode estar em cp1252, entao forca UTF-8 pra nao quebrar os acentos
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    logger = logging.getLogger(nome)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(FORMATO_LOG, datefmt="%Y-%m-%d %H:%M:%S")

    fh = logging.FileHandler(LOG_DIR / arquivo, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    logger.propagate = False
    return logger
