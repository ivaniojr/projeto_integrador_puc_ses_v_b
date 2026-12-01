# Projeto Integrador V-B (PUC Goiás) — SES-GO: Análise Exploratória de Comentários Públicos do Instagram

Protótipo acadêmico local desenvolvido no âmbito do **Projeto Integrador V-B (PUC Goiás)** para análise exploratória de percepção pública em comentários públicos relacionados à **Secretaria de Estado da Saúde de Goiás (SES-GO)**.

> **Nota ética e técnica:** Este projeto é um ambiente analítico acadêmico local. Não realiza login automatizado, não coleta dados privados nem contorna controles da plataforma Meta/Instagram.

---

## Sumário

- [Visão Geral e Arquitetura](#visão-geral-e-arquitetura)
- [Estrutura do Repositório](#estrutura-do-repositório)
- [Requisitos](#requisitos)
- [Como Executar](#como-executar)
- [Funcionalidades da Aplicação](#funcionalidades-da-aplicação)
- [Pipeline Big Data (Spark, HDFS e Hive)](#pipeline-big-data-spark-hdfs-e-hive)
- [Gerador de Dados Sintéticos](#gerador-de-dados-sintéticos)
- [Coletor Híbrido Opcional](#coletor-híbrido-opcional)
- [Modelo de IA (Hugging Face)](#modelo-de-ia-hugging-face)
- [Dados, Ética, LGPD e Limitações](#dados-ética-lgpd-e-limitações)

---

## Visão Geral e Arquitetura

A solução integra armazenamento relacional, processamento distribuído em lote e visualização interativa em contêineres Docker:

- **Frontend / Analytics (`Streamlit`):** Importação de CSV, gestão de termos monitorados, classificação de sentimento em lotes (**IA multilíngue XLM-RoBERTa** ou **regras léxicas demonstrativas**), classificação temática por regras (`medicamentos`, `atendimento`, `regulacao`, `exames`, `infraestrutura`, `outros`), painel de indicadores e aba de **Comparação IA × Regras**.
- **Banco Operacional (`PostgreSQL 16`):** Persistência transacional de comentários (`comments`), termos (`terms`) e classificações (`analysis`) com deduplicação via hash `SHA-256`.
- **Data Lake (`Apache Hadoop / HDFS 3.4.1`):** Armazenamento distribuído dos comentários processados e enriquecidos em formato colunar **Parquet** (`/sesgo/processed/comments`).
- **Processamento Batch (`Apache Spark`):** Normalização textual e exportação do PostgreSQL para Parquet no HDFS.
- **Camada SQL Analítica (`Apache Hive 4.0.1` — opcional):** Consultas agregadas sobre a tabela externa em Parquet no HDFS via Beeline/JDBC.

---

## Estrutura do Repositório

```text
.
├── sesgo-instagram/                 # Aplicação principal integrada (Docker Compose)
│   ├── app/                         # Dashboard Streamlit, importador e classificador IA/Regras
│   ├── collector/                   # Coletor público opcional (browser / Apify)
│   ├── config/                      # Configurações XML do Hadoop/HDFS e Hive
│   ├── data/                        # Dados fictícios de exemplo (exemplo.csv, termos.csv)
│   ├── processor/                   # Job PySpark para exportação Parquet no HDFS
│   ├── sql/                         # Scripts de inicialização PostgreSQL (init.sql) e consultas Hive (hive.sql)
│   ├── docker-compose.yml           # Orquestração principal dos serviços
│   └── compose.collector.yaml       # Perfil opcional do serviço coletor
├── sesgo_gerador_sintetico/         # Gerador de base sintética (10.000 comentários + gabarito)
├── instagram_collector_upgrade/     # Pacote modular e documentação do coletor híbrido
├── sesgo_dashboard_upgrade/         # Histórico de evolução do dashboard
├── sesgo_comparacao_upgrade/        # Documentação do módulo Comparação IA x Regras
└── sesgo_upgrade/                   # Documentação da atualização Spark / Hive
```

---

## Requisitos

- **Docker Engine** / **Docker Desktop** com plugin **Docker Compose**
- **16 GB de RAM** recomendados (especialmente ao ativar os perfis `processing` e `hive`)
- Conexão com a internet na **primeira execução da IA** (para download automático do modelo Hugging Face)

---

## Como Executar

1. Acesse a pasta principal da aplicação e suba os serviços base (`namenode`, `datanode`, `postgres` e `app`):

```bash
cd sesgo-instagram
docker compose up -d --build
```

2. Acesse as interfaces locais no navegador:
   - **Dashboard Streamlit:** http://localhost:8501
   - **HDFS NameNode UI:** http://localhost:9870
   - **PostgreSQL (host local):** `127.0.0.1:5433` (banco `analytics`, usuário `sesgo`)

3. Na interface Streamlit (`http://localhost:8501`):
   - Acesse a aba **Importação** para carregar `data/exemplo.csv` (ou a base sintética).
   - Escolha o método de classificação (**Regras demonstrativas** ou **IA multilíngue XLM-RoBERTa**) e clique em **Classificar comentários**.
   - Consulte gráficos, cruzamentos e exportações na aba principal de indicadores.

---

## Funcionalidades da Aplicação

- **Painel de Indicadores:** Filtros por sentimento, assunto e período (data de publicação ou importação), métricas consolidadas, gráficos de distribuição, tabela cruzada sentimento × assunto, evolução mensal e exportação filtrada em CSV.
- **Classificação em Lotes Tolerante a Falhas:** Gravação incremental por lote no PostgreSQL, permitindo retomar execuções grandes sem perder lotes já processados.
- **Comparação IA × Regras:** Executa ambos os métodos sobre uma amostra configurável sem alterar a tabela `analysis`, exibindo taxa de concordância, matriz de concordância, listagem de divergências e download em CSV.

---

## Pipeline Big Data (Spark, HDFS e Hive)

### 1. Exportar do PostgreSQL para Parquet no HDFS via Spark

Após importar e classificar comentários no Streamlit, execute na pasta `sesgo-instagram/`:

```bash
docker compose --profile processing build spark
docker compose --profile processing run --rm spark
```

Para verificar os arquivos gerados no HDFS:

```bash
docker compose exec -T namenode hdfs dfs -ls /sesgo/processed/comments
```

### 2. Consultar com Apache Hive (opcional / experimental)

Com os arquivos Parquet já gravados pelo Spark:

```bash
docker compose --profile hive up -d hive
docker compose --profile hive exec -T hive beeline -u "jdbc:hive2://localhost:10000/default" -n hive -f /dev/stdin < sql/hive.sql
```

> **Observação:** O Hive 4 utiliza metastore Derby embutido apenas para fins laboratoriais. Caso o perfil `hive` não seja iniciado para economizar memória RAM, o dashboard Streamlit permanece 100% funcional utilizando o PostgreSQL.

---

## Gerador de Dados Sintéticos

Para testes de carga, validação de pipeline e simulações sem uso de dados reais, utilize o gerador em `sesgo_gerador_sintetico/`:

```bash
python sesgo_gerador_sintetico/sesgo_sintetico/gerar_dados.py --quantidade 10000 --cenario misto --saida sesgo_gerador_sintetico/sesgo_sintetico/saida
```

Arquivos gerados (já inclui amostra pronta em `amostra_10000/`):
- `comentarios_importacao.csv` — pronto para upload na aba **Importação** do Streamlit.
- `gabarito.csv` — sentimento e assunto intencionais simulados para avaliação.
- `publicacoes.csv` — metadados simulados de publicações.

---

## Coletor Híbrido Opcional

Na pasta `sesgo-instagram/`, o perfil opcional `collector` permite testar coleta de URLs públicas de posts/reels:

```bash
# Construir imagem do coletor
docker compose -f docker-compose.yml -f compose.collector.yaml --profile collector build collector

# Execução básica via HTML público visível (pode retornar 0 itens conforme restrições públicas da plataforma)
docker compose -f docker-compose.yml -f compose.collector.yaml --profile collector run --rm collector --provider browser --url "https://www.instagram.com/p/CODIGO_DO_POST/" --limit 20
```

Para uso com provedor especializado (`--provider apify`), configure `APIFY_TOKEN` em um arquivo `.env` local (nunca versionado no Git; consulte `instagram_collector_upgrade/instagram_collector_upgrade/.env.collector.example`).

---

## Modelo de IA (Hugging Face)

- **Modelo utilizado:** [`cardiffnlp/twitter-xlm-roberta-base-sentiment`](https://huggingface.co/cardiffnlp/twitter-xlm-roberta-base-sentiment) com SentencePiece (`use_fast=False`).
- Os pesos do modelo (~1,1 GB) são ignorados no `.gitignore` (`**/models/sentiment/`) por excederem o limite de 100 MB por arquivo do GitHub.
- Na primeira utilização da classificação por IA, a aplicação baixa automaticamente o modelo do Hugging Face e o armazena localmente no volume `./models/sentiment` para reuso offline nas execuções seguintes (nenhum comentário é enviado para APIs externas).

---

## Dados, Ética, LGPD e Limitações

- **Conformidade e Privacidade:** Importe apenas dados obtidos por meios autorizados. Remova nomes de usuários, identificadores pessoais e qualquer informação sensível ou clínica antes de armazenar ou compartilhar resultados, em conformidade com a **LGPD (Lei nº 13.709/2018)**.
- **Viés Amostral:** Comentários em redes sociais constituem uma amostra espontânea e enviesada, não devendo ser interpretados isoladamente como pesquisa representativa de satisfação dos usuários do SUS.
- **Limitações de PNL:** Tanto o modelo pré-treinado (não ajustado especificamente para saúde pública) quanto as regras léxicas podem falhar diante de ironia, sarcasmo, negações complexas e contexto regional. Recomenda-se validação humana amostral antes de qualquer tomada de decisão.
- **Segurança de Laboratório:** Não exponha as portas do Streamlit ou PostgreSQL à internet pública e altere as credenciais padrão (`sesgo_local_change_me`) fora de ambiente local de estudo.
