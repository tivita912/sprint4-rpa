# SPRINT 4 - RPA

**Integrantes:**  
Bruno Lanchariche Fitipaldi Lopes - RM 564129  
Gustavo Civita Gonçalves - RM 561932  
Rafael de Paiva Ramos - RM 563978  
Thiago Santana Danyluk - RM 562286
{: .integrantes }

## 1. Apresentação

Este documento consolida a solução desenvolvida pelo grupo ao longo da disciplina de AI for RPA dentro do desafio Forzy, cujo objetivo é construir uma plataforma de monitoramento e manutenção preditiva de motores elétricos industriais na forma de um Digital Twin. A solução foi construída em três sprints de desenvolvimento. Na Sprint 1 estruturamos o fluxo de dados do ativo, com coleta automatizada, validação por faixas, persistência histórica e logs. Na Sprint 2 contextualizamos o ativo na planta, com o cadastro a partir dos dados da placa, a associação entre ativo, TAG e localização e uma interface de navegação. Na Sprint 3 a plataforma entrou na fase analítica, com um robô de web scraping para dados técnicos externos e uma automação que detecta desvios, registra alertas, atualiza o estado de saúde do motor e sugere ações iniciais de manutenção.

O enunciado desta sprint pede a evolução da solução desde a Sprint 3 até a versão final. A Sprint 3 foi a última entrega com desenvolvimento de funcionalidades, publicada em 30/08/2026. Depois dela o grupo não acrescentou novas automações. O trabalho realizado entre a Sprint 3 e a versão final concentrou-se em consolidar e verificar o que já existia: reunimos as três sprints em um repositório único, voltamos a oferecer execução em containers (que existia na Sprint 1 e não acompanhou a Sprint 3), criamos uma suíte de testes automatizados com integração contínua e medimos o comportamento do detector fora do cenário de demonstração. A verificação revelou dois defeitos da Sprint 3, que foram corrigidos, e a consolidação mostrou que a busca por TAG, exigida na Sprint 2, não estava na interface final, o que também foi corrigido. Também atendemos aos pontos levantados nos feedbacks das sprints anteriores, em especial a entrega do banco e do notebook com a execução salva, apontada na Sprint 3.

O documento apresenta a solução consolidada (seção 2), o comparativo entre a Sprint 3 e a versão final com as evidências de cada mudança e o atendimento aos feedbacks (seção 3), os resultados obtidos (seção 4), os diferenciais (seção 5), as pendências e limitações (seção 6) e as melhorias futuras, incluindo uma proposta de evolução adicional (seção 7).

## 2. Documentação Final da Solução

### 2.1 Objetivos

O objetivo geral da solução é automatizar, com conceitos de RPA, o ciclo de vida dos dados de um motor industrial: da leitura dos sensores e da placa até a decisão operacional, sem intervenção manual e com rastreabilidade. Cada sprint contribuiu com uma parte desse objetivo, e a versão final reúne todas elas em um único fluxo.

| Sprint | Objetivo | Principal entrega que permanece na versão final |
|---|---|---|
| 1 | Coletar, validar, registrar e atualizar os dados do ativo | Coletor incremental com checkpoint, validação por faixas com a flag `valido`, banco `monitor.db`, logs |
| 2 | Representar o ativo na planta e associá-lo à TAG e à localização | Normalização da placa, cadastro idempotente por TAG, hierarquia planta > área > ativo, trilha de auditoria |
| 3 | Integrar inteligência e regras para responder a anomalias | Robô de scraping, contexto técnico por motor, detector de anomalias, motor de regras, eventos, status e sugestões |
| 4 | Consolidar, verificar e documentar | Repositório único, Docker, 75 testes automatizados, integração contínua, avaliação do detector e correções |

### 2.2 Arquitetura final

A arquitetura manteve o princípio adotado desde a Sprint 1: cada bloco é independente e se comunica com os demais por um único ponto (arquivo ou banco). O simulador e o bot se comunicam pelo CSV de sensores; o robô de scraping e o bot, pelo banco; o bot e a interface, pelo arquivo `dados.js`. A versão final acrescenta uma camada de verificação que executa todos os blocos de forma automática.

```
 COLETA EXTERNA (Sprint 3)              SENSORES (Sprints 1 e 3)
 +-------------------------+            +------------------------------+
 | 5 fontes web            |            | simulador_ocorrencias.py     |
 | scraper.py + parsers.py |            | data/sensor_raw.csv          |
 | snapshot em cache_html/ |            +--------------|---------------+
 +------------|------------+                           | a cada 5 s
              v                                        v
 +-------------------------+            +------------------------------+
 | enriquecimento.py       |            | BOT rpa_ocorrencias.py       |
 | placa (S2) x tabelas    |            |  coletor + validação     S1  |
 +------------|------------+            |  detector (baseline+IF)  S3  |
              |  contexto_tecnico       |  motor de regras R0..R7  S3  |
              +-----------------------> |  eventos + status        S3  |
                                        +--------------|---------------+
 CADASTRO (Sprint 2)                                   |
 +-------------------------+                           v
 | rpa/placas/*.json       |  upsert por TAG  +---------------------+
 | normalizers.py          | ---------------> | data/monitor.db     |
 +-------------------------+                  | (SQLite, 12 tabelas)|
                                              +----------|----------+
                                                         v  dados.js a cada ciclo
 VERIFICAÇÃO (Sprint 4)                       +---------------------+
 +-------------------------+                  | interface-web/      |
 | tests/ (pytest, 75)     |                  | planta, busca por   |
 | avaliacao/ (detector)   |                  | TAG, cards, eventos |
 | Docker + GitHub Actions |                  +---------------------+
 +-------------------------+
```

