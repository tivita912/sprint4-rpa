# Digital Twin Forzy - RPA | Versão final (Sprint 4)

Plataforma de monitoramento e manutenção preditiva de motores elétricos industriais, desenvolvida na disciplina de AI for RPA (desafio Forzy). Este repositório reúne a solução final: as automações das Sprints 1 a 3 consolidadas, com execução em Docker, testes automatizados e integração contínua.

**Integrantes:** Bruno Lanchariche Fitipaldi Lopes (RM 564129) - Gustavo Civita Gonçalves (RM 561932) - Rafael de Paiva Ramos (RM 563978) - Thiago Santana Danyluk (RM 562286)

**Documentação final:** [`docs/RELATORIO_SPRINT4.md`](docs/RELATORIO_SPRINT4.md) (também em [PDF](docs/RELATORIO_SPRINT4.pdf)). Os relatórios das sprints anteriores estão em [`docs/sprints_anteriores/`](docs/sprints_anteriores/).

| Sprint | Entrega | Repositório original |
|---|---|---|
| 1 | Coleta, validação, persistência histórica e logs | [sprint1-rpa](https://github.com/tivita912/sprint1-rpa) |
| 2 | Placa > cadastro, associação ativo-TAG-localização, interface | [sprint2-rpa-fiap](https://github.com/tivita912/sprint2-rpa-fiap) |
| 3 | Web scraping, detector de anomalias, motor de regras, eventos, status e sugestões | [sprint3-rpa](https://github.com/tivita912/sprint3-rpa) |
| 4 | Consolidação, Docker, 75 testes, integração contínua, avaliação do detector e correções | este repositório |

---

## Como executar

### Opção A - Python (um comando)

```bash
pip install -r requirements.txt
python executar_pipeline.py --offline     # scraping (snapshots) -> cadastro/baseline -> contexto -> simulação -> bot
```

Depois abra `interface-web/index.html` no navegador. Sem `--offline`, o robô de scraping tenta as páginas reais primeiro.

### Opção B - Docker

```bash
docker compose run --rm testes        # suíte de testes automatizados
docker compose run --rm pipeline      # demonstração completa de uma vez
docker compose up simulador bot       # modo contínuo (simulador a cada 5 s, bot a cada 10 s); Ctrl+C para parar
```

`data/`, `logs/` e `interface-web/` são montados na pasta do projeto, então a interface gerada pelo container abre direto no navegador.

### Opção C - passo a passo (modo contínuo, sem Docker)

```bash
python -m scraping.scraper --offline      # 1) robô de scraping
python -m rpa.seed_base --reset           # 2) cadastro + 24 h de baseline + treino do modelo
python -m scraping.enriquecimento         # 3) contexto técnico (placa x dados externos)
python -m rpa.simulador_ocorrencias       # 4) terminal A: sensores simulados
python -m rpa.rpa_ocorrencias             # 5) terminal B: bot de ocorrências
```

### Opção D - Google Colab

[`notebooks/digital_twin_colab.ipynb`](notebooks/digital_twin_colab.ipynb) clona este repositório, roda os testes e executa os mesmos scripts, mostrando as tabelas do banco e a interface. Ele está salvo com as saídas de uma execução completa, então dá para conferir os resultados sem executar.

---

## Testes e avaliação (Sprint 4)

```bash
pip install -r requirements-dev.txt
python -m pytest -q                        # 75 testes (usam pasta temporária, não alteram data/ nem scraping/saida/)
python avaliacao/avaliar_deteccao.py       # falso alarme em operação normal + antecedência do modelo em 5 sementes
python avaliacao/verificar_interface.py    # opcional: confere a interface no navegador (requer playwright)
```

O workflow [`.github/workflows/testes.yml`](.github/workflows/testes.yml) roda os testes e o pipeline a cada push, no Python 3.11 e dentro do container. As saídas usadas na documentação estão em [`docs/evidencias/`](docs/evidencias/).

## O que mudou depois da Sprint 3

- Repositório único com o código consolidado e os relatórios das três sprints.
- `Dockerfile` e `docker-compose.yml` (a Sprint 1 tinha Docker; a Sprint 3 não).
- 75 testes automatizados e integração contínua com GitHub Actions.
- Correção: os cards de sensor da interface ficavam sempre verdes, mesmo em nível crítico.
- Correção: a mensagem da regra R1 dizia "acima do limite da classe F (155 °C)" para 111,9 °C.
- Busca por TAG (requisito da Sprint 2) de volta na interface, com seleção pelo clique na planta.
- Avaliação do detector fora do cenário de demonstração (`avaliacao/avaliar_deteccao.py`).
- Evidência executada versionada (feedback da Sprint 3): cópia do banco em `docs/evidencias/monitor.db` e notebook salvo com as saídas.
- Caminhos de saída configuráveis por variável de ambiente (`FORZY_DATA_DIR`, `FORZY_LOG_DIR`, `FORZY_SCRAPING_SAIDA`, `FORZY_INTERFACE_DADOS`), com o mesmo padrão de antes.

Regras, limiares, modelo, simulador e banco não mudaram: o pipeline reproduz os números da Sprint 3 (28 eventos, 6 mudanças de status), o que é garantido por teste.

## Arquitetura

```
sensor_raw.csv --> coletor (checkpoint) --> validação (ranges S1) --> medicoes
                                                  |
                                                  v
                      detector_anomalias (baseline z-score + IsolationForest)
                                                  | desvios
                                                  v
       placa (S2) + contexto_tecnico (scraping S3) --> motor_regras (R0..R7)
                                                  |
                            +---------------------+---------------------+
                            v                     v                     v
                     eventos (log)      status (NORMAL/ALERTA/CRITICO)  ações sugeridas
                                                  |
                                                  v
                             exportar_estado -> interface-web/dados.js -> index.html
```

| Regra | Cruzamento | ALERTA | CRÍTICO |
|---|---|---|---|
| R1 | temperatura x limite da classe de isolamento (scraping) | >= 60 % do limite (93 °C) | >= 72 % (111,6 °C) |
| R2 | vibração x zonas ISO 10816 da classe do motor (scraping) | zona C (> 1,8 mm/s) | zona D (> 4,5 mm/s) |
| R3 | corrente x In da placa (+ carga estimada) | >= 110 % In | >= 125 % In |
| R4 | tensão x Vn da placa | desvio >= 5 % | desvio >= 10 % |
| R5 | rotação x nominal | queda >= 3 % | queda >= 6 % |
| R6 | desvio do baseline (\|z\| >= 3), origem `ml` | ALERTA | - |
| R7 | padrão multivariado atípico (IsolationForest), origem `ml` | INFO | - |
| R0 | leitura fora do range físico (falha de sensor) | INFO | - |

## Estrutura

```
sprint4-rpa/
├── executar_pipeline.py, requirements.txt, requirements-dev.txt, pytest.ini
├── Dockerfile, docker-compose.yml, .github/workflows/testes.yml
├── scraping/          # robô de scraping, parsers, enriquecimento, snapshots e saídas (evidência)
├── rpa/               # coletor, validação, banco, seed, detector, regras, status, bot, exportação
├── interface-web/     # painel (lê dados.js gerado pelo bot)
├── tests/             # 75 testes automatizados
├── avaliacao/         # avaliação do detector e verificação da interface
├── notebooks/         # execução no Google Colab
├── docs/              # relatório final (MD/PDF), imagens, evidências e relatórios anteriores
├── data/, logs/       # gerados na execução (fora do versionamento)
```

## Tecnologias

Python 3.11, SQLite, `schedule`, `requests` + `beautifulsoup4`, `numpy` + `scikit-learn`, HTML/JavaScript sem servidor, `pytest`, Docker, GitHub Actions.
