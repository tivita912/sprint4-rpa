"""
Motor de regras de negocio (Sprint 3, Pilar 2).

Cruza tres coisas pra cada leitura de sensor:
  - os dados da placa do ativo (Sprint 2: In, Vn, rotacao nominal, FP, rendimento);
  - o contexto tecnico do scraping (limite da classe de isolamento, zonas
    ISO 10816, IE3), tabela contexto_tecnico;
  - a notificacao de desvio do modelo (detector_anomalias.ResultadoDeteccao).

e devolve uma lista de Ocorrencia (INFO / ALERTA / CRITICO), cada uma com a
referencia usada na decisao e as acoes iniciais de manutencao sugeridas
(inclui os itens do guia de troubleshooting extraido via scraping).

Regras:
  R1 temperatura x limite da classe de isolamento (60 % -> ALERTA, 72 % -> CRITICO)
  R2 vibracao x zonas ISO 10816 da classe do motor (zona C -> ALERTA, zona D -> CRITICO)
  R3 corrente x In da placa (110 % -> ALERTA, 125 % -> CRITICO), com carga estimada
  R4 tensao x Vn da placa (5 % -> ALERTA, 10 % -> CRITICO; zonas A/B da IEC 60034-1)
  R5 rotacao x nominal (queda 3 % -> ALERTA, 6 % -> CRITICO; escorregamento)
  R6 desvio estatistico (|z| >= 3) sem regra fisica disparada -> ALERTA (origem ml)
  R7 padrao multivariado atipico (IsolationForest) sem outra ocorrencia -> INFO (origem ml)
  R0 leitura invalida (fora do range fisico da Sprint 1) -> INFO "falha de sensor"
Cada regra roda no seu proprio try/except, uma falha nao impede as outras.
"""

import logging
import math
from dataclasses import dataclass, field

from rpa.detector_anomalias import ResultadoDeteccao
from rpa.normalizers import UNIDADES

log = logging.getLogger("rpa_ocorrencias")

INFO, ALERTA, CRITICO = "INFO", "ALERTA", "CRITICO"
ORDEM_SEVERIDADE = {INFO: 0, ALERTA: 1, CRITICO: 2}

# parametros das regras
FRACAO_TEMP_ALERTA, FRACAO_TEMP_CRITICO = 0.60, 0.72      # fracao do limite da classe termica (F: 93 / 111,6 °C)
LIMITE_TEMP_PADRAO = 155.0                               # Classe F, usado se o contexto faltar
VIB_ZONA_B_PADRAO, VIB_ZONA_C_PADRAO = 1.8, 4.5           # ISO 10816 classe I, usado se o contexto faltar
CORRENTE_ALERTA, CORRENTE_CRITICO = 1.10, 1.25            # vezes In
TENSAO_ALERTA, TENSAO_CRITICO = 0.05, 0.10                # desvio relativo a Vn
ROTACAO_ALERTA, ROTACAO_CRITICO = 0.03, 0.06              # queda relativa a rotacao nominal
Z_ALERTA = 3.0

# acoes iniciais de cada regra (complementadas pelo guia de troubleshooting)
ACOES_BASE = {
    "temperatura": [
        "Verificar obstrução da ventilação/ventoinha e limpar a carcaça (acúmulo de poeira).",
        "Medir a temperatura do enrolamento e comparar com o limite da classe de isolamento.",
        "Medir corrente nas três fases e verificar desbalanceamento/sobrecarga.",
    ],
    "vibracao": [
        "Executar análise espectral de vibração (rolamentos, desalinhamento, desbalanceamento).",
        "Verificar fixação da base, alinhamento do acoplamento e folgas.",
        "Programar inspeção/lubrificação ou troca dos rolamentos.",
    ],
    "corrente": [
        "Verificar sobrecarga mecânica na carga acoplada (bomba/compressor/ventilador).",
        "Medir corrente nas três fases; investigar desbalanceamento e conexões.",
    ],
    "tensao": [
        "Verificar a alimentação no painel (QGBT), conexões e afundamento/sobretensão de rede.",
        "Conferir a ligação do motor (220/380 V) e o contator/relé térmico.",
    ],
    "rotacao": [
        "Escorregamento elevado: verificar carga acoplada e possíveis barras do rotor trincadas.",
    ],
    "ml": [
        "Investigar a causa do desvio em relação ao baseline e acompanhar as próximas leituras.",
    ],
    "sensor": [
        "Verificar sensor, cabo e conversor de sinal; leitura fora do range físico.",
    ],
}
# categorias do guia de troubleshooting ligadas a cada grandeza
CATEGORIAS_GUIA = {
    "temperatura": ["aquecimento", "eletrico"],
    "vibracao": ["vibracao"],
    "corrente": ["rotor", "eletrico"],
    "tensao": ["eletrico"],
    "rotacao": ["rotor"],
}


@dataclass
class Ocorrencia:
    regra_id: str
    origem: str                 # 'regra' | 'ml' | 'sistema'
    tipo: str
    severidade: str
    mensagem: str
    grandeza: str | None = None
    valor: float | None = None
    referencia: str | None = None
    acoes: list[str] = field(default_factory=list)


