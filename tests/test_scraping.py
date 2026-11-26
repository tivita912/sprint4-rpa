"""Robo de web scraping (Sprint 3, Pilar 1), executado em modo offline sobre os snapshots versionados."""

import json

import pytest

from rpa.config import SCRAPING_CACHE, SCRAPING_SAIDA
from scraping import parsers
from scraping.fontes import FONTES
from scraping.scraper import RoboScraping

# quantidade de registros que cada fonte gerou na execucao de evidencia da Sprint 3
ESPERADO = {"classes_isolamento": 10, "codigo_ip": 20, "eficiencia_ie3": 180,
            "iso10816_vibracao": 16, "guia_troubleshooting": 4}


@pytest.mark.parametrize("fonte", FONTES, ids=lambda f: f["id"])
def test_parser_extrai_registros_do_snapshot(fonte):
    html = (SCRAPING_CACHE / f"{fonte['id']}.html").read_text(encoding="utf-8")
    registros = parsers.PARSERS[fonte["parser"]](html)
    assert len(registros) == ESPERADO[fonte["id"]]


def test_classe_f_tem_limite_de_155_graus():
    html = (SCRAPING_CACHE / "classes_isolamento.html").read_text(encoding="utf-8")
    f = next(r for r in parsers.parse_classes_isolamento(html) if r["letra"] == "F")
    assert f["temperatura_max_c"] == 155


def test_parser_falha_de_forma_explicita_com_html_errado():
    with pytest.raises(ValueError):
        parsers.parse_classes_isolamento("<html><body><table><tr><td>nada</td></tr></table></body></html>")


def test_robo_offline_gera_json_e_csv():
    resumo = RoboScraping(offline=True).executar()
    assert resumo["ok"] == len(FONTES) and resumo["erro"] == 0
    consolidado = json.loads((SCRAPING_SAIDA / "dados_externos.json").read_text(encoding="utf-8"))
    assert sum(p["registros"] for p in consolidado.values()) == sum(ESPERADO.values())   # 230
    for f in FONTES:
        assert (SCRAPING_SAIDA / f"{f['id']}.json").exists()
        assert (SCRAPING_SAIDA / f"{f['id']}.csv").exists()
        assert consolidado[f["id"]]["origem"] == "cache"


def test_fonte_com_erro_nao_interrompe_as_demais(monkeypatch):
    def parser_quebrado(html):
        raise ValueError("estrutura da pagina mudou")
    # o robo usa o mesmo dicionario PARSERS; trocar a entrada simula a pagina com layout novo
    monkeypatch.setitem(parsers.PARSERS, "parse_classes_isolamento", parser_quebrado)
    resumo = RoboScraping(offline=True).executar()
    assert resumo["erro"] == 1 and resumo["ok"] == len(FONTES) - 1
    falha = next(f for f in resumo["fontes"] if f["fonte_id"] == "classes_isolamento")
    assert "estrutura da pagina mudou" in falha["erro"]