### 2.3 Componentes e responsabilidades

| Componente | Responsabilidade | Origem |
|---|---|---|
| `rpa/coletor.py` | Lê apenas as linhas novas do CSV, guardando a posição em `checkpoint.txt` | Sprint 1 |
| `rpa/normalizers.py` | Valida cada leitura nas faixas físicas e normaliza os campos da placa (cv/kW, tensão dupla, formato pt-BR) | Sprints 1 e 2 |
| `rpa/database.py` | Esquema do banco, migração idempotente e trilha de auditoria | Sprints 1 a 3 |
| `rpa/seed_base.py` | Cadastra os motores a partir da placa, gera 24 h de operação normal e treina o modelo | Sprints 2 e 3 |
| `scraping/scraper.py`, `parsers.py`, `fontes.py` | Navega nas fontes, salva o HTML, extrai as tabelas e gera JSON/CSV | Sprint 3 |
| `scraping/enriquecimento.py` | Cruza a placa com os dados externos e grava o contexto técnico de cada motor | Sprint 3 |
| `rpa/detector_anomalias.py` | Baseline estatístico (z-score) e IsolationForest por motor | Sprint 3 |
| `rpa/motor_regras.py` | Regras R0 a R7, mensagens, referências e ações sugeridas | Sprint 3 (mensagem de R1 corrigida na Sprint 4) |
| `rpa/status_ativo.py` | Máquina de estados Normal, Alerta e Crítico com histerese | Sprint 3 |
| `rpa/rpa_ocorrencias.py` | Bot que executa o ciclo completo a cada 10 s | Sprint 3 |
| `rpa/exportar_estado.py` e `interface-web/index.html` | Exportação do estado e painel que se atualiza sozinho | Sprints 2 e 3 (busca por TAG e cores corrigidas na Sprint 4) |
| `tests/`, `avaliacao/`, `Dockerfile`, `docker-compose.yml`, `.github/workflows/` | Testes, avaliação, execução em container e integração contínua | Sprint 4 |

### 2.4 Principais funcionalidades

A coleta e a validação são automáticas: o bot lê as leituras novas a cada ciclo, valida cada grandeza nas faixas definidas na Sprint 1 e grava tudo, inclusive as leituras inválidas, que recebem `valido = 0` e uma observação. O cadastro do motor é feito a partir do arquivo com os dados extraídos da placa, que são normalizados e gravados por TAG sem duplicar registros, com vínculo à área da planta e registro na auditoria.

O robô de scraping coleta cinco fontes públicas (classes de isolamento, grau de proteção IP, rendimento mínimo IE3, zonas de vibração da ISO 10816 e um guia de troubleshooting) e transforma essas tabelas no contexto técnico de cada motor: limite térmico da classe de isolamento, zonas de vibração da classe da máquina, rendimento mínimo IE3 e significado do grau de proteção. Esse contexto parametriza as regras, de modo que os limites não ficam fixos no código.

A cada leitura válida, o detector compara os valores com o comportamento normal aprendido e o motor de regras cruza a leitura com a placa, o contexto técnico e o resultado do modelo. As ocorrências viram eventos no log histórico, o status do motor é atualizado automaticamente e as ações sugeridas combinam recomendações da regra com itens do guia coletado. A interface mostra a planta com cada motor colorido pelo status, a busca por TAG, os cards com os sensores e seus limites, as tendências recentes, as ações sugeridas, o log de eventos, o histórico de status e as fontes coletadas.

### 2.5 Modelo de dados

O banco `data/monitor.db` reúne doze tabelas. Nenhuma tabela das sprints anteriores foi removida ou recriada; as novas entraram por `CREATE TABLE IF NOT EXISTS` e as colunas de status por `ALTER TABLE` condicional.

| Tabelas | Conteúdo | Origem |
|---|---|---|
| `ativos`, `medicoes` | Cadastro do motor e histórico de leituras com a flag `valido` | Sprint 1 |
| `plantas`, `areas`, `placa_extracoes`, `log_auditoria` | Hierarquia da planta, extrações de placa e auditoria | Sprint 2 |
| `scraping_coletas`, `contexto_tecnico`, `guia_troubleshooting` | Execuções do robô, contexto por motor e guia de manutenção | Sprint 3 |
| `baselines`, `eventos`, `status_historico` | Comportamento esperado, alertas e mudanças de status | Sprint 3 |

### 2.6 Tecnologias utilizadas

