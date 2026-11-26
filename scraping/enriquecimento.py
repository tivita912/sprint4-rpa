"""
Cruza os dados da placa (Sprint 2) com os dados externos do scraping e grava o
contexto tecnico de cada ativo.

Entrada: scraping/saida/dados_externos.json e a tabela ativos (isolamento,
grau_protecao, potencia_kw, rotacao_nom, frequencia, rendimento).
Saida: tabelas contexto_tecnico e guia_troubleshooting, mais o arquivo
scraping/saida/contexto_ativos.json.

O que e derivado por ativo:
  temp_limite_classe_c    limite da classe de isolamento da placa (Classe F -> 155 °C)
  ip_solidos / ip_liquidos  significado dos dois digitos do IP
  polos                   120*f / rotacao nominal
  ie3_rendimento_min_pct  rendimento minimo IE3 pra potencia/polos/frequencia
  atende_ie3              rendimento da placa >= minimo IE3?
  iso10816_classe         classe da maquina pela potencia (<=15 kW: I; <=75 kW: II; senao III)
  vib_zona_a/b/c_max      limites das zonas (mm/s) pra essa classe

Uso:
    python -m scraping.enriquecimento
"""

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa import database as db
from rpa import normalizers as nz
from rpa.config import SCRAPING_SAIDA, configurar_logging, relativo

log = configurar_logging("scraping", "scraping.log")
CONSOLIDADO = SCRAPING_SAIDA / "dados_externos.json"
SAIDA_CONTEXTO = SCRAPING_SAIDA / "contexto_ativos.json"


def carregar_dados_externos() -> dict:
    if not CONSOLIDADO.exists():
        raise FileNotFoundError(f"{CONSOLIDADO} não existe. Execute scraping/scraper.py antes")
    return json.loads(CONSOLIDADO.read_text(encoding="utf-8"))


# derivacoes
def limite_isolamento(classes: list[dict], isolamento_placa: str) -> dict | None:
    letra = nz.classe_isolamento(isolamento_placa)
    if not letra:
        return None
    for r in classes:
        if r.get("letra") == letra:
            return {"letra": letra, "temperatura_max_c": r["temperatura_max_c"],
                    "materiais": r.get("materiais_tipicos")}
    return None


def descrever_ip(codigo_ip: list[dict], grau: str) -> dict:
    digitos = "".join(ch for ch in str(grau or "") if ch.isdigit())
    if len(digitos) < 2:
        return {}
    d1, d2 = digitos[0], digitos[1]
    s = next((r for r in codigo_ip if r["digito"] == 1 and r["nivel"] == d1), None)
    l = next((r for r in codigo_ip if r["digito"] == 2 and r["nivel"] == d2), None)
    return {"ip_solidos": f"{d1}: {s['protecao']} - {s['descricao']}" if s else None,
            "ip_liquidos": f"{d2}: {l['protecao']} - {l['descricao']}" if l else None}


def calcular_polos(rotacao_nom, frequencia) -> int | None:
    if not rotacao_nom or not frequencia:
        return None
    polos = round(120 * frequencia / rotacao_nom)
    return polos + (polos % 2)                      # motor tem numero par de polos (4.16 -> 4)


def rendimento_ie3(tabela: list[dict], potencia_kw, polos, frequencia) -> dict | None:
    if not potencia_kw or not polos or not frequencia:
        return None
    candidatos = [r for r in tabela
                  if r["polos"] == polos and r["frequencia_hz"] == frequencia
                  and r["rendimento_min_pct"] is not None]
    if not candidatos:
        return None
    exato = [r for r in candidatos if abs(r["potencia_kw"] - potencia_kw) < 1e-6]
    if exato:
        ref = exato[0]
    else:
        abaixo = [r for r in candidatos if r["potencia_kw"] <= potencia_kw]
        ref = max(abaixo, key=lambda r: r["potencia_kw"]) if abaixo else \
            min(candidatos, key=lambda r: abs(r["potencia_kw"] - potencia_kw))
    return {"potencia_ref_kw": ref["potencia_kw"], "rendimento_min_pct": ref["rendimento_min_pct"]}


def classe_iso10816(potencia_kw) -> str:
    if potencia_kw is None:
        return "I"
    if potencia_kw <= 15:
        return "I"
    if potencia_kw <= 75:
        return "II"
    return "III"


def zonas_vibracao(tabela: list[dict], classe: str) -> dict:
    zonas = {r["zona"]: r for r in tabela if r["classe"] == classe}
    return {"vib_zona_a_max": zonas.get("A", {}).get("vib_max_mms"),
            "vib_zona_b_max": zonas.get("B", {}).get("vib_max_mms"),
            "vib_zona_c_max": zonas.get("C", {}).get("vib_max_mms")}


# gravacao
def _upsert_contexto(conn, ativo_id, chave, valor, unidade, fonte_id, url):
    if valor is None:
        return
    conn.execute(
        "INSERT INTO contexto_tecnico (ativo_id, chave, valor, unidade, fonte_id, url, coletado_em) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(ativo_id, chave) DO UPDATE SET valor=excluded.valor, "
        "unidade=excluded.unidade, fonte_id=excluded.fonte_id, url=excluded.url, coletado_em=excluded.coletado_em",
        (ativo_id, chave, str(valor), unidade, fonte_id, url, datetime.now().isoformat(timespec="seconds")))


