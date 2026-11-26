"""
Um parser por fonte: recebe o HTML bruto e devolve uma lista de dicts limpos.

Regras gerais: texto sempre limpo (remove notas tipo [3], espacos duplicados e
tracos especiais), numeros convertidos pra float quando faz sentido, e cada
parser levanta ValueError se nao achar a estrutura esperada. O robo trata a
excecao e registra a falha sem derrubar as outras fontes.
"""

import re

from bs4 import BeautifulSoup

# tracos e espacos especiais que aparecem nas paginas -> versao simples
_TRACOS = {"\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00a0": " "}


def limpar(texto: str) -> str:
    if texto is None:
        return ""
    for k, v in _TRACOS.items():
        texto = texto.replace(k, v)
    texto = re.sub(r"\[\s*\w+\s*\]", "", texto)          # remove [3], [a], [nota]
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto


def numero(texto):
    """Primeiro numero do texto como float ('155 °C', '> 4.5', '0.71'); None se nao tiver."""
    m = re.search(r"[-+]?\d+(?:[.,]\d+)?", texto or "")
    return float(m.group(0).replace(",", ".")) if m else None


def _linhas(tabela) -> list[list[str]]:
    return [[limpar(c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
            for tr in tabela.find_all("tr")]


def _tabela_por_cabecalho(soup, termos: list[str], seletor="table"):
    """Acha a primeira tabela cujo cabecalho contem todos os termos (sem diferenciar maiusculas)."""
    for t in soup.select(seletor):
        linhas = t.find_all("tr")
        if not linhas:
            continue
        cab = " | ".join(limpar(c.get_text(" ", strip=True)) for c in linhas[0].find_all(["th", "td"])).lower()
        if all(termo.lower() in cab for termo in termos):
            return t
    raise ValueError(f"Tabela com cabeçalho contendo {termos} não encontrada")


# 1) classes de isolamento (Wikipedia "Insulation system", tabela "Temperature classes")
def parse_classes_isolamento(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    tabela = _tabela_por_cabecalho(soup, ["thermal class", "maximum"], "table.wikitable")
    linhas = _linhas(tabela)
    registros = []
    for l in linhas[1:]:
        if len(l) < 7:
            continue
        classe_iec, classe_antiga, nema, nema_letra, temp_max, indice, materiais = l[:7]
        letra = (classe_antiga or nema_letra or "").strip()
        letra = letra if re.fullmatch(r"[A-Z]", letra) else None
        registros.append({
            "classe_iec": classe_iec if classe_iec and classe_iec != "-" else None,
            "letra": letra,
            "classe_nema": nema if nema and nema != "-" else None,
            "temperatura_max_c": numero(temp_max),
            "indice_termico": indice or None,
            "materiais_tipicos": materiais or None,
        })
    registros = [r for r in registros if r["temperatura_max_c"] is not None]
    if not registros:
        raise ValueError("Nenhuma classe de isolamento extraída")
    return registros


# 2) codigo IP (Wikipedia "IP code"): 1o digito (solidos) e 2o digito (liquidos)
def parse_codigo_ip(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    registros = []

    t1 = _tabela_por_cabecalho(soup, ["level", "effective against"], "table.wikitable")
    for l in _linhas(t1)[1:]:
        if len(l) < 3:
            continue
        nivel = l[0].split(" ")[0]
        registros.append({"digito": 1, "tipo": "solidos", "nivel": nivel,
                          "tamanho_objeto": " ".join(l[0].split(" ")[1:]) or None,
                          "protecao": l[1], "descricao": l[2]})

    t2 = _tabela_por_cabecalho(soup, ["level", "protection against", "details"], "table.wikitable")
    for l in _linhas(t2)[1:]:
        if len(l) < 4:
            continue
        # colunas: Level | Protection against | Effective against | Details (ensaio)
        descricao = l[2] if l[2] and l[2] != "-" else l[3]
        registros.append({"digito": 2, "tipo": "liquidos", "nivel": l[0].split(" ")[0],
                          "tamanho_objeto": None, "protecao": l[1], "descricao": descricao})

    if not any(r["digito"] == 1 for r in registros) or not any(r["digito"] == 2 for r in registros):
        raise ValueError("Tabelas do código IP incompletas")
    return registros


# 3) eficiencia IE3 (Wikipedia "Premium efficiency"): kW x (2/4/6 polos) x (50/60 Hz)
def parse_eficiencia_ie3(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    tabela = _tabela_por_cabecalho(soup, ["kw", "2-pole", "4-pole"], "table.wikitable")
    linhas = _linhas(tabela)
    # cabecalho duplo: linha 0 = kW | 2-pole | 4-pole | 6-pole ; linha 1 = 50 Hz | 60 Hz | ...
    polos = [numero(c) for c in linhas[0][1:]]
    freqs = [numero(c) for c in linhas[1]]
    if len(freqs) != 2 * len(polos):
        raise ValueError("Cabeçalho duplo da tabela IE3 fora do padrão esperado")
    registros = []
    for l in linhas[2:]:
        kw = numero(l[0])
        if kw is None or len(l) < 1 + len(freqs):
            continue
        for i, cel in enumerate(l[1:1 + len(freqs)]):
            rend = numero(cel)
            registros.append({"classe": "IE3", "potencia_kw": kw,
                              "polos": int(polos[i // 2]), "frequencia_hz": int(freqs[i]),
                              "rendimento_min_pct": rend})
    if not registros:
        raise ValueError("Nenhuma linha de rendimento IE3 extraída")
    return registros


# 4) ISO 10816 (toolgrit): zona x classe I..IV (mm/s) + condicao
def parse_iso10816(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    tabela = _tabela_por_cabecalho(soup, ["zone", "class i"])
    linhas = _linhas(tabela)
    cab = linhas[0]
    classes = []                                   # [(indice_coluna, 'I'), ...]
    for i, c in enumerate(cab[1:], start=1):
        m = re.search(r"class\s+(IV|III|II|I)\b", c, re.I)     # IV antes de I, senao "IV" casa com "I"
        if m:
            classes.append((i, m.group(1).upper()))
    col_condicao = next((i for i, c in enumerate(cab) if "condition" in c.lower()), None)
    registros = []
    for l in linhas[1:]:
        zona = re.sub(r"(?i)zone\s*", "", l[0]).strip().upper()
        condicao = l[col_condicao] if col_condicao is not None and col_condicao < len(l) else None
        for i, cls in classes:
            if i >= len(l):
                continue
            faixa = l[i]
            nums = re.findall(r"\d+(?:\.\d+)?", faixa)
            if faixa.strip().startswith(">"):
                vmin, vmax = float(nums[0]), None
            elif len(nums) >= 2:
                vmin, vmax = float(nums[0]), float(nums[1])
            else:
                continue
            registros.append({"zona": zona, "classe": cls, "vib_min_mms": vmin,
                              "vib_max_mms": vmax, "condicao": condicao})
    if not registros:
        raise ValueError("Tabela ISO 10816 sem registros")
    return registros


# 5) troubleshooting (greentec): itens "Symptom:", "Cause:", "Action:"
_CATEGORIAS = [
    ("vibracao",    r"vibration|noise|bearing|misalign"),
    ("aquecimento", r"hot|overheat|thermal|temperature|insulation|scorch|burnt"),
    ("eletrico",    r"voltage|phase|breaker|supply|wiring"),
    ("rotor",       r"rotor|torque|current draw|bars"),
]


def categorizar_sintoma(sintoma: str, causa: str = "") -> str:
    texto = f"{sintoma} {causa}".lower()
    for cat, padrao in _CATEGORIAS:
        if re.search(padrao, texto):
            return cat
    return "geral"


def parse_troubleshooting(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    corpo = soup.find("article") or soup.find("main") or soup
    itens = [limpar(li.get_text(" ", strip=True)) for li in corpo.find_all("li")]
    registros, atual = [], {}
    for it in itens:
        m = re.match(r"(symptom|cause|action)s?\s*:\s*(.+)", it, re.I)
        if not m:
            continue
        chave, valor = m.group(1).lower(), m.group(2).strip()
        if chave == "symptom" and atual:
            registros.append(atual)
            atual = {}
        atual[chave] = valor
    if atual:
        registros.append(atual)
    saida = []
    for r in registros:
        if "symptom" not in r:
            continue
        saida.append({
            "categoria": categorizar_sintoma(r.get("symptom", ""), r.get("cause", "")),
            "sintoma": r.get("symptom"),
            "causa": r.get("cause"),
            "acao": r.get("action"),
        })
    if not saida:
        raise ValueError("Nenhum item sintoma/causa/ação encontrado")
    return saida


PARSERS = {
    "parse_classes_isolamento": parse_classes_isolamento,
    "parse_codigo_ip": parse_codigo_ip,
    "parse_eficiencia_ie3": parse_eficiencia_ie3,
    "parse_iso10816": parse_iso10816,
    "parse_troubleshooting": parse_troubleshooting,
}