| Componente | Tecnologia | Versão |
|---|---|---|
| Automações, scraping e modelo | Python | 3.11 (imagem Docker e integração contínua) |
| Banco de dados | SQLite (módulo `sqlite3`) | nativo |
| Agendamento dos bots | `schedule` | 1.2.2 |
| Navegação e extração web | `requests` e `beautifulsoup4` | 2.31+ / 4.12+ |
| Modelo de anomalias | `scikit-learn` (IsolationForest) e `numpy` | 1.4+ / 1.26+ |
| Interface | HTML e JavaScript sem servidor | - |
| Testes automatizados | `pytest` | 8+ |
| Execução reprodutível | Docker e Docker Compose | atual |
| Integração contínua | GitHub Actions | - |
| Execução em notebook | Google Colab (`notebooks/digital_twin_colab.ipynb`) | - |

### 2.7 Como executar

A forma mais curta é `pip install -r requirements.txt` seguido de `python executar_pipeline.py --offline`, que executa as cinco etapas em sequência e gera a interface em `interface-web/index.html`. Com Docker, `docker compose run --rm testes` executa a suíte de testes, `docker compose run --rm pipeline` executa a demonstração completa e `docker compose up simulador bot` reproduz o modo contínuo mostrado no vídeo da Sprint 3. O notebook do Colab clona o repositório final, executa os testes e os mesmos scripts. O passo a passo completo está no `README.md`.

## 3. Comparativo de Evolução: Sprint 3 x Versão Final

### 3.1 Linha do tempo

| Entrega | Data | Repositório | Conteúdo |
|---|---|---|---|
| Sprint 1 | 10/05/2026 | `sprint1-rpa` | Coleta, validação, persistência, logs e Docker |
| Sprint 2 | 21/06/2026 | `sprint2-rpa-fiap` | Associação placa > cadastro e interface de navegação |
| Sprint 3 | 30/08/2026 | `sprint3-rpa` | Scraping, detector, regras, eventos, status e interface ao vivo |
| Versão final | 26/11/2026 | `sprint4-rpa` | Consolidação, Docker, testes, integração contínua, avaliação e correções |

### 3.2 Avanços realizados após a Sprint 3

| Item | Sprint 3 | Versão final | Evidência |
|---|---|---|---|
| Repositório | Três repositórios separados; o da Sprint 2 continha apenas os scripts de RPA | Repositório único com o código consolidado e os relatórios das três sprints | `docs/sprints_anteriores/` |
| Execução em container | Não havia (existia só na Sprint 1) | `Dockerfile` e `docker-compose.yml` com cinco serviços | seção 4.3 |
| Testes automatizados | Nenhum | 75 testes em 7 arquivos | `docs/evidencias/testes_pytest.txt` |
| Integração contínua | Não havia | Workflow que roda testes e pipeline no Python 3.11 e dentro do container a cada push | `.github/workflows/testes.yml` |
| Cores dos cards de sensor | Sempre verdes, mesmo em nível crítico | Cor e barra pelo nível de cada grandeza | Figuras 1 e 2 |
| Mensagem da regra R1 | Dizia "acima do limite da classe F (155 °C)" para 111,9 °C | Informa qual limiar foi atingido, com uma casa decimal | `docs/evidencias/logs/execucao.log` |
| Busca por TAG | Ausente da interface final | Campo de busca e seleção pelo clique na planta | Figura 3 e `docs/evidencias/verificacao_interface.json` |
| Avaliação do detector | Uma execução de demonstração | Cenário normal com 900 leituras e cenário de degradação com 5 sementes | `docs/evidencias/avaliacao_deteccao.json` |
| Caminhos de saída | Fixos | Configuráveis por variável de ambiente, padrão inalterado | `rpa/config.py` |
| Evidência executada | Banco e notebook entregues sem a execução salva | Cópia do banco da execução de evidência e notebook salvo com as saídas de uma execução completa | `docs/evidencias/monitor.db` e `notebooks/digital_twin_colab.ipynb` |
| Notebook | Clonava o repositório da Sprint 3 | Clona o repositório final, executa os testes e todas as etapas | `notebooks/digital_twin_colab.ipynb` |

### 3.3 Repositório único

O código da Sprint 3 já incorporava os módulos das Sprints 1 e 2 (coletor, validação, normalização da placa e cadastro por TAG), mas as entregas estavam espalhadas em três repositórios. Além disso, o feedback da Sprint 2 apontou que nem todas as referências da documentação estavam no projeto: o repositório daquela sprint continha os scripts de RPA, mas não a interface nem a documentação citadas no relatório. O repositório final reúne o código consolidado, os relatórios das três sprints em PDF, as evidências de execução e a documentação desta sprint, e passa a ser o ponto único de consulta da solução.

### 3.4 Banco e notebook com a execução salva

