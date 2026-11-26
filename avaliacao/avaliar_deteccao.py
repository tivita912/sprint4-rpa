"""
Avaliacao do ciclo de deteccao (Sprint 4).

A Sprint 3 mostrou o comportamento do bot em uma unica execucao de demonstracao.
Este script mede o mesmo bot em dois cenarios e grava os numeros em
docs/evidencias/avaliacao_deteccao.json:

  A) operacao normal: N rodadas sem degradacao e sem falha de sensor. Toda
     ocorrencia ALERTA/CRITICO aqui e um falso alarme.
  B) degradacao: os tres cenarios do simulador (ventilacao obstruida, rolamento,
     afundamento de tensao) com 5 sementes diferentes. Mede se o status final
     esperado foi atingido e quanto tempo o modelo (origem ml) avisou antes da
     primeira regra fisica (origem regra).

Roda numa pasta temporaria (variaveis FORZY_*), entao nao altera data/ nem logs/.

Uso:
    python avaliacao/avaliar_deteccao.py
    python avaliacao/avaliar_deteccao.py --rodadas-normais 300
"""

import argparse
import json
import os
import random
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAIDA = ROOT / "docs" / "evidencias" / "avaliacao_deteccao.json"

_tmp = Path(tempfile.mkdtemp(prefix="forzy_avaliacao_"))
for var, sub in (("FORZY_DATA_DIR", "data"), ("FORZY_LOG_DIR", "logs"),
                 ("FORZY_SCRAPING_SAIDA", "scraping_saida"), ("FORZY_INTERFACE_DADOS", "interface/dados.js")):
    os.environ.setdefault(var, str(_tmp / sub))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa import database as db, seed_base, simulador_ocorrencias as sim   # noqa: E402
from rpa.config import configurar_logging                                 # noqa: E402
from rpa.rpa_ocorrencias import BotOcorrencias                            # noqa: E402
from scraping import enriquecimento                                       # noqa: E402
from scraping.scraper import RoboScraping                                 # noqa: E402

log = configurar_logging("avaliacao", "avaliacao.log")
ESPERADO_FINAL = {"MOTOR-001": "CRITICO", "MOTOR-002": "CRITICO", "MOTOR-003": "NORMAL"}
SEMENTES = [7, 11, 23, 42, 99]


def preparar_base():
    """Zera a execucao, recria o baseline/modelo e o contexto tecnico."""
    seed_base.executar(reset=True)
    enriquecimento.executar()


def contar(conn) -> dict:
    sev = {r[0]: r[1] for r in conn.execute("SELECT severidade, COUNT(*) FROM eventos GROUP BY severidade")}
    org = {r[0]: r[1] for r in conn.execute(
        "SELECT origem || ':' || severidade, COUNT(*) FROM eventos GROUP BY origem, severidade")}
    trans = conn.execute("SELECT COUNT(*) FROM status_historico").fetchone()[0]
    return {"eventos_por_severidade": sev, "eventos_por_origem_severidade": org, "mudancas_de_status": trans}


def cenario_normal(rodadas: int, semente: int = 2026) -> dict:
    preparar_base()
    rng = random.Random(semente)
    sim.garantir_csv()
    inicio = datetime.now() - timedelta(seconds=5 * rodadas)
    linhas = []
    for r in range(rodadas):
        ts = (inicio + timedelta(seconds=5 * r)).isoformat(timespec="seconds")
        for tag, perfil in seed_base.PERFIS.items():
            linhas.append({"timestamp": ts, "tag": tag, **seed_base.leitura_normal(perfil, rng)})
    sim.escrever(linhas)
    resumo = BotOcorrencias(exportar=False).ciclo()
    with db.conectar() as conn:
        c = contar(conn)
        leituras_com_alarme = conn.execute(
            "SELECT COUNT(DISTINCT medicao_id) FROM eventos WHERE severidade IN ('ALERTA','CRITICO')").fetchone()[0]
        por_regra = {r[0]: r[1] for r in conn.execute(
            "SELECT regra_id, COUNT(*) FROM eventos WHERE severidade IN ('ALERTA','CRITICO') GROUP BY regra_id")}
    falsos = c["eventos_por_severidade"].get("ALERTA", 0) + c["eventos_por_severidade"].get("CRITICO", 0)
    return {"rodadas": rodadas, "leituras": resumo["lidos"], **c,
            "falsos_alarmes_gravados": falsos, "falsos_alarmes_por_regra": por_regra,
            "leituras_com_falso_alarme": leituras_com_alarme,
            "taxa_leituras_com_falso_alarme_pct": round(100 * leituras_com_alarme / max(resumo["lidos"], 1), 2)}


def cenario_degradacao(semente: int, rodadas: int = 60) -> dict:
    preparar_base()
    sim.executar(rapido=rodadas, seed=semente)
    BotOcorrencias(exportar=False).ciclo()
    res = {"semente": semente}
    with db.conectar() as conn:
        res.update(contar(conn))
        final = {r["tag"]: r["status"] for r in conn.execute("SELECT tag, status FROM ativos")}
        res["status_final"] = final
        res["status_final_esperado_atingido"] = final == ESPERADO_FINAL
        antecedencia = {}
        for tag in ESPERADO_FINAL:
            def primeiro(origem):
                r = conn.execute("SELECT MIN(ts) FROM eventos WHERE tag=? AND origem=? AND severidade='ALERTA'",
                                 (tag, origem)).fetchone()[0]
                return datetime.fromisoformat(r) if r else None
            ml, regra = primeiro("ml"), primeiro("regra")
            antecedencia[tag] = (ml and regra) and int((regra - ml).total_seconds())
        res["antecedencia_ml_sobre_regra_s"] = antecedencia
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Avalia falso alarme e antecedência do detector")
    ap.add_argument("--rodadas-normais", type=int, default=300, help="rodadas do cenário normal (x3 motores)")
    args = ap.parse_args(argv)

    RoboScraping(offline=True).executar()
    normal = cenario_normal(args.rodadas_normais)
    degradacao = [cenario_degradacao(s) for s in SEMENTES]
    antecs = {tag: [d["antecedencia_ml_sobre_regra_s"][tag] for d in degradacao] for tag in ESPERADO_FINAL}
    resultado = {
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "cenario_normal": normal,
        "cenario_degradacao": degradacao,
        "resumo": {
            "execucoes_degradacao": len(degradacao),
            "status_final_esperado_atingido": sum(d["status_final_esperado_atingido"] for d in degradacao),
            "antecedencia_ml_s_por_motor": {t: {"min": min(v), "max": max(v), "media": round(sum(v) / len(v), 1)}
                                            for t, v in antecs.items() if all(x is not None for x in v)},
        },
    }
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info(f"Avaliação gravada em {SAIDA}")
    print(json.dumps(resultado["resumo"], ensure_ascii=False, indent=2))
    print(json.dumps({k: normal[k] for k in ("leituras", "falsos_alarmes_gravados", "falsos_alarmes_por_regra",
                                              "leituras_com_falso_alarme", "taxa_leituras_com_falso_alarme_pct",
                                              "mudancas_de_status")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
