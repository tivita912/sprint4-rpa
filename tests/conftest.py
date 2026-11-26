"""
Configuracao compartilhada dos testes automatizados (Sprint 4).

As variaveis de ambiente precisam ser definidas ANTES de qualquer import de
rpa.config: assim banco, CSV, logs, saida do scraping e dados.js vao para uma
pasta temporaria, e os testes nao alteram data/, logs/ nem as evidencias
versionadas em scraping/saida/. Os snapshots HTML de scraping/cache_html/ sao
apenas lidos (modo offline).
"""

import os
import sqlite3
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="forzy_testes_"))
os.environ["FORZY_DATA_DIR"] = str(_TMP / "data")
os.environ["FORZY_LOG_DIR"] = str(_TMP / "logs")
os.environ["FORZY_SCRAPING_SAIDA"] = str(_TMP / "scraping_saida")
os.environ["FORZY_INTERFACE_DADOS"] = str(_TMP / "interface" / "dados.js")


@pytest.fixture(scope="session")
def pasta_tmp() -> Path:
    return _TMP


@pytest.fixture(scope="session")
def pipeline(pasta_tmp):
    """Roda o pipeline completo uma vez (offline) e devolve um retrato do banco logo depois."""
    import executar_pipeline
    from rpa.config import DB_PATH, INTERFACE_DADOS

    codigo = executar_pipeline.main(["--reset", "--offline"])
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    q = lambda sql: [dict(r) for r in con.execute(sql).fetchall()]
    retrato = {
        "codigo_saida": codigo,
        "ativos": q("SELECT tag, status FROM ativos ORDER BY tag"),
        "medicoes": q("SELECT COUNT(*) n, SUM(valido) v FROM medicoes")[0],
        "eventos_sev": {r["severidade"]: r["n"] for r in q("SELECT severidade, COUNT(*) n FROM eventos GROUP BY severidade")},
        "eventos_origem": {r["origem"]: r["n"] for r in q("SELECT origem, COUNT(*) n FROM eventos GROUP BY origem")},
        "transicoes": q("SELECT tag, status_anterior, status_novo, motivo FROM status_historico ORDER BY id"),
        "coletas": q("SELECT fonte_id, status, origem, registros FROM scraping_coletas ORDER BY id"),
        "contexto": q("SELECT a.tag, c.chave, c.valor FROM contexto_tecnico c JOIN ativos a ON a.id=c.ativo_id"),
        "baselines": q("SELECT a.tag, b.grandeza, b.media, b.n FROM baselines b JOIN ativos a ON a.id=b.ativo_id"),
        "dados_js": INTERFACE_DADOS.read_text(encoding="utf-8") if INTERFACE_DADOS.exists() else "",
        "db_path": DB_PATH,
    }
    con.close()
    return retrato