O feedback da Sprint 3 observou que o banco e o notebook foram entregues sem a execução salva, de modo que a evidência do Pilar 2 ficava apenas na captura de tela e no relatório. Na versão final, `docs/evidencias/monitor.db` é a cópia do banco gerado na execução de evidência (3 ativos, 1.044 medições, 42 chaves de contexto, 28 eventos e 6 mudanças de status), acompanhada do CSV de sensores que o alimentou (`docs/evidencias/sensor_raw.csv`) e dos logs dessa mesma execução. O notebook `notebooks/digital_twin_colab.ipynb` está versionado com as saídas de uma execução completa: testes, coleta, contexto técnico, baseline, ciclo de eventos, tabelas do banco, gráficos, log e interface. Assim, o resultado pode ser conferido abrindo os arquivos, sem precisar executar nada. A pasta `data/` continua fora do versionamento, como nas sprints anteriores, para que cada execução parta de um estado limpo.

### 3.5 Execução em container

A Sprint 1 atendia ao requisito de execução reprodutível com Docker, mas a Sprint 3 não trazia esses arquivos. A versão final usa uma única imagem baseada em `python:3.11-slim` e cinco serviços no Compose: `testes`, `pipeline`, `preparar`, `simulador` e `bot`. As pastas `data/`, `logs/` e `interface-web/` são montadas no computador do usuário, de modo que o banco e a interface gerados dentro do container ficam disponíveis na pasta do projeto.

### 3.6 Testes automatizados e integração contínua

Nenhuma sprint anterior tinha testes. A suíte criada cobre validação, normalização, coletor, scraping, enriquecimento, regras, status e o pipeline de ponta a ponta (seção 4.2). Para que os testes não alterem os dados reais nem as evidências versionadas da coleta, os caminhos de saída passaram a aceitar variáveis de ambiente; sem elas, o comportamento é exatamente o das sprints anteriores. O workflow do GitHub Actions executa a suíte e o pipeline a cada push, tanto diretamente no Python 3.11 quanto dentro do container.

### 3.7 Correção das cores dos cards de sensor

Ao conferir a interface para os testes, identificamos que a função que define o nível de cada sensor recebia o conjunto completo de limites em vez dos limites da grandeza. Com isso, o nível calculado era sempre "normal" e todos os valores apareciam em verde, mesmo com a temperatura do MOTOR-001 em 113,8 °C e a vibração do MOTOR-002 em 5,17 mm/s, ambas em nível crítico. A captura publicada na Sprint 3 mostra o defeito (Figura 1). O status do motor, o log e as tendências estavam corretos; o erro ficava restrito à cor dos cards. A Figura 2 mostra os mesmos valores após a correção.

![Figura 1 - Cards de sensor na Sprint 3: valores críticos exibidos em verde](img/cards_sprint3.png)

Figura 1 - Interface da Sprint 3: 113,8 °C e 5,17 mm/s aparecem em verde, e a mensagem da regra R1 diz "acima do limite da classe F (155 °C)" para 111,9 °C.
{: .legenda }

![Figura 2 - Cards de sensor na versão final](img/cards_final.png)

Figura 2 - Versão final: temperatura e vibração em vermelho (crítico), corrente em amarelo (alerta) e mensagem da regra R1 corrigida.
{: .legenda }

### 3.8 Correção da mensagem da regra R1

A regra de temperatura dispara o nível crítico em 72 % do limite da classe de isolamento, ou seja, 111,6 °C para a Classe F. A mensagem anterior informava a temperatura "acima do limite da classe F (155 °C)" e arredondava o limiar para 112 °C, o que confundia o operador: uma leitura de 111,9 °C não está acima de 155 °C e parecia estar abaixo do limiar mostrado. A mensagem passou a dizer qual limiar foi atingido, por exemplo "Temperatura 111.9 °C atingiu o limiar crítico (72 % do limite) da classe F (limite 155 °C; alerta >= 93.0 °C, crítico >= 111.6 °C)". A lógica da regra não mudou.

### 3.9 Busca por TAG

A Sprint 2 exigia localizar o equipamento pela TAG, e a interface daquela sprint tinha essa busca. A interface da Sprint 3 foi refeita para exibir o ciclo de eventos e não manteve o recurso, e o código da interface da Sprint 2 não estava versionado. A versão final acrescentou à interface atual um campo de busca que filtra a planta, os cards, o log de eventos e o histórico de status, e permite selecionar um motor clicando nele na planta. O filtro continua aplicado durante a recarga automática a cada 5 s (Figura 3).

![Figura 3 - Busca por TAG na versão final](img/busca_tag.png)

Figura 3 - Busca pela TAG MOTOR-002: os demais motores ficam esmaecidos na planta e só o card do motor buscado é exibido.
{: .legenda }

### 3.10 Avaliação do detector

A Sprint 3 mostrou o comportamento do bot em uma única execução preparada para a demonstração. O script `avaliacao/avaliar_deteccao.py` mede o mesmo bot em operação normal e em cinco variações do cenário de degradação. Os resultados estão nas seções 4.4 e 4.5 e trouxeram uma limitação que não aparecia na demonstração, discutida na seção 6.2.

### 3.11 O que foi mantido sem alteração

