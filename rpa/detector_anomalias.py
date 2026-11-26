"""
Modelo de baseline e deteccao de desvios (Sprint 3, Pilar 2).

Duas camadas, as duas treinadas com o historico de operacao normal (medicoes
com valido=1):

  1. baseline estatistico: media e desvio-padrao de cada sensor por ativo,
     gravados na tabela baselines. Leitura com |z| >= Z_LIMITE e um desvio.
  2. IsolationForest (scikit-learn): aprende a combinacao das cinco grandezas
     e aponta leituras atipicas mesmo quando nenhuma grandeza sozinha passa
     do limite. Se o scikit-learn nao estiver instalado, fica so a camada 1.

O bot chama DetectorAnomalias.avaliar() a cada leitura e recebe um
ResultadoDeteccao, que o motor de regras cruza com o contexto tecnico.
"""

import logging
import pickle
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa import database as db
from rpa.config import MODELOS_DIR
from rpa.normalizers import GRANDEZAS

log = logging.getLogger("rpa_ocorrencias")

try:
    import numpy as np
    from sklearn.ensemble import IsolationForest
    SKLEARN_DISPONIVEL = True
except ImportError:
    SKLEARN_DISPONIVEL = False

Z_LIMITE = 3.0
MIN_AMOSTRAS = 30
CONTAMINACAO = 0.02


@dataclass
class Desvio:
    grandeza: str
    valor: float
    media: float
    desvio_padrao: float
    z: float
    direcao: str            # 'acima' ou 'abaixo'


@dataclass
class ResultadoDeteccao:
    tag: str
    desvios: list[Desvio] = field(default_factory=list)
    score_isolation: float | None = None
    anomalia_multivariada: bool = False
    baseline_disponivel: bool = True

    @property
    def anomalia(self) -> bool:
        return bool(self.desvios) or self.anomalia_multivariada


# treino
def _historico_valido(conn, ativo_id: int) -> list[dict]:
    cols = ", ".join(GRANDEZAS)
    return [dict(r) for r in conn.execute(
        f"SELECT {cols} FROM medicoes WHERE ativo_id=? AND valido=1 ORDER BY ts", (ativo_id,)).fetchall()]


def treinar(tags: list[str] | None = None) -> dict:
    """Recalcula os baselines e, se der, treina um IsolationForest por ativo."""
    MODELOS_DIR.mkdir(parents=True, exist_ok=True)
    resultado = {}
    with db.conectar() as conn:
        for a in db.listar_ativos(conn):
            if tags and a["tag"] not in tags:
                continue
            hist = _historico_valido(conn, a["id"])
            if len(hist) < MIN_AMOSTRAS:
                log.warning(f"{a['tag']}: apenas {len(hist)} amostras válidas, baseline não treinado")
                continue
            stats = {}
            for g in GRANDEZAS:
                serie = [float(h[g]) for h in hist if h[g] is not None]
                media = statistics.fmean(serie)
                desvio = statistics.pstdev(serie) if len(serie) > 1 else 0.0
                desvio = max(desvio, 1e-6)                   # evita divisao por zero
                stats[g] = dict(media=media, desvio=desvio, minimo=min(serie), maximo=max(serie), n=len(serie))
                conn.execute(
                    "INSERT INTO baselines (ativo_id, grandeza, media, desvio, minimo, maximo, n, calculado_em) "
                    "VALUES (?,?,?,?,?,?,?, datetime('now')) ON CONFLICT(ativo_id, grandeza) DO UPDATE SET "
                    "media=excluded.media, desvio=excluded.desvio, minimo=excluded.minimo, "
                    "maximo=excluded.maximo, n=excluded.n, calculado_em=excluded.calculado_em",
                    (a["id"], g, media, desvio, min(serie), max(serie), len(serie)))

            modelo_iforest = None
            if SKLEARN_DISPONIVEL:
                X = np.array([[(float(h[g]) - stats[g]["media"]) / stats[g]["desvio"] for g in GRANDEZAS]
                              for h in hist])
                modelo_iforest = IsolationForest(n_estimators=100, contamination=CONTAMINACAO,
                                                 random_state=42).fit(X)
                with open(MODELOS_DIR / f"iforest_{a['tag']}.pkl", "wb") as f:
                    pickle.dump({"modelo": modelo_iforest, "stats": stats, "grandezas": list(GRANDEZAS)}, f)

            db.registrar_auditoria(conn, "modelo.treinado", "ativos", a["id"],
                                   f"{len(hist)} amostras; IsolationForest={'sim' if modelo_iforest else 'nao'}",
                                   usuario="detector_anomalias")
            resultado[a["tag"]] = {"amostras": len(hist), "isolation_forest": modelo_iforest is not None,
                                   "baseline": {g: round(s["media"], 2) for g, s in stats.items()}}
            log.info(f"{a['tag']}: baseline treinado com {len(hist)} amostras "
                     f"(IsolationForest={'sim' if modelo_iforest else 'não disponível'})")
    return resultado


# inferencia
class DetectorAnomalias:
    def __init__(self, conn, z_limite: float = Z_LIMITE):
        self.z_limite = z_limite
        self.baselines: dict[str, dict[str, dict]] = {}
        self.modelos: dict[str, dict] = {}
        self._avisados: set[str] = set()
        self.carregar(conn)

    def carregar(self, conn):
        self.baselines.clear()
        for r in conn.execute("SELECT a.tag, b.grandeza, b.media, b.desvio FROM baselines b "
                              "JOIN ativos a ON a.id = b.ativo_id").fetchall():
            self.baselines.setdefault(r["tag"], {})[r["grandeza"]] = {"media": r["media"], "desvio": r["desvio"]}
        self.modelos.clear()
        if SKLEARN_DISPONIVEL and MODELOS_DIR.exists():
            for arq in MODELOS_DIR.glob("iforest_*.pkl"):
                try:
                    with open(arq, "rb") as f:
                        self.modelos[arq.stem.replace("iforest_", "")] = pickle.load(f)
                except Exception as e:
                    # modelo corrompido nao derruba o bot, segue so com o baseline
                    log.warning(f"modelo {arq.name} não carregado: {e}")

    def avaliar(self, tag: str, leitura: dict) -> ResultadoDeteccao:
        res = ResultadoDeteccao(tag=tag)
        base = self.baselines.get(tag)
        if not base:
            res.baseline_disponivel = False
            if tag not in self._avisados:
                log.warning(f"{tag}: sem baseline treinado, desvios estatísticos não avaliados")
                self._avisados.add(tag)
            return res

        for g in GRANDEZAS:
            v = leitura.get(g)
            if v is None or g not in base:
                continue
            z = (float(v) - base[g]["media"]) / base[g]["desvio"]
            if abs(z) >= self.z_limite:
                res.desvios.append(Desvio(g, float(v), base[g]["media"], base[g]["desvio"],
                                          round(z, 2), "acima" if z > 0 else "abaixo"))

        m = self.modelos.get(tag)
        if m is not None:
            try:
                x = np.array([[(float(leitura[g]) - m["stats"][g]["media"]) / m["stats"][g]["desvio"]
                               for g in m["grandezas"]]])
                res.score_isolation = round(float(m["modelo"].decision_function(x)[0]), 4)
                res.anomalia_multivariada = bool(m["modelo"].predict(x)[0] == -1)
            except Exception as e:
                log.warning(f"{tag}: IsolationForest falhou na inferência ({e}); usando só o baseline")
        return res


if __name__ == "__main__":
    from rpa.config import configurar_logging
    configurar_logging("rpa_ocorrencias")
    print(treinar())
