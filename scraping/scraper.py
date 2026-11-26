"""
Robo de web scraping (Sprint 3, Pilar 1).

Pra cada fonte cadastrada em fontes.py o robo:
  1. navega ate a pagina (requests, com User-Agent, timeout e ate 3 tentativas);
  2. guarda um snapshot do HTML em scraping/cache_html/<id>.html, que serve de
     evidencia da coleta e de fallback quando nao tem internet (--offline);
  3. extrai os dados com o parser da fonte (parsers.py);
  4. grava scraping/saida/<id>.json e <id>.csv e consolida tudo em
     scraping/saida/dados_externos.json;
  5. registra a execucao na tabela scraping_coletas.

Cada fonte roda no seu proprio try/except: uma pagina fora do ar nao derruba
as outras. Quem consome a saida e o enriquecimento.py.

Uso:
    python -m scraping.scraper                 # todas as fontes (online)
    python -m scraping.scraper --offline       # so os snapshots de cache_html/
    python -m scraping.scraper --fonte iso10816_vibracao
"""

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa import database as db
from rpa.config import SCRAPING_CACHE, SCRAPING_SAIDA, configurar_logging, relativo
from scraping.fontes import FONTES, FONTES_POR_ID
from scraping.parsers import PARSERS

log = configurar_logging("scraping", "scraping.log")

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) forzy-digital-twin-rpa/1.0 "
              "(robo academico de coleta de dados tecnicos; FIAP)")
CONSOLIDADO = SCRAPING_SAIDA / "dados_externos.json"


class RoboScraping:
    def __init__(self, offline: bool = False, timeout: int = 20, tentativas: int = 3,
                 intervalo_entre_fontes: float = 1.0):
        self.offline = offline
        self.timeout = timeout
        self.tentativas = tentativas
        self.intervalo = intervalo_entre_fontes
        self.sessao = requests.Session()
        self.sessao.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en,pt-BR;q=0.8"})
        SCRAPING_CACHE.mkdir(parents=True, exist_ok=True)
        SCRAPING_SAIDA.mkdir(parents=True, exist_ok=True)

    # navegacao
    def baixar(self, fonte: dict) -> tuple[str, str]:
        """Devolve (html, origem), onde origem e 'web' ou 'cache'."""
        cache = SCRAPING_CACHE / f"{fonte['id']}.html"

        if not self.offline:
            ultimo_erro = None
            for tentativa in range(1, self.tentativas + 1):
                try:
                    resp = self.sessao.get(fonte["url"], timeout=self.timeout)
                    resp.raise_for_status()
                    if "charset" not in resp.headers.get("Content-Type", "").lower():
                        resp.encoding = "utf-8"           # pagina sem charset declarado
                    html = resp.text
                    cache.write_text(html, encoding="utf-8")
                    log.info(f"[{fonte['id']}] página baixada ({len(html)} bytes) "
                             f"em {resp.elapsed.total_seconds():.1f}s, snapshot salvo")
                    return html, "web"
                except requests.RequestException as e:
                    ultimo_erro = e
                    espera = 2 ** tentativa
                    log.warning(f"[{fonte['id']}] tentativa {tentativa}/{self.tentativas} falhou: {e}; "
                                f"aguardando {espera}s")
                    time.sleep(espera)
            log.error(f"[{fonte['id']}] download falhou após {self.tentativas} tentativas: {ultimo_erro}")

        if cache.exists():
            log.info(f"[{fonte['id']}] usando snapshot em cache: {cache.name}")
            return cache.read_text(encoding="utf-8"), "cache"
        raise RuntimeError(f"Sem acesso à página e sem snapshot em cache ({cache})")

    # extracao
    @staticmethod
    def extrair(fonte: dict, html: str) -> list[dict]:
        parser = PARSERS[fonte["parser"]]
        registros = parser(html)
        if not registros:
            raise ValueError("parser não devolveu registros")
        return registros

    # estruturacao
    @staticmethod
    def salvar(fonte: dict, registros: list[dict], origem: str) -> dict:
        agora = datetime.now().isoformat(timespec="seconds")
        pacote = {"fonte_id": fonte["id"], "fonte": fonte["nome"], "url": fonte["url"],
                  "coletado_em": agora, "origem": origem, "registros": len(registros),
                  "dados": registros}
        (SCRAPING_SAIDA / f"{fonte['id']}.json").write_text(
            json.dumps(pacote, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(SCRAPING_SAIDA / f"{fonte['id']}.csv", "w", newline="", encoding="utf-8") as f:
            colunas = list(registros[0].keys())
            w = csv.DictWriter(f, fieldnames=colunas)
            w.writeheader()
            w.writerows(registros)
        return pacote

    # ciclo completo
    def executar(self, ids: list[str] | None = None) -> dict:
        fontes = [FONTES_POR_ID[i] for i in ids] if ids else FONTES
        log.info(f"Iniciando coleta externa: {len(fontes)} fonte(s) "
                 f"({'offline' if self.offline else 'online'})")
        db.inicializar()
        consolidado = self._carregar_consolidado()
        resumo = {"ok": 0, "erro": 0, "fontes": []}

        with db.conectar() as conn:
            for fonte in fontes:
                item = {"fonte_id": fonte["id"], "status": "erro", "registros": 0, "origem": None}
                try:
                    html, origem = self.baixar(fonte)
                    registros = self.extrair(fonte, html)
                    pacote = self.salvar(fonte, registros, origem)
                    consolidado[fonte["id"]] = pacote
                    item.update(status="ok", registros=len(registros), origem=origem)
                    log.info(f"[{fonte['id']}] {len(registros)} registro(s) estruturado(s) "
                             f"-> saida/{fonte['id']}.json / .csv")
                    resumo["ok"] += 1
                except Exception as e:
                    # uma fonte com problema nao para as outras
                    item["erro"] = f"{type(e).__name__}: {e}"
                    log.error(f"[{fonte['id']}] falha na coleta: {item['erro']}")
                    resumo["erro"] += 1
                conn.execute(
                    "INSERT INTO scraping_coletas (fonte_id, fonte, url, origem, status, registros, arquivo, erro) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (fonte["id"], fonte["nome"], fonte["url"], item["origem"], item["status"],
                     item["registros"], f"scraping/saida/{fonte['id']}.json" if item["status"] == "ok" else None,
                     item.get("erro")))
                resumo["fontes"].append(item)
                if not self.offline:
                    time.sleep(self.intervalo)               # pausa entre requisicoes
        CONSOLIDADO.write_text(json.dumps(consolidado, ensure_ascii=False, indent=2), encoding="utf-8")
        log.info(f"Coleta finalizada: {resumo['ok']} ok, {resumo['erro']} com erro "
                 f"-> {relativo(CONSOLIDADO)}")
        return resumo

    @staticmethod
    def _carregar_consolidado() -> dict:
        if CONSOLIDADO.exists():
            try:
                return json.loads(CONSOLIDADO.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                log.warning("dados_externos.json corrompido; será recriado")
        return {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robô de web scraping (dados técnicos externos, Sprint 3)")
    ap.add_argument("--offline", action="store_true", help="usa somente os snapshots em cache_html/")
    ap.add_argument("--fonte", action="append", choices=list(FONTES_POR_ID), help="coleta só a(s) fonte(s) indicada(s)")
    args = ap.parse_args(argv)
    try:
        resumo = RoboScraping(offline=args.offline).executar(args.fonte)
    except Exception as e:
        log.error(f"Robô abortado: {e}")
        return 2
    return 0 if resumo["ok"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