As regras, os limiares, o modelo, o simulador, o esquema do banco e as faixas de validação da Sprint 1 foram mantidos sem alteração de propósito. Assim, a versão final reproduz exatamente os números da execução de evidência da Sprint 3 (28 eventos, 6 mudanças de status e o mesmo status final dos três motores), e um teste automatizado garante que qualquer alteração futura que mude esse resultado seja percebida.

### 3.12 Atendimento aos feedbacks das sprints anteriores

| Sprint | Feedback recebido | Como foi tratado na versão final |
|---|---|---|
| 1 | Bom projeto, documentação sucinta, boa escolha por banco relacional | O SQLite e o modelo relacional foram mantidos até o fim, sem troca de tecnologia; a documentação manteve o formato objetivo, com arquitetura, componentes e modelo de dados (seção 2) |
| 2 | Nem todas as referências da documentação estavam no projeto | Repositório único; todos os arquivos versionados citados neste documento existem no repositório, inclusive a interface, agora com a busca por TAG |
| 3 | Banco e notebook entregues sem a execução salva; evidência do Pilar 2 só no print e no relatório | Cópia do banco da execução de evidência em `docs/evidencias/monitor.db`, notebook salvo com as saídas, logs, resultados dos testes e da avaliação em `docs/evidencias/` |

## 4. Resultados Obtidos

### 4.1 Resultados de cada sprint

| Sprint | Resultado | Valor |
|---|---|---|
| 1 | Medições processadas em cerca de oito minutos / válidas / rejeitadas | 166 / 158 (95,2 %) / 8 |
| 1 | Erros não tratados | 0 |
| 2 | Ativos cadastrados e vinculados à localização / medições no histórico | 3 / 144 |
| 2 | Ativos duplicados após reexecução do bot | 0 |
| 3 | Fontes navegadas com sucesso / registros externos estruturados | 5 de 5 / 230 |
| 3 | Chaves de contexto técnico gravadas | 42 (14 por motor) |
| 3 | Leituras processadas pelo bot / válidas | 180 / 178 |
| 3 | Eventos gravados (alerta / crítico / informativo) | 28 (17 / 4 / 7) |
| 3 | Mudanças automáticas de status / status final | 6 / MOTOR-001 e MOTOR-002 críticos, MOTOR-003 normal |

### 4.2 Testes automatizados

A suíte foi executada em ambiente Python 3.11.15 limpo, com os mesmos passos do `Dockerfile`: 75 testes aprovados em cerca de 4 segundos, sem falhas. A saída completa está em `docs/evidencias/testes_pytest.txt`.

| Arquivo | O que verifica | Testes |
|---|---|---|
| `test_normalizacao.py` | Faixas da Sprint 1 nos limites exatos, leitura inválida marcada e não descartada, linha malformada sem exceção, normalização completa da placa do MOTOR-001 | 18 |
| `test_coletor.py` | Checkpoint lê só as linhas novas, sem reler; CSV ausente não interrompe | 2 |
| `test_scraping.py` | Cada parser extrai a quantidade esperada dos snapshots (10, 20, 180, 16 e 4 registros), falha explícita com HTML inesperado, robô gera JSON/CSV, fonte com erro não interrompe as demais | 9 |
| `test_enriquecimento.py` | 14 chaves por motor; contexto do MOTOR-001 (Classe F = 155 °C, 4 polos, IE3 mínimo 89,5 %, zonas 0,71/1,8/4,5 mm/s) | 3 |
| `test_regras.py` | Limiares de R1 a R5 nos dois lados de cada fronteira, mensagem corrigida de R1, carga estimada, ações do guia, comportamento de R6 e R7, contexto ausente, falha isolada por regra | 28 |
| `test_status.py` | Subida imediata, descida após 3 leituras, contagem reiniciada por leitura ruim, evento informativo sem efeito no status | 5 |
| `test_pipeline.py` | Pipeline completo reproduz os números da Sprint 3, interface recebe o estado, cadastro idempotente, bot resiste a linha malformada e a TAG desconhecida | 10 |

A interface também foi verificada em navegador sem janela pelo script `avaliacao/verificar_interface.py`, que confirmou: três cards sem filtro; um card e dois motores esmaecidos ao buscar MOTOR-002; log de eventos filtrado; filtro mantido após a recarga automática; seleção do MOTOR-001 pelo clique na planta; mensagem para TAG inexistente; vibração de 5,17 mm/s exibida como crítica; e nenhum erro de JavaScript (`docs/evidencias/verificacao_interface.json`).

### 4.3 Reprodutibilidade

O pipeline completo executado na versão final, em modo offline, terminou sem erros e repetiu os números da Sprint 3: 5 fontes coletadas, 230 registros, 42 chaves de contexto, 180 leituras processadas, 28 eventos, 6 mudanças de status e o mesmo status final dos três motores. Os logs dessa execução estão em `docs/evidencias/logs/`, e o banco resultante, em `docs/evidencias/monitor.db`. O notebook foi executado do início ao fim e salvo com as saídas, que mostram os mesmos números. O mesmo pipeline pode ser executado pela linha de comando, pelo notebook do Colab ou pelo serviço `pipeline` do Docker Compose, e o workflow do GitHub Actions o executa a cada push, diretamente no Python 3.11 e dentro do container.

