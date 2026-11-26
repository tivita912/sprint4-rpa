"""
Simulador dos sensores dos tres motores (evolucao do simulador da Sprint 1).

Continua escrevendo em data/sensor_raw.csv, no mesmo formato da Sprint 1
(timestamp, tag, tensao, corrente, temperatura, rotacao, vibracao), como um
processo separado do bot. A diferenca e que, alem das falhas de sensor (valor
absurdo a cada 20 leituras), ele reproduz cenarios de degradacao com valores
dentro do range fisico mas fora do comportamento esperado:

  MOTOR-001  ventilacao obstruida: temperatura sobe de 68 pra ~114 °C e a
             corrente passa de 110 % da nominal (ALERTA -> CRITICO)
  MOTOR-002  desgaste de rolamento: vibracao sobe de 1,0 pra ~5,2 mm/s
             (zona B -> C -> D da ISO 10816)
  MOTOR-003  afundamento de tensao: tensao cai ~7 % com aumento de corrente e
             depois se recupera (ALERTA -> volta pra NORMAL)

Uso:
    python -m rpa.simulador_ocorrencias                 # continuo: 1 rodada a cada 5 s
    python -m rpa.simulador_ocorrencias --rapido 60     # gera 60 rodadas de uma vez (demo/Colab)
"""

import argparse
import csv
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa.config import CSV_SENSORES, configurar_logging
from rpa.seed_base import FALHAS_SENSOR, PERFIS, leitura_normal

log = configurar_logging("simulador", "simulador.log")

CABECALHO = ["timestamp", "tag", "tensao", "corrente", "temperatura", "rotacao", "vibracao"]
INTERVALO, DURACAO_PADRAO, FREQUENCIA_FALHA = 5, 60, 20


def _rampa(t, ini, fim):
    """Progresso linear de 0 a 1 entre ini e fim (satura fora do intervalo)."""
    if t <= ini:
        return 0.0
    if t >= fim:
        return 1.0
    return (t - ini) / (fim - ini)


def cenario(tag: str, leitura: dict, t: float) -> dict:
    """Aplica a degradacao do cenario do motor em cima de uma leitura normal (t de 0 a 1)."""
    l = dict(leitura)
    if tag == "MOTOR-001":                                   # ventilacao obstruida
        k = _rampa(t, 0.25, 0.70)
        l["temperatura"] = round(l["temperatura"] + 46 * k, 1)          # 68 -> ~114 °C (dentro do range fisico)
        l["corrente"] = round(l["corrente"] + 3.4 * k, 2)               # 12.4 -> ~15.8 A (114 % In)
        l["rotacao"] = int(l["rotacao"] - 12 * k)
    elif tag == "MOTOR-002":                                 # rolamento em desgaste
        k = _rampa(t, 0.20, 0.80)
        l["vibracao"] = round(l["vibracao"] + 4.2 * k, 2)               # 1.0 -> ~5.2 mm/s
        l["temperatura"] = round(l["temperatura"] + 8 * k, 1)
    elif tag == "MOTOR-003":                                 # afundamento de tensao transitorio
        k = _rampa(t, 0.35, 0.45) * (1 - _rampa(t, 0.55, 0.65))
        l["tensao"] = round(l["tensao"] - 16 * k, 2)                    # 219 -> ~203 V (-7 %)
        l["corrente"] = round(l["corrente"] * (1 + 0.09 * k), 2)
    return l


def gerar_rodada(rodada: int, total: int, ts: datetime, rng: random.Random) -> list[dict]:
    t = rodada / max(total - 1, 1)
    linhas = []
    for tag, perfil in PERFIS.items():
        l = cenario(tag, leitura_normal(perfil, rng), t)
        linhas.append({"timestamp": ts.isoformat(timespec="seconds"), "tag": tag, **l})
    if rodada > 0 and rodada % FREQUENCIA_FALHA == 0:     # falha de sensor (Sprint 1)
        alvo = rng.choice(linhas)
        g, v = FALHAS_SENSOR[(rodada // FREQUENCIA_FALHA) % len(FALHAS_SENSOR)]
        alvo[g] = v
    return linhas


def garantir_csv():
    CSV_SENSORES.parent.mkdir(parents=True, exist_ok=True)
    if CSV_SENSORES.exists():
        with open(CSV_SENSORES, encoding="utf-8") as f:
            if f.readline().strip().split(",") == CABECALHO:
                return
        log.warning("Cabeçalho do CSV ausente ou incorreto, recriando arquivo")
    with open(CSV_SENSORES, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(CABECALHO)


def escrever(linhas: list[dict]):
    with open(CSV_SENSORES, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CABECALHO)
        w.writerows(linhas)


def executar(rapido: int | None = None, duracao: int = DURACAO_PADRAO, intervalo: int = INTERVALO, seed: int = 7):
    rng = random.Random(seed)
    garantir_csv()
    if rapido:
        inicio = datetime.now() - timedelta(seconds=intervalo * rapido)
        for r in range(rapido):
            escrever(gerar_rodada(r, rapido, inicio + timedelta(seconds=intervalo * r), rng))
        log.info(f"{rapido} rodadas x {len(PERFIS)} motores geradas de uma vez -> {CSV_SENSORES.name}")
        return
    log.info(f"Simulador iniciado: {len(PERFIS)} motores, 1 rodada a cada {intervalo}s, "
             f"cenário de {duracao} rodadas. Ctrl+C para parar.")
    r = 0
    try:
        while True:
            linhas = gerar_rodada(min(r, duracao - 1), duracao, datetime.now(), rng)
            escrever(linhas)
            resumo = " | ".join(f"{l['tag']}: T={l['temperatura']} V={l['tensao']} I={l['corrente']} vib={l['vibracao']}"
                                for l in linhas)
            log.info(f"rodada #{r + 1}: {resumo}")
            r += 1
            time.sleep(intervalo)
    except KeyboardInterrupt:
        log.info("Simulador encerrado.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Simulador de sensores com cenários de degradação (Sprint 3)")
    ap.add_argument("--rapido", type=int, metavar="N", help="gera N rodadas imediatamente e encerra")
    ap.add_argument("--duracao", type=int, default=DURACAO_PADRAO, help="rodadas até o fim do cenário (contínuo)")
    ap.add_argument("--intervalo", type=int, default=INTERVALO, help="segundos entre rodadas (contínuo)")
    args = ap.parse_args()
    try:
        executar(args.rapido, args.duracao, args.intervalo)
    except Exception as e:
        log.error(f"Simulador falhou: {e}")
        sys.exit(1)
