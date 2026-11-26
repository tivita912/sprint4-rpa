"""
Roda a solucao inteira com um comando so (Sprints 1 a 3 consolidadas na versao final).
Usado no video, no notebook do Colab, no Docker e nos testes automatizados (Sprint 4).

Etapas, na ordem em que uma alimenta a outra:
  1. scraping/scraper.py          -> coleta externa (JSON/CSV + snapshot HTML)
  2. rpa/seed_base.py             -> cadastro dos ativos, historico de baseline, treino do modelo
  3. scraping/enriquecimento.py   -> contexto tecnico por ativo (placa x dados externos)
  4. rpa/simulador_ocorrencias.py -> N rodadas de leituras com cenarios de degradacao
  5. rpa/rpa_ocorrencias.py       -> deteccao, regras, eventos, status e interface

Uso:
    python executar_pipeline.py                 # tudo, online, 60 rodadas simuladas
    python executar_pipeline.py --offline       # scraping a partir dos snapshots em cache
    python executar_pipeline.py --rodadas 90 --reset
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa.config import INTERFACE_DADOS, configurar_logging

log = configurar_logging("pipeline", "pipeline.log")


def etapa(numero, titulo, funcao):
    log.info(f"===== [{numero}/5] {titulo} =====")
    try:
        return funcao()
    except Exception as e:
        log.error(f"Etapa {numero} ({titulo}) falhou: {e}")
        raise


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pipeline completo do Digital Twin Forzy (versão final)")
    ap.add_argument("--offline", action="store_true", help="scraping só com os snapshots em cache_html/")
    ap.add_argument("--rodadas", type=int, default=60, help="rodadas do simulador (cada rodada = 3 leituras)")
    ap.add_argument("--reset", action="store_true", help="zera medições/eventos/status antes de começar")
    ap.add_argument("--pular-scraping", action="store_true", help="reaproveita scraping/saida/dados_externos.json")
    args = ap.parse_args(argv)

    from scraping.scraper import RoboScraping
    from scraping import enriquecimento
    from rpa import seed_base, simulador_ocorrencias
    from rpa.rpa_ocorrencias import BotOcorrencias

    try:
        if not args.pular_scraping:
            r = etapa(1, "Web scraping", lambda: RoboScraping(offline=args.offline).executar())
            if r["ok"] == 0:
                log.error("Nenhuma fonte coletada, abortando")
                return 1
        else:
            log.info("===== [1/5] Web scraping pulado (--pular-scraping) =====")
        etapa(2, "Cadastro, baseline e treino do modelo", lambda: seed_base.executar(reset=args.reset))
        etapa(3, "Enriquecimento do contexto técnico", enriquecimento.executar)
        etapa(4, f"Simulação de {args.rodadas} rodadas", lambda: simulador_ocorrencias.executar(rapido=args.rodadas))
        resumo = etapa(5, "Bot de ocorrências", lambda: BotOcorrencias().ciclo())
    except Exception:
        return 1

    log.info(f"Pipeline concluído: {resumo['lidos']} leituras processadas, {resumo['eventos']} eventos, "
             f"{resumo['mudancas_status']} mudanças de status. Abra {INTERFACE_DADOS.parent / 'index.html'} no navegador.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