def severidade_maxima(ocorrencias: list[Ocorrencia]) -> str | None:
    """Maior severidade entre ALERTA e CRITICO (INFO nao altera o status)."""
    sev = [o.severidade for o in ocorrencias if o.severidade in (ALERTA, CRITICO)]
    return max(sev, key=ORDEM_SEVERIDADE.get) if sev else None


class MotorRegras:
    def __init__(self, conn=None):
        self.guia: dict[str, list[dict]] = {}
        if conn is not None:
            self.carregar_guia(conn)

    def carregar_guia(self, conn):
        self.guia.clear()
        for r in conn.execute("SELECT categoria, sintoma, causa, acao FROM guia_troubleshooting").fetchall():
            self.guia.setdefault(r["categoria"], []).append(dict(r))

    # apoio
    def sugestoes(self, grandeza: str) -> list[str]:
        acoes = list(ACOES_BASE.get(grandeza, []))
        for cat in CATEGORIAS_GUIA.get(grandeza, []):
            for item in self.guia.get(cat, []):
                if item.get("acao"):
                    acoes.append(f"[guia: {item['causa'][:80].rstrip('.')}] {item['acao']}")
        return acoes

    @staticmethod
    def _fmt(v, g):
        return f"{v:.2f} {UNIDADES.get(g, '')}".strip() if isinstance(v, (int, float)) else str(v)

    # regras
    def r1_temperatura(self, leitura, ativo, ctx) -> Ocorrencia | None:
        t = leitura.get("temperatura")
        if t is None:
            return None
        limite = float(ctx.get("temp_limite_classe_c") or LIMITE_TEMP_PADRAO)
        classe = ctx.get("isolamento_letra") or "F (padrão)"
        t_alerta, t_crit = limite * FRACAO_TEMP_ALERTA, limite * FRACAO_TEMP_CRITICO
        if t < t_alerta:
            return None
        sev = CRITICO if t >= t_crit else ALERTA
        # Sprint 4: a mensagem antiga dizia "acima do limite da classe F (155 °C)" para 111,9 °C e
        # arredondava o limiar critico (111,6 -> 112). Agora diz qual limiar foi atingido, com 1 casa.
        faixa = (f"atingiu o limiar crítico ({FRACAO_TEMP_CRITICO * 100:.0f} % do limite)" if sev == CRITICO
                 else f"atingiu o limiar de alerta ({FRACAO_TEMP_ALERTA * 100:.0f} % do limite)")
        return Ocorrencia(
            "R1", "regra", "temperatura_alta", sev,
            f"Temperatura {t:.1f} °C {faixa} da classe {classe} "
            f"(limite {limite:.0f} °C; alerta >= {t_alerta:.1f} °C, crítico >= {t_crit:.1f} °C)",
            "temperatura", t, f"classe {classe}: limite {limite:.0f} °C (scraping)", self.sugestoes("temperatura"))

    def r2_vibracao(self, leitura, ativo, ctx) -> Ocorrencia | None:
        v = leitura.get("vibracao")
        if v is None:
            return None
        zona_b = float(ctx.get("vib_zona_b_max") or VIB_ZONA_B_PADRAO)
        zona_c = float(ctx.get("vib_zona_c_max") or VIB_ZONA_C_PADRAO)
        classe = ctx.get("iso10816_classe") or "I (padrão)"
        if v <= zona_b:
            return None
        sev = CRITICO if v > zona_c else ALERTA
        zona = "D (dano em curso)" if sev == CRITICO else "C (investigar / operação restrita)"
        return Ocorrencia(
            "R2", "regra", "vibracao_iso10816", sev,
            f"Vibração {v:.2f} mm/s na zona {zona} da ISO 10816 para máquina classe {classe} "
            f"(zona B até {zona_b} mm/s, zona C até {zona_c} mm/s)",
            "vibracao", v, f"ISO 10816 classe {classe}: B<={zona_b}, C<={zona_c} mm/s (scraping)",
            self.sugestoes("vibracao"))

    def r3_corrente(self, leitura, ativo, ctx) -> Ocorrencia | None:
        i, i_nom = leitura.get("corrente"), ativo.get("corrente_nom")
        if i is None or not i_nom:
            return None
        razao = i / i_nom
        if razao < CORRENTE_ALERTA:
            return None
        sev = CRITICO if razao >= CORRENTE_CRITICO else ALERTA
        carga = self.carga_estimada(leitura, ativo)
        extra = f"; carga estimada {carga:.0f} % da potência nominal" if carga else ""
        return Ocorrencia(
            "R3", "regra", "sobrecorrente", sev,
            f"Corrente {i:.1f} A = {razao * 100:.0f} % da nominal da placa ({i_nom} A){extra}",
            "corrente", i, f"In placa {i_nom} A; alerta >= {CORRENTE_ALERTA * i_nom:.1f} A, "
                            f"crítico >= {CORRENTE_CRITICO * i_nom:.1f} A", self.sugestoes("corrente"))

    def r4_tensao(self, leitura, ativo, ctx) -> Ocorrencia | None:
        v, v_nom = leitura.get("tensao"), ativo.get("tensao_nominal")
        if v is None or not v_nom:
            return None
        desvio = (v - v_nom) / v_nom
        if abs(desvio) < TENSAO_ALERTA:
            return None
        sev = CRITICO if abs(desvio) >= TENSAO_CRITICO else ALERTA
        return Ocorrencia(
            "R4", "regra", "tensao_fora_nominal", sev,
            f"Tensão {v:.1f} V = {desvio * 100:+.1f} % da nominal ({v_nom:.0f} V), "
            f"fora da zona {'B' if sev == CRITICO else 'A'} da IEC 60034-1",
            "tensao", v, f"Vn placa {v_nom:.0f} V; alerta +-{TENSAO_ALERTA * 100:.0f} %, crítico +-{TENSAO_CRITICO * 100:.0f} %",
            self.sugestoes("tensao"))

    def r5_rotacao(self, leitura, ativo, ctx) -> Ocorrencia | None:
        n, n_nom = leitura.get("rotacao"), ativo.get("rotacao_nom")
        if n is None or not n_nom:
            return None
        queda = (n_nom - n) / n_nom
        if queda < ROTACAO_ALERTA:
            return None
        sev = CRITICO if queda >= ROTACAO_CRITICO else ALERTA
        return Ocorrencia(
            "R5", "regra", "rotacao_baixa", sev,
            f"Rotação {n} rpm = queda de {queda * 100:.1f} % em relação à nominal ({n_nom} rpm), escorregamento elevado",
            "rotacao", float(n), f"rotação nominal {n_nom} rpm; alerta queda >= {ROTACAO_ALERTA * 100:.0f} %",
            self.sugestoes("rotacao"))

    def r6_r7_modelo(self, deteccao: ResultadoDeteccao, ja_cobertas: set[str]) -> list[Ocorrencia]:
        ocs = []
        for d in deteccao.desvios:
            if d.grandeza in ja_cobertas or abs(d.z) < Z_ALERTA:
                continue
            ocs.append(Ocorrencia(
                "R6", "ml", "desvio_baseline", ALERTA,
                f"{d.grandeza} = {self._fmt(d.valor, d.grandeza)} está {abs(d.z):.1f} desvios-padrão "
                f"{d.direcao} do baseline (média {self._fmt(d.media, d.grandeza)}, desvio {d.desvio_padrao:.2f})",
                d.grandeza, d.valor, f"baseline: média {d.media:.2f}, desvio {d.desvio_padrao:.2f}, |z| >= {Z_ALERTA}",
                self.sugestoes(d.grandeza) or self.sugestoes("ml")))
        if deteccao.anomalia_multivariada and not ocs and not ja_cobertas:
            ocs.append(Ocorrencia(
                "R7", "ml", "padrao_atipico", INFO,
                f"IsolationForest classificou a combinação das grandezas como atípica "
                f"(score {deteccao.score_isolation})", None, None,
                f"IsolationForest score {deteccao.score_isolation}", self.sugestoes("ml")))
        return ocs

    @staticmethod
    def ocorrencia_leitura_invalida(leitura: dict) -> Ocorrencia:
        return Ocorrencia("R0", "sistema", "sensor_invalido", INFO,
                          f"Leitura fora do range físico (possível falha de sensor): {leitura.get('observacao')}",
                          None, None, "ranges da Sprint 1", list(ACOES_BASE["sensor"]))

    # apoio a decisao
    @staticmethod
    def carga_estimada(leitura: dict, ativo: dict) -> float | None:
        """Carga em % da potencia nominal: P_in = raiz(3)*V*I*FP e P_saida = P_in*rendimento."""
        try:
            v, i = leitura.get("tensao"), leitura.get("corrente")
            fp, eta, p_nom = ativo.get("fator_potencia"), ativo.get("rendimento"), ativo.get("potencia_kw")
            if None in (v, i, fp, eta, p_nom) or not p_nom:
                return None
            p_in_kw = math.sqrt(3) * v * i * fp / 1000
            return round(p_in_kw * eta / p_nom * 100, 1)
        except (TypeError, ValueError):
            return None

    # ciclo
    def avaliar(self, leitura: dict, ativo: dict, ctx: dict, deteccao: ResultadoDeteccao) -> list[Ocorrencia]:
        ocorrencias: list[Ocorrencia] = []
        for regra in (self.r1_temperatura, self.r2_vibracao, self.r3_corrente, self.r4_tensao, self.r5_rotacao):
            try:
                oc = regra(leitura, ativo, ctx)
                if oc:
                    ocorrencias.append(oc)
            except Exception as e:
                # dado faltando em uma regra nao bloqueia as outras
                log.error(f"{ativo.get('tag')}: regra {regra.__name__} falhou: {e}")
        try:
            cobertas = {o.grandeza for o in ocorrencias if o.grandeza}
            ocorrencias.extend(self.r6_r7_modelo(deteccao, cobertas))
        except Exception as e:
            log.error(f"{ativo.get('tag')}: regras do modelo falharam: {e}")
        return ocorrencias