### 4.4 Avaliação do detector em operação normal

Foram simuladas 300 rodadas sem degradação e sem falha de sensor, o que corresponde a 900 leituras e a 25 minutos de operação dos três motores. Como não havia nada de errado, toda ocorrência de alerta ou crítico nesse cenário é um falso alarme.

| Medida | Resultado |
|---|---|
| Falsos alarmes gravados | 7, todos de nível alerta e todos da regra R6 (desvio estatístico do baseline) |
| Leituras com falso alarme | 7 de 900 (0,78 %) |
| Mudanças de status provocadas | 14 (7 subidas para Alerta e 7 retornos a Normal) |
| Avisos informativos do IsolationForest (R7) | 13, sem efeito no status |
| Ocorrências das regras físicas (R1 a R5) | 0 |

### 4.5 Avaliação do detector com degradação

O cenário da Sprint 3 (ventilação obstruída no MOTOR-001, desgaste de rolamento no MOTOR-002 e afundamento de tensão no MOTOR-003) foi repetido com cinco sementes do simulador. A semente 7 é a da demonstração da Sprint 3 e reproduziu os mesmos números.

| Medida | Resultado |
|---|---|
| Execuções com o status final esperado (Crítico, Crítico, Normal) | 5 de 5 |
| Eventos críticos por execução | 4 em todas |
| Antecedência do modelo sobre a primeira regra física, MOTOR-001 | 50 a 85 s (média 61 s) |
| Antecedência do modelo sobre a primeira regra física, MOTOR-002 | 20 a 80 s (média 33 s) |
| Antecedência do modelo sobre a primeira regra física, MOTOR-003 | 5 a 75 s (média 30 s) |

Em todas as execuções o modelo avisou antes da regra física, o que confirma a decisão da Sprint 3 de tratar o desvio do modelo como aviso precoce e a regra como confirmação. Os valores mais altos de antecedência devem ser lidos com cautela: como mostra o cenário normal, parte dos avisos do modelo pode ser ruído que coincidiu com o início da degradação.

### 4.6 Benefícios proporcionados

Em relação ao ponto de partida descrito no enunciado da Sprint 1, sem padronização, histórico ou integração, a solução entrega um fluxo em que nenhum dado é digitado: as leituras são coletadas, validadas e gravadas pelo bot, o cadastro vem da placa e os limites de cada motor vêm do contexto técnico coletado automaticamente. Cada alerta registra a referência usada na decisão (limite da classe térmica, zona da ISO 10816, corrente nominal ou baseline), o que permite ao técnico entender por que ele foi gerado. O status muda na tela sem ação do operador, e o modelo antecipou a degradação em relação às regras físicas em todos os cenários avaliados. Por fim, a solução é reproduzível por qualquer pessoa com um comando e verificada automaticamente a cada alteração.

## 5. Diferenciais da Solução

### 5.1 Continuidade real entre as sprints

O mesmo banco, as mesmas tabelas, as mesmas faixas de validação e os mesmos motores atravessam as quatro entregas. Cada sprint acrescentou blocos sem refazer o que existia, e a migração do banco é idempotente: um banco da Sprint 2 é atualizado na primeira execução sem perder histórico.

### 5.2 Limites parametrizados pelo contexto técnico

Os limites de temperatura e de vibração não estão fixos no código. Eles vêm da classe de isolamento e da potência lidas na placa, cruzadas com as tabelas coletadas na web. Um motor de Classe H ou de 30 kW receberia automaticamente outros limiares, sem alteração de código.

### 5.3 Detecção separada da decisão

O modelo indica que o comportamento mudou e as regras indicam o quanto isso é perigoso. Essa separação permite trocar o modelo sem mexer nas regras e foi medida na avaliação: o modelo antecipou a regra física em todas as execuções.

### 5.4 Explicabilidade

Cada evento guarda a regra, a grandeza, o valor, a referência usada e as ações sugeridas. O z-score e as regras físicas permitem explicar cada alerta em linguagem de manutenção, o que uma rede neural com o histórico disponível não permitiria.

### 5.5 Verificação cruzada dos próprios dados

O cruzamento com a tabela IE3 mostrou que o rendimento informado na placa fictícia do MOTOR-001 (87,5 %) está abaixo do mínimo IE3 para 3,7 kW e 4 polos (89,5 %), embora o modelo informado seja de linha premium. O sistema identificou automaticamente uma inconsistência nos dados de entrada, que é o tipo de verificação que evita cadastros errados em um cenário real.

### 5.6 Robustez e rastreabilidade

Há tratamento de exceções em camadas (por fonte, por ativo, por regra, por leitura e por ciclo), modo offline com snapshots, cadastro idempotente, histerese no status e deduplicação de eventos. As tabelas `log_auditoria`, `scraping_coletas`, `eventos` e `status_historico` permitem reconstruir o que aconteceu e por quê.

### 5.7 Verificação automática

