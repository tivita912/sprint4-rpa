"""
Normalizacao e validacao (herdado da Sprint 2, mesmas regras).

  normalizar_placa(): campos crus da placa (OCR) -> tipos limpos pro cadastro.
  validar_leitura():  aplica os ranges da Sprint 1 a uma grandeza; fora do range
                      nao e descartado, e marcado com valido=0.
  validar_registro(): valida um registro completo do CSV (converte e agrega as observacoes).
"""

import re

# ranges validos de cada sensor (tabela da Sprint 1). Fora disso => valido=0
RANGES_SENSORES = {
    "tensao":      (200.0, 250.0),
    "corrente":    (0.0, 20.0),
    "temperatura": (-10.0, 120.0),
    "rotacao":     (0, 3600),
    "vibracao":    (0.0, 20.0),
}
GRANDEZAS = tuple(RANGES_SENSORES.keys())
UNIDADES = {"tensao": "V", "corrente": "A", "temperatura": "°C", "rotacao": "rpm", "vibracao": "mm/s"}


def _num(texto):
    """Pega o primeiro numero do texto, tratando milhar e virgula decimal do pt-BR."""
    if texto is None:
        return None
    m = re.search(r"[-+]?\d[\d.,\s]*\d|\d", str(texto))
    if not m:
        return None
    tok = m.group(0).replace(" ", "")
    if "," in tok and "." in tok:
        tok = tok.replace(".", "").replace(",", ".")
    elif "," in tok:
        tok = tok.replace(",", ".")
    elif tok.count(".") == 1:
        intp, frac = tok.split(".")
        if len(frac) == 3 and len(intp) <= 3:        # 1.780 -> 1780 (milhar)
            tok = intp + frac
    elif tok.count(".") > 1:
        tok = tok.replace(".", "")
    try:
        return float(tok)
    except ValueError:
        return None


# placa (OCR)
def potencia_kw(texto):
    """'5 cv / 3,7 kW' -> 3.7; se so tiver cv, converte (1 cv = 0,7355 kW)."""
    if not texto:
        return None
    m = re.search(r"([\d.,]+)\s*kw", str(texto), re.I)
    if m:
        return round(_num(m.group(1)), 2)
    m = re.search(r"([\d.,]+)\s*cv", str(texto), re.I)
    if m:
        return round(_num(m.group(1)) * 0.7355, 2)
    return _num(texto)


def potencia_cv(texto):
    m = re.search(r"([\d.,]+)\s*cv", str(texto or ""), re.I)
    return _num(m.group(1)) if m else None


def tensao(texto):
    """'220/380 V' -> 220.0 (a menor, que e a ligacao de operacao)."""
    if not texto:
        return None
    nums = re.findall(r"\d{2,4}", str(texto).replace(".", ""))
    return float(min(map(int, nums))) if nums else None


def percentual(texto):
    v = _num(texto)
    if v is None:
        return None
    return round(v / 100, 4) if v > 1 else round(v, 4)


def inteiro(texto):
    v = _num(texto)
    return int(round(v)) if v is not None else None


def classe_isolamento(texto):
    """'Classe F' / 'F' / 'ISOL. F' -> 'F'."""
    m = re.search(r"\b([ABEFHNRSY])\b", str(texto or "").upper())
    return m.group(1) if m else None


def normalizar_placa(dados: dict) -> dict:
    """Dict cru do OCR -> campos prontos pro cadastro de ativos."""
    return {
        "fabricante":     (dados.get("fabricante") or "").strip().upper() or None,
        "modelo":         (dados.get("modelo") or "").strip() or None,
        "num_serie":      re.sub(r"\D", "", str(dados.get("num_serie", ""))) or None,
        "potencia_kw":    potencia_kw(dados.get("potencia")),
        "potencia_cv":    potencia_cv(dados.get("potencia")),
        "tensao_nominal": tensao(dados.get("tensao")),
        "corrente_nom":   _num(dados.get("corrente")),
        "rotacao_nom":    inteiro(dados.get("rotacao")),
        "frequencia":     inteiro(dados.get("frequencia")),
        "fator_potencia": _num(dados.get("fp")),
        "rendimento":     percentual(dados.get("rendimento")),
        "isolamento":     (dados.get("isolamento") or "").strip() or None,
        "grau_protecao":  (dados.get("protecao") or "").strip().upper() or None,
    }


# leitura de sensor (Sprint 1)
def validar_leitura(grandeza: str, valor) -> tuple[bool, str | None]:
    """Aplica os ranges da Sprint 1. Retorna (valido, observacao)."""
    faixa = RANGES_SENSORES.get(grandeza)
    if faixa is None or valor is None:
        return True, None
    lo, hi = faixa
    if valor < lo or valor > hi:
        return False, f"{grandeza} fora do range: {valor}"
    return True, None


def validar_registro(registro: dict) -> dict:
    """Registro cru do CSV -> tipos numericos + flags valido/observacao."""
    reg = dict(registro)
    try:
        reg["tensao"] = float(reg["tensao"])
        reg["corrente"] = float(reg["corrente"])
        reg["temperatura"] = float(reg["temperatura"])
        reg["rotacao"] = int(float(reg["rotacao"]))
        reg["vibracao"] = float(reg["vibracao"])
    except (ValueError, KeyError, TypeError) as e:
        reg["valido"] = False
        reg["observacao"] = f"Erro ao converter valores: {e}"
        return reg

    problemas = []
    for g in GRANDEZAS:
        ok, obs = validar_leitura(g, reg[g])
        if not ok:
            problemas.append(obs)
    reg["valido"] = not problemas
    reg["observacao"] = "; ".join(problemas) if problemas else None
    return reg


if __name__ == "__main__":
    from pprint import pprint
    exemplo = {"fabricante": "weg", "modelo": "W22 IR3 Premium", "num_serie": "108.923.457-1",
               "potencia": "5 cv / 3,7 kW", "tensao": "220/380 V", "corrente": "13,8 A",
               "rotacao": "1.730 rpm", "frequencia": "60 Hz", "fp": "0,82",
               "rendimento": "87,5 %", "isolamento": "Classe F", "protecao": "IP55"}
    pprint(normalizar_placa(exemplo))
    print(classe_isolamento("Classe F"), validar_leitura("tensao", 9999.99), validar_leitura("vibracao", 2.4))
