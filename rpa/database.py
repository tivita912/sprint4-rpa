"""
Esquema e acesso ao banco do Digital Twin (data/monitor.db).

Continua o banco das sprints anteriores: `ativos` e `medicoes` vem da Sprint 1,
`plantas`, `areas`, `placa_extracoes` e `log_auditoria` da Sprint 2.

A Sprint 3 acrescenta, sem mexer no que ja existia:
  - colunas de status em `ativos` (migracao com ALTER TABLE, so se faltar)
  - scraping_coletas: historico das execucoes do robo de scraping
  - contexto_tecnico: dados externos cruzados com a placa de cada ativo
  - guia_troubleshooting: sintoma/causa/acao extraidos via scraping
  - baselines: media e desvio por sensor (modelo de baseline)
  - eventos: log historico dos alertas gerados
  - status_historico: cada mudanca de status do ativo, com o motivo
"""

import sqlite3
from contextlib import contextmanager

from rpa.config import DB_PATH

STATUS_NORMAL, STATUS_ALERTA, STATUS_CRITICO = "NORMAL", "ALERTA", "CRITICO"
STATUS_VALIDOS = (STATUS_NORMAL, STATUS_ALERTA, STATUS_CRITICO)

SCHEMA = """
CREATE TABLE IF NOT EXISTS plantas (
    id   TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    uf   TEXT
);

CREATE TABLE IF NOT EXISTS areas (
    id        TEXT PRIMARY KEY,
    planta_id TEXT NOT NULL REFERENCES plantas(id),
    nome      TEXT NOT NULL,
    sigla     TEXT
);

-- ativos (Sprint 1) com os campos de placa e area_id (Sprint 2); status entra por migracao (Sprint 3)
CREATE TABLE IF NOT EXISTS ativos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    tag            TEXT UNIQUE NOT NULL,
    nome           TEXT,
    tipo           TEXT,
    area_id        TEXT REFERENCES areas(id),
    fabricante     TEXT, modelo TEXT, num_serie TEXT,
    potencia_kw    REAL, potencia_cv REAL,
    tensao_nominal REAL, corrente_nom REAL, rotacao_nom INTEGER,
    frequencia     INTEGER, fator_potencia REAL, rendimento REAL,
    isolamento     TEXT, grau_protecao TEXT,
    origem_dados   TEXT DEFAULT 'ocr_placa',
    criado_em      TEXT DEFAULT (datetime('now')),
    atualizado_em  TEXT DEFAULT (datetime('now'))
);

-- medicoes (Sprint 1, mantida igual)
CREATE TABLE IF NOT EXISTS medicoes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ativo_id      INTEGER NOT NULL REFERENCES ativos(id),
    tag           TEXT NOT NULL,
    ts            TEXT NOT NULL,
    tensao        REAL, corrente REAL, temperatura REAL,
    rotacao       INTEGER, vibracao REAL,
    valido        INTEGER DEFAULT 1,
    observacao    TEXT,
    processado_em TEXT
);
CREATE INDEX IF NOT EXISTS idx_medicoes_ativo_ts ON medicoes(ativo_id, ts);

-- Sprint 2
CREATE TABLE IF NOT EXISTS placa_extracoes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tag           TEXT NOT NULL,
    arquivo       TEXT, confianca REAL,
    dados_json    TEXT, status TEXT DEFAULT 'pendente',
    processado_em TEXT
);

CREATE TABLE IF NOT EXISTS log_auditoria (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT DEFAULT (datetime('now')),
    usuario     TEXT DEFAULT 'rpa',
    acao        TEXT NOT NULL,
    entidade    TEXT, entidade_id TEXT, detalhes TEXT
);

-- Sprint 3

-- uma linha por fonte a cada execucao do robo de scraping
CREATE TABLE IF NOT EXISTS scraping_coletas (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT DEFAULT (datetime('now')),
    fonte_id  TEXT NOT NULL,
    fonte     TEXT, url TEXT,
    origem    TEXT,                 -- 'web' (online) ou 'cache' (snapshot HTML)
    status    TEXT,                 -- 'ok' ou 'erro'
    registros INTEGER DEFAULT 0,
    arquivo   TEXT, erro TEXT
);

-- contexto tecnico do ativo = placa (Sprint 2) cruzada com os dados externos (scraping)
CREATE TABLE IF NOT EXISTS contexto_tecnico (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ativo_id    INTEGER NOT NULL REFERENCES ativos(id),
    chave       TEXT NOT NULL,
    valor       TEXT,
    unidade     TEXT,
    fonte_id    TEXT, url TEXT,
    coletado_em TEXT DEFAULT (datetime('now')),
    UNIQUE(ativo_id, chave)
);

-- guia de troubleshooting extraido via scraping (usado nas sugestoes de manutencao)
CREATE TABLE IF NOT EXISTS guia_troubleshooting (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    categoria TEXT NOT NULL,        -- vibracao | aquecimento | eletrico | rotor
    sintoma   TEXT, causa TEXT, acao TEXT,
    fonte_id  TEXT, url TEXT,
    UNIQUE(categoria, sintoma)
);

-- baseline de operacao normal por sensor
CREATE TABLE IF NOT EXISTS baselines (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ativo_id     INTEGER NOT NULL REFERENCES ativos(id),
    grandeza     TEXT NOT NULL,
    media        REAL, desvio REAL, minimo REAL, maximo REAL,
    n            INTEGER,
    calculado_em TEXT DEFAULT (datetime('now')),
    UNIQUE(ativo_id, grandeza)
);

-- log historico de eventos/alertas gerados pela automacao
CREATE TABLE IF NOT EXISTS eventos (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    ts               TEXT NOT NULL,                -- timestamp da leitura que gerou o evento
    ativo_id         INTEGER NOT NULL REFERENCES ativos(id),
    tag              TEXT NOT NULL,
    medicao_id       INTEGER REFERENCES medicoes(id),
    origem           TEXT NOT NULL,                -- 'regra' | 'ml' | 'sistema'
    regra_id         TEXT,
    tipo             TEXT NOT NULL,                -- ex.: temperatura_alta, vibracao_iso10816
    grandeza         TEXT, valor REAL,
    referencia       TEXT,                         -- limite ou baseline usado na decisao
    severidade       TEXT NOT NULL,                -- INFO | ALERTA | CRITICO
    mensagem         TEXT,
    acoes_sugeridas  TEXT,                         -- JSON com a lista de acoes
    status_resultante TEXT,
    criado_em        TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_eventos_ativo_ts ON eventos(ativo_id, ts);

-- toda mudanca de status do ativo
CREATE TABLE IF NOT EXISTS status_historico (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT DEFAULT (datetime('now')),
    ativo_id        INTEGER NOT NULL REFERENCES ativos(id),
    tag             TEXT NOT NULL,
    status_anterior TEXT, status_novo TEXT NOT NULL,
    motivo          TEXT,
    evento_id       INTEGER REFERENCES eventos(id)
);
"""