def enriquecer_ativo(conn, ativo: dict, ext: dict) -> dict:
    ctx = {}
    fontes = {k: (v["fonte_id"], v["url"], v["dados"]) for k, v in ext.items()}

    if "classes_isolamento" in fontes:
        fid, url, dados = fontes["classes_isolamento"]
        lim = limite_isolamento(dados, ativo.get("isolamento"))
        if lim:
            ctx["isolamento_letra"] = (lim["letra"], None, fid, url)
            ctx["temp_limite_classe_c"] = (lim["temperatura_max_c"], "°C", fid, url)
            ctx["isolamento_materiais"] = (lim["materiais"], None, fid, url)

    if "codigo_ip" in fontes:
        fid, url, dados = fontes["codigo_ip"]
        for k, v in descrever_ip(dados, ativo.get("grau_protecao")).items():
            ctx[k] = (v, None, fid, url)

    polos = calcular_polos(ativo.get("rotacao_nom"), ativo.get("frequencia"))
    if polos:
        ctx["polos"] = (polos, None, "placa", None)

    if "eficiencia_ie3" in fontes:
        fid, url, dados = fontes["eficiencia_ie3"]
        ie3 = rendimento_ie3(dados, ativo.get("potencia_kw"), polos, ativo.get("frequencia"))
        if ie3:
            ctx["ie3_potencia_ref_kw"] = (ie3["potencia_ref_kw"], "kW", fid, url)
            ctx["ie3_rendimento_min_pct"] = (ie3["rendimento_min_pct"], "%", fid, url)
            if ativo.get("rendimento") is not None:
                placa_pct = round(ativo["rendimento"] * 100, 1)
                ctx["rendimento_placa_pct"] = (placa_pct, "%", "placa", None)
                ctx["atende_ie3"] = ("sim" if placa_pct >= ie3["rendimento_min_pct"] else "nao", None, fid, url)

    if "iso10816_vibracao" in fontes:
        fid, url, dados = fontes["iso10816_vibracao"]
        classe = classe_iso10816(ativo.get("potencia_kw"))
        ctx["iso10816_classe"] = (classe, None, fid, url)
        for k, v in zonas_vibracao(dados, classe).items():
            ctx[k] = (v, "mm/s", fid, url)

    for chave, (valor, unidade, fid, url) in ctx.items():
        _upsert_contexto(conn, ativo["id"], chave, valor, unidade, fid, url)
    return {k: v[0] for k, v in ctx.items()}


def gravar_guia(conn, ext: dict) -> int:
    if "guia_troubleshooting" not in ext:
        return 0
    pacote = ext["guia_troubleshooting"]
    n = 0
    for r in pacote["dados"]:
        conn.execute(
            "INSERT INTO guia_troubleshooting (categoria, sintoma, causa, acao, fonte_id, url) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(categoria, sintoma) DO UPDATE SET causa=excluded.causa, acao=excluded.acao",
            (r["categoria"], r["sintoma"], r["causa"], r["acao"], pacote["fonte_id"], pacote["url"]))
        n += 1
    return n


def executar() -> dict:
    ext = carregar_dados_externos()
    db.inicializar()
    resultado = {}
    with db.conectar() as conn:
        ativos = db.listar_ativos(conn)
        if not ativos:
            log.warning("Nenhum ativo cadastrado. Execute rpa/seed_base.py antes do enriquecimento")
        for a in ativos:
            try:
                ctx = enriquecer_ativo(conn, a, ext)
                resultado[a["tag"]] = ctx
                db.registrar_auditoria(conn, "contexto.enriquecido", "ativos", a["id"],
                                       f"{len(ctx)} chave(s) de contexto técnico", usuario="scraping")
                log.info(f"{a['tag']}: contexto técnico com {len(ctx)} chave(s) "
                         f"(limite térmico={ctx.get('temp_limite_classe_c')} °C, "
                         f"ISO 10816 classe {ctx.get('iso10816_classe')}, "
                         f"IE3 mín={ctx.get('ie3_rendimento_min_pct')}%)")
            except Exception as e:
                # placa incompleta em um ativo nao trava os outros
                log.error(f"{a['tag']}: falha no enriquecimento: {e}")
        n = gravar_guia(conn, ext)
        log.info(f"Guia de troubleshooting: {n} item(ns) gravado(s)")

    SAIDA_CONTEXTO.write_text(json.dumps(
        {"gerado_em": datetime.now().isoformat(timespec="seconds"), "ativos": resultado},
        ensure_ascii=False, indent=2), encoding="utf-8")
    log.info(f"Contexto exportado -> {relativo(SAIDA_CONTEXTO)}")
    return resultado


if __name__ == "__main__":
    try:
        executar()
    except Exception as e:
        log.error(f"Enriquecimento abortado: {e}")
        sys.exit(1)
