"""
Bot RPA do ciclo de eventos (Sprint 3, Pilar 2).

E a automacao central da sprint. A cada ciclo (agendado com schedule, como nas
Sprints 1 e 2) o bot:

  1. coleta as leituras novas do CSV (coletor da Sprint 1, com checkpoint);
  2. valida cada leitura nos ranges fisicos (Sprint 1) e grava em medicoes;
  3. consulta o modelo (detector_anomalias) e recebe os desvios do baseline;
  4. aplica o motor de regras cruzando leitura x placa x contexto do scraping
     x desvios do modelo, gerando ocorrencias com severidade e acoes sugeridas;
  5. registra os alertas em eventos, sem repetir o mesmo alerta a cada 5 s
     (janela de COOLDOWN_EVENTO_S por ativo/tipo/severidade);
  6. atualiza o status do ativo (status_ativo) e grava status_historico;
  7. exporta o estado pra interface (exportar_estado -> interface-web/dados.js).

Cada ciclo e cada leitura rodam em try/except: uma leitura ruim ou uma falha
pontual nao derrubam o bot (mesma ideia da Sprint 1).

Uso:
    python -m rpa.rpa_ocorrencias               # continuo (ciclo a cada 10 s)
    python -m rpa.rpa_ocorrencias --uma-vez     # processa o que tem no CSV e encerra
    python -m rpa.rpa_ocorrencias --intervalo 5
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rpa import coletor, database as db, exportar_estado, normalizers as nz, status_ativo
from rpa.config import configurar_logging
from rpa.detector_anomalias import DetectorAnomalias
from rpa.motor_regras import MotorRegras, Ocorrencia, severidade_maxima

log = configurar_logging("rpa_ocorrencias")

INTERVALO_PADRAO = 10          # segundos entre ciclos (igual a Sprint 1)
COOLDOWN_EVENTO_S = 60         # mesmo (tag, tipo, severidade) so e regravado depois dessa janela


class BotOcorrencias:
    def __init__(self, exportar: bool = True):
        db.inicializar()
        self.exportar = exportar
        self.ultimo_evento: dict[tuple, datetime] = {}
        self.ativos: dict[str, dict] = {}
        self.contextos: dict[str, dict] = {}
        with db.conectar() as conn:
            self.detector = DetectorAnomalias(conn)
            self.regras = MotorRegras(conn)
            self._recarregar_ativos(conn)
        log.info(f"Bot de ocorrências pronto: {len(self.ativos)} ativo(s), "
                 f"baseline para {len(self.detector.baselines)}, "
                 f"IsolationForest para {len(self.detector.modelos)}, "
                 f"guia de troubleshooting com {sum(len(v) for v in self.regras.guia.values())} item(ns)")

    def _recarregar_ativos(self, conn):
        self.ativos = {a["tag"]: a for a in db.listar_ativos(conn)}
        self.contextos = {tag: db.contexto_do_ativo(conn, a["id"]) for tag, a in self.ativos.items()}

    # persistencia
    @staticmethod
    def _persistir_medicao(conn, ativo: dict, reg: dict) -> int:
        cur = conn.execute(
            "INSERT INTO medicoes (ativo_id, tag, ts, tensao, corrente, temperatura, rotacao, vibracao, "
            "valido, observacao, processado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (ativo["id"], ativo["tag"], reg["timestamp"], reg.get("tensao"), reg.get("corrente"),
             reg.get("temperatura"), reg.get("rotacao"), reg.get("vibracao"),
             1 if reg["valido"] else 0, reg.get("observacao"), datetime.now().isoformat(timespec="seconds")))
        return cur.lastrowid

    def _registrar_evento(self, conn, ativo: dict, medicao_id: int, ts: str, oc: Ocorrencia) -> int | None:
        chave = (ativo["tag"], oc.tipo, oc.severidade)
        try:
            ts_dt = datetime.fromisoformat(ts)
        except ValueError:
            ts_dt = datetime.now()
        ultimo = self.ultimo_evento.get(chave)
        if ultimo and (ts_dt - ultimo).total_seconds() < COOLDOWN_EVENTO_S:
            return None                                          # repetido dentro da janela, nao regrava
        self.ultimo_evento[chave] = ts_dt
        cur = conn.execute(
            "INSERT INTO eventos (ts, ativo_id, tag, medicao_id, origem, regra_id, tipo, grandeza, valor, "
            "referencia, severidade, mensagem, acoes_sugeridas) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ts, ativo["id"], ativo["tag"], medicao_id, oc.origem, oc.regra_id, oc.tipo, oc.grandeza, oc.valor,
             oc.referencia, oc.severidade, oc.mensagem, json.dumps(oc.acoes, ensure_ascii=False)))
        nivel = {"INFO": log.info, "ALERTA": log.warning, "CRITICO": log.error}[oc.severidade]
        nivel(f"{ativo['tag']}: [{oc.severidade}] {oc.regra_id} {oc.tipo}: {oc.mensagem}")
        return cur.lastrowid

    # uma leitura
    def processar_registro(self, conn, registro: dict) -> dict:
        tag = (registro.get("tag") or "").strip().upper()
        ativo = self.ativos.get(tag)
        if not ativo:
            log.warning(f"Registro com TAG desconhecida ignorado: {tag!r}")
            return {"tag": tag, "ignorado": True}

        reg = nz.validar_registro(registro)
        medicao_id = self._persistir_medicao(conn, ativo, reg)

        if reg["valido"]:
            deteccao = self.detector.avaliar(tag, reg)
            ocorrencias = self.regras.avaliar(reg, ativo, self.contextos.get(tag, {}), deteccao)
        else:
            ocorrencias = [self.regras.ocorrencia_leitura_invalida(reg)]

        ids = [self._registrar_evento(conn, ativo, medicao_id, reg["timestamp"], oc) for oc in ocorrencias]
        ids_gravados = [i for i in ids if i]

        novo, seq, motivo = status_ativo.decidir_status(ativo.get("status"), ativo.get("leituras_normais_seq") or 0,
                                                        ocorrencias)
        mudou = status_ativo.aplicar_status(conn, ativo, novo, seq, motivo, reg["timestamp"],
                                            ids_gravados[0] if ids_gravados else None)
        if ids_gravados:
            conn.execute(f"UPDATE eventos SET status_resultante=? WHERE id IN ({','.join('?' * len(ids_gravados))})",
                         (novo, *ids_gravados))
        return {"tag": tag, "valido": reg["valido"], "ocorrencias": len(ocorrencias),
                "eventos_gravados": len(ids_gravados), "severidade": severidade_maxima(ocorrencias),
                "status": novo, "status_mudou": mudou}

    # um ciclo
    def ciclo(self) -> dict:
        resumo = {"lidos": 0, "validos": 0, "eventos": 0, "mudancas_status": 0, "erros": 0}
        try:
            log.info("Iniciando ciclo de ocorrências")
            registros = coletor.coletar_novos_registros()
            if not registros:
                log.info("Nenhum registro novo, ciclo encerrado")
                return resumo
            with db.conectar() as conn:
                self._recarregar_ativos(conn)
                for r in registros:
                    try:
                        res = self.processar_registro(conn, r)
                    except Exception as e:
                        # uma leitura ruim nao derruba o ciclo
                        resumo["erros"] += 1
                        log.error(f"Falha ao processar registro {r}: {e}")
                        continue
                    if res.get("ignorado"):
                        continue
                    resumo["lidos"] += 1
                    resumo["validos"] += 1 if res["valido"] else 0
                    resumo["eventos"] += res["eventos_gravados"]
                    resumo["mudancas_status"] += 1 if res["status_mudou"] else 0
                if self.exportar:
                    exportar_estado.exportar(conn)
            log.info(f"Ciclo finalizado: {resumo['lidos']} leituras ({resumo['validos']} válidas), "
                     f"{resumo['eventos']} evento(s) gravado(s), {resumo['mudancas_status']} mudança(s) de status"
                     + (", interface atualizada" if self.exportar else ""))
        except Exception as e:
            # se o ciclo falhar, registra e o bot continua
            resumo["erros"] += 1
            log.error(f"Ciclo falhou, bot segue ativo: {e}")
        return resumo

    def rodar(self, intervalo: int = INTERVALO_PADRAO):
        log.info(f"Bot de ocorrências ativo, ciclo a cada {intervalo}s. Ctrl+C para parar.")
        self.ciclo()
        try:
            import schedule                                    # mesma biblioteca das Sprints 1 e 2
            schedule.every(intervalo).seconds.do(self.ciclo)
            while True:
                schedule.run_pending()
                time.sleep(1)
        except ImportError:
            while True:
                time.sleep(intervalo)
                self.ciclo()
        except KeyboardInterrupt:
            log.info("Bot encerrado.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="RPA do ciclo de eventos: detecção, alertas e status (Sprint 3)")
    ap.add_argument("--uma-vez", action="store_true", help="processa o CSV uma vez e encerra")
    ap.add_argument("--intervalo", type=int, default=INTERVALO_PADRAO, help="segundos entre ciclos")
    ap.add_argument("--sem-exportar", action="store_true", help="não gera interface-web/dados.js")
    args = ap.parse_args(argv)
    try:
        bot = BotOcorrencias(exportar=not args.sem_exportar)
    except Exception as e:
        log.error(f"Bot não pôde iniciar: {e}")
        return 2
    if args.uma_vez:
        r = bot.ciclo()
        return 0 if r["erros"] == 0 else 1
    bot.rodar(args.intervalo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