Até a Sprint 3, a única evidência de funcionamento era a execução manual registrada no relatório. Na versão final, 75 testes, a avaliação do detector e a verificação da interface no navegador podem ser repetidos por qualquer pessoa, e o GitHub Actions executa os testes a cada alteração.

## 6. Análise de Pendências e Limitações

### 6.1 Funcionalidades pendentes

| Pendência | Requisito de origem | Motivo |
|---|---|---|
| Leitura real da imagem da placa (OCR) | Sprint 2: definição do pipeline da imagem da placa até o cadastro | O enunciado pedia a definição do pipeline. Ele foi definido no relatório e implementado a partir do arquivo com os campos já extraídos; a etapa de OCR sobre a imagem não foi implementada |
| Integração com sensores reais (OPC-UA ou IoT) | Sprint 1: coleta de fonte real ou simulada | Sem acesso ao ativo físico, a solução usa dados simulados, conforme permitido pelo enunciado. O coletor está isolado para essa troca |
| Coleta no portal do fabricante | Sprint 3: portais de fabricantes, catálogos ou tabelas normativas | Catálogos de fabricantes costumam ser montados por JavaScript ou distribuídos em PDF, com termos de uso restritivos (justificativa 7.2 da Sprint 3); usamos tabelas normativas públicas em HTML, também previstas no enunciado |
| Controle de acesso às informações | Sprint 2: rastreabilidade e controle no acesso | A rastreabilidade foi implementada com a auditoria, mas não há autenticação nem perfis, porque a interface é uma página estática sem servidor |
| Assistente de troubleshooting com RAG | Previsto nas considerações finais das Sprints 1 e 3 | Não foi pedido nos enunciados das sprints de RPA; está proposto como evolução adicional na seção 7.2 |

### 6.2 Limitações identificadas

A principal limitação encontrada foi o falso alarme da regra R6. A avaliação em operação normal mostrou que essa regra gera um alerta sempre que uma única leitura se afasta três desvios-padrão da média em qualquer das cinco grandezas. Em 900 leituras normais isso aconteceu 7 vezes e provocou 14 mudanças de status em 25 minutos de operação simulada. A histerese limita a duração de cada falso alerta a três leituras, mas não impede que ele ocorra, e em uma planta real alertas falsos frequentes levam o operador a ignorar os verdadeiros.

O comportamento normal de cada motor é aprendido com 24 horas de dados simulados com ruído gaussiano. Esse histórico não representa variações reais de carga, partidas, paradas programadas ou diferenças entre turnos. Da mesma forma, os percentuais das regras (60 % e 72 % do limite térmico, 110 % e 125 % da corrente nominal, 5 % e 10 % de desvio de tensão, 3 % e 6 % de queda de rotação) foram definidos pelo grupo com base nas normas consultadas e não foram calibrados com dados de operação ou do fabricante.

O guia de troubleshooting coletado tem apenas quatro itens, associados às grandezas por palavras-chave. As sugestões servem como ponto de partida, mas não cobrem a variedade de falhas de um motor de indução. Também as placas dos três motores foram criadas pelo grupo, e a inconsistência com a tabela IE3 descrita na seção 5.5 é consequência disso.

Por fim, a interface lê um arquivo gerado pelo bot e mostra as últimas 80 leituras de cada motor. Não há API nem consulta ao histórico completo, e os gráficos de 24 horas da Sprint 2 não estão na interface final. O SQLite atende ao volume do protótipo, mas é um arquivo único, com escrita concorrente limitada.

## 7. Melhorias Futuras

### 7.1 Melhorias propostas

| Melhoria | Benefício esperado |
|---|---|
| Exigir persistência na regra R6 (duas ou três leituras seguidas, ou média móvel) | Reduzir os falsos alarmes medidos na seção 4.4, mantendo parte da antecedência |
| Calibrar limiares e baseline com dados reais de operação | Limites ajustados ao motor e ao processo, com retreino periódico do modelo |
| Conector OPC-UA ou MQTT no coletor | Ligar o Digital Twin a um motor real alterando apenas um módulo |
| OCR da placa gravando o mesmo JSON na pasta de entrada | Completar o pipeline da imagem até o cadastro sem mudar o bot de associação |
| API REST com autenticação e perfis | Atender ao controle de acesso e permitir consultas ao histórico completo |
| PostgreSQL com TimescaleDB | Volume de séries temporais de uma planta inteira, já previsto na Sprint 1 |
| Ampliar as fontes do scraping, com navegador automatizado quando necessário | Catálogos de fabricantes e guias de manutenção mais completos |
| Notificação de eventos críticos por e-mail ou mensageria | O técnico é avisado sem precisar estar olhando o painel |

### 7.2 Evolução adicional proposta (Ir Além): assistente de troubleshooting com RAG

Propomos, como evolução factível e alinhada ao escopo original, um assistente que transforma cada evento crítico em um roteiro de diagnóstico. Quando o bot registrasse um evento crítico, uma nova etapa da automação reuniria o contexto já estruturado no banco: as últimas leituras do motor, o evento e a referência usada, os dados da placa, o contexto técnico e os itens do guia de troubleshooting. Esse material seria entregue a um modelo de linguagem com a instrução de responder somente com base nele, gerando uma explicação provável da falha e uma lista de verificação em ordem de prioridade, com a indicação da fonte de cada recomendação. O resultado seria gravado em uma tabela de recomendações ligada ao evento e exibido no card do motor, sempre como sugestão para validação do técnico.