# colunas novas em ativos (Sprint 3). O ALTER TABLE so roda se a coluna ainda nao existir.
MIGRACOES_ATIVOS = [
    ("status", "TEXT DEFAULT 'NORMAL'"),
    ("status_motivo", "TEXT"),
    ("status_atualizado_em", "TEXT"),
    ("leituras_normais_seq", "INTEGER DEFAULT 0"),
]

PLANTA = ("PL-FORZY", "Planta Industrial Forzy", "SP")
AREAS = [
    ("BMB", "Bombeamento", "BMB"),
    ("ARC", "Ar Comprimido", "ARC"),
    ("VNT", "Ventilação", "VNT"),
]


@contextmanager
def conectar():
    """Conexao com commit automatico ao sair do bloco (rollback se der excecao)."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrar_ativos(conn):
    existentes = {r["name"] for r in conn.execute("PRAGMA table_info(ativos)").fetchall()}
    for coluna, definicao in MIGRACOES_ATIVOS:
        if coluna not in existentes:
            conn.execute(f"ALTER TABLE ativos ADD COLUMN {coluna} {definicao}")


def inicializar():
    """Cria o esquema, aplica as migracoes e cadastra planta e areas. Pode rodar varias vezes."""
    with conectar() as c:
        c.executescript(SCHEMA)
        _migrar_ativos(c)
        c.execute("INSERT OR IGNORE INTO plantas (id, nome, uf) VALUES (?,?,?)", PLANTA)
        for aid, nome, sigla in AREAS:
            c.execute("INSERT OR IGNORE INTO areas (id, planta_id, nome, sigla) VALUES (?,?,?,?)",
                      (aid, PLANTA[0], nome, sigla))


def registrar_auditoria(conn, acao, entidade, entidade_id, detalhes="", usuario="rpa"):
    conn.execute(
        "INSERT INTO log_auditoria (usuario, acao, entidade, entidade_id, detalhes) VALUES (?,?,?,?,?)",
        (usuario, acao, entidade, str(entidade_id), detalhes),
    )


def listar_ativos(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM ativos ORDER BY tag").fetchall()]


def buscar_ativo(conn, tag: str) -> dict | None:
    r = conn.execute("SELECT * FROM ativos WHERE tag=?", (tag,)).fetchone()
    return dict(r) if r else None


def contexto_do_ativo(conn, ativo_id: int) -> dict:
    """Contexto tecnico do ativo como dict {chave: valor}; valores numericos viram float."""
    ctx = {}
    for r in conn.execute("SELECT chave, valor, unidade FROM contexto_tecnico WHERE ativo_id=?",
                          (ativo_id,)).fetchall():
        v = r["valor"]
        try:
            v = float(v) if v is not None and v.replace(".", "", 1).replace("-", "", 1).isdigit() else v
        except AttributeError:
            pass
        ctx[r["chave"]] = v
    return ctx


if __name__ == "__main__":
    inicializar()
    print(f"Banco inicializado em {DB_PATH}")