A proposta é factível porque os dados de que o assistente precisa já existem e estão organizados por motor, e porque o encaixe na arquitetura é o mesmo usado nas sprints anteriores: uma etapa nova no fim do ciclo, sem alterar as demais. Ela também estava prevista no planejamento do desafio, nas considerações finais das Sprints 1 e 3. Os principais riscos são respostas sem fundamento e dependência de um serviço externo; por isso a resposta ficaria restrita ao contexto recuperado, a referência de cada recomendação seria registrada e a regra física continuaria sendo a base do status do motor. A implementação não faz parte desta sprint.

## 8. Estrutura do Repositório

```
sprint4-rpa/
├── executar_pipeline.py          # executa as 5 etapas em sequência
├── requirements.txt              # dependências da solução
├── requirements-dev.txt          # + pytest (Sprint 4)
├── pytest.ini
├── Dockerfile                    # imagem python:3.11-slim (Sprint 4)
├── docker-compose.yml            # testes, pipeline, preparar, simulador, bot (Sprint 4)
├── .github/workflows/testes.yml  # integração contínua (Sprint 4)
├── README.md
├── scraping/                     # coleta externa (Sprint 3)
│   ├── fontes.py, parsers.py, scraper.py, enriquecimento.py
│   ├── cache_html/               # snapshots das 5 páginas (evidência + modo offline)
│   └── saida/                    # JSON/CSV gerados pelo robô (evidência da coleta)
├── rpa/                          # automações (Sprints 1 a 3)
│   ├── config.py, database.py, normalizers.py, coletor.py
│   ├── placas/                   # dados da placa dos 3 motores
│   ├── seed_base.py, detector_anomalias.py, motor_regras.py, status_ativo.py
│   ├── simulador_ocorrencias.py, rpa_ocorrencias.py, exportar_estado.py
├── interface-web/index.html      # painel (busca por TAG e cores corrigidas na Sprint 4)
├── tests/                        # 75 testes automatizados (Sprint 4)
├── avaliacao/                    # avaliar_deteccao.py e verificar_interface.py (Sprint 4)
├── notebooks/digital_twin_colab.ipynb   # salvo com a execução completa (Sprint 4)
├── docs/
│   ├── RELATORIO_SPRINT4.md / .pdf   # este documento
│   ├── gerar_pdf.py
│   ├── img/                      # capturas da interface (Sprint 3 e versão final)
│   ├── evidencias/               # banco da execução, CSV de entrada, logs, testes, avaliação, interface
│   └── sprints_anteriores/       # relatórios das Sprints 1, 2 e 3 (PDF)
├── data/                         # banco, CSV, checkpoint e modelos (gerados na execução)
└── logs/                         # logs de execução (gerados na execução)
```

Como nas sprints anteriores, `data/`, `logs/` e `interface-web/dados.js` são gerados na execução e ficam fora do versionamento. Os snapshots e as saídas do scraping, a pasta `docs/evidencias/` (incluindo a cópia do banco) e o notebook executado são versionados porque são as evidências da coleta e dos resultados.

O repositório completo está disponível em: https://github.com/tivita912/sprint4-rpa
{: .semrecuo }

Repositórios das sprints anteriores:  
Sprint 1: https://github.com/tivita912/sprint1-rpa  
Sprint 2: https://github.com/tivita912/sprint2-rpa-fiap  
Sprint 3: https://github.com/tivita912/sprint3-rpa
{: .semrecuo }

## 9. Considerações Finais

A solução final cumpre o percurso proposto pela disciplina: os dados do motor são coletados, validados e registrados automaticamente; o ativo é cadastrado a partir da placa e localizado na planta pela TAG; e a plataforma detecta desvios, registra alertas, atualiza o estado de saúde e sugere ações de manutenção cruzando os sensores com o contexto técnico coletado na web. Tudo isso funciona sobre a mesma base construída na Sprint 1, sem que nenhuma etapa tenha precisado ser refeita.

Entre a Sprint 3 e a versão final não acrescentamos novas automações. Concentramos o trabalho em consolidar o que existia e em verificar se funcionava como descrito. Esse esforço resultou em um repositório único, execução em container, 75 testes automatizados com integração contínua, evidências executadas versionadas (banco e notebook), como pedido no feedback da Sprint 3, e a correção de dois defeitos que estavam na entrega anterior e não tinham sido percebidos. A avaliação do detector confirmou o aviso antecipado em todos os cenários de degradação e também mostrou uma limitação, o falso alarme da regra R6 em operação normal, que só apareceu porque passamos a medir a solução fora do cenário de demonstração. As pendências, as limitações e as melhorias registradas neste documento indicam o caminho para levar o protótipo a um motor real, começando pela calibração com dados de operação e pela redução dos falsos alarmes.
