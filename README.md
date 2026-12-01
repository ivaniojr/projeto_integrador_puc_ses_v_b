# Projeto Integrador V-B (PUC Goiás) — Inteligência em Mídias Sociais para a SES-GO

Solução computacional de **Big Data e Inteligência Artificial** desenvolvida na **Escola Politécnica da PUC Goiás (Projeto Integrador V-B)** para coleta, tratamento, armazenamento distribuído em **Apache Hadoop (HDFS)**, análise de dados com **Apache Hive (HiveQL)** e visualização estratégica em **Streamlit**, voltada ao monitoramento da percepção cidadã nas mídias sociais da **Secretaria de Estado da Saúde de Goiás (SES-GO)**.

---

## Nota Metodológica: Dados Sintéticos e Governança de Acesso (Contas Governamentais)

Nesta fase do projeto são utilizados **dados sintéticos multicanal** (cobrindo **Instagram**, **Facebook** e **X**), pois trata-se de **contas governamentais oficiais** cuja gestão e credenciais de acesso administrativo são **restritas à Gerência de Comunicação da SES-GO**.

Para assegurar aderência à operação institucional futura, o protótipo **já contempla a interface administrativa de integração para as três redes (`Instagram`, `Facebook` e `X`)**, permitindo informar:
- **Rede social** (`Instagram`, `Facebook` ou `X`);
- **Perfil oficial da rede** (ex.: `@saudegoias`, `/saudegoias`);
- **Usuário / e-mail de acesso administrativo**;
- **Senha de acesso administrativo** (armazenada exclusivamente sob hash criptográfico `PBKDF2-SHA256`, mascarada na interface);
- **Setor gestor responsável** (`Gerência de Comunicação — SES-GO`).

> **Conformidade com o Edital:** Em atendimento expresso às diretrizes da disciplina (*"Datasets não deverão ser enviados"*), **nenhum arquivo de dataset (`.csv`, `.xlsx`, `.parquet`) é versionado neste repositório**. A base sintética é gerada localmente em 1 clique pela própria interface Streamlit ou via script Python.

---

## Arquitetura da Solução Big Data

1. **Integração Multicanal e Coleta (`Python`):**
   - Interface administrativa para **X**, **Instagram** e **Facebook** (`app/main.py`);
   - Coletor público multicanal sem login automatizado (`collector/collector.py`);
   - Gerador sintético multicanal parametrizável (`scripts/gerar_dados.py`).
2. **Staging Operacional e Classificação (`PostgreSQL 16` + `Hugging Face XLM-RoBERTa`):**
   - Deduplicação determinística (`SHA-256`) e classificação de sentimentos (`positivo`, `negativo`, `neutro`) via modelo neural multilíngue local (`cardiffnlp/twitter-xlm-roberta-base-sentiment`) ou regras léxicas em 6 eixos do SUS (`atendimento`, `medicamentos`, `regulacao`, `exames`, `vacinacao`, `infraestrutura`).
3. **Processamento e Armazenamento Distribuído (`PySpark` + `Apache Hadoop / HDFS 3.4.1`):**
   - O job ETL (`processor/process.py`) organiza os dados em formato colunar **Parquet** em duas zonas no HDFS:
     - **Camada Bruta (`Raw Zone`):** `hdfs://namenode:8020/sesgo/raw/comments`
     - **Camada Tratada (`Processed Zone`):** `hdfs://namenode:8020/sesgo/processed/comments`
4. **Data Warehouse e Consultas Analíticas (`Apache Hive 4.0.1` — `HiveQL`):**
   - Script `sql/hive.sql` com tabelas externas sobre o HDFS, view executiva (`vw_resumo_executivo_sesgo`) e **7 consultas analíticas em HiveQL** (superando o mínimo obrigatório de 5 consultas).
5. **Dashboard Analítico e Recomendações (`Streamlit`):**
   - Indicadores-chave (KPIs e *Net Sentiment Score*), comparativo entre **Instagram, Facebook e X**, evolução mensal, monitoramento ao vivo do cluster HDFS/Hive via WebHDFS, comparação `IA × Regras` com cálculo de Acurácia/F1 contra gabarito e **recomendações gerenciais automáticas fundamentadas nos dados**.

---

## Estrutura do Repositório

```text
.
├── README.md                        # Documentação principal e guia de execução
├── docs/
│   └── RELATORIO_TECNICO_BASE.md    # Estrutura-base do Relatório Técnico (até 10 páginas)
└── sesgo-instagram/
    ├── .env.example                 # Modelo de variáveis de ambiente (sem segredos)
    ├── docker-compose.yml           # Orquestração: Hadoop (NameNode/DataNode), Hive, Spark, Postgres e Streamlit
    ├── compose.collector.yaml       # Perfil opcional do coletor público multicanal
    ├── app/                         # Dashboard Streamlit, interface X/Instagram/Facebook e classificador IA
    ├── collector/                   # Coletor Python para URLs públicas (Instagram, Facebook e X)
    ├── config/                      # Configurações XML do Apache Hadoop (HDFS) e Apache Hive
    ├── processor/                   # Pipeline ETL PySpark (grava camadas Raw e Processed no HDFS)
    ├── scripts/
    │   └── gerar_dados.py           # Gerador local de base sintética multicanal (Instagram, Facebook e X)
    └── sql/
        ├── init.sql                 # Schema inicial do PostgreSQL
        └── hive.sql                 # Tabelas externas, View e 7 Consultas Analíticas em HiveQL
```

---

## Requisitos

- **Docker Engine / Docker Desktop** com **Docker Compose v2**
- **8 GB a 16 GB de RAM** livres recomendados
- Conexão com a internet apenas no **primeiro uso do modelo de IA** (download automático do Hugging Face para cache local)

---

## Como Executar Passo a Passo

### 1. Subir o ecossistema completo (Hadoop HDFS + Apache Hive + PostgreSQL + Streamlit)

```bash
cd sesgo-instagram
docker compose up -d --build
```

Interfaces disponíveis localmente:
- **Aplicação e Dashboard Streamlit:** http://localhost:8501
- **Hadoop HDFS NameNode UI:** http://localhost:9870
- **Apache HiveServer2 Web UI:** http://localhost:10002

### 2. Configurar contas e gerar/classificar os dados no Streamlit

1. Abra http://localhost:8501.
2. Na aba **Redes Sociais (X, Instagram, Facebook)**, verifique ou atualize os dados administrativos dos perfis monitorados (usuário, perfil da rede e senha de acesso administrativo).
3. Na aba **Dados Sintéticos, Importação & IA**:
   - Clique em **Gerar e Importar Base Sintética no PostgreSQL** (ex.: `2.000` ou `10.000` comentários distribuídos entre Instagram, Facebook e X);
   - Selecione o método (**Regras demonstrativas** ou **IA multilíngue XLM-RoBERTa**) e clique em **Executar Classificação**.

*(Alternativa via linha de comando para gerar os arquivos CSV localmente fora do Git: `python sesgo-instagram/scripts/gerar_dados.py --quantidade 5000 --saida sesgo-instagram/data/sintetico`)*

### 3. Executar o ETL PySpark para armazenar no Hadoop (HDFS)

Ainda dentro da pasta `sesgo-instagram/`:

```bash
docker compose --profile processing build spark
docker compose --profile processing run --rm spark
```

Para inspecionar os diretórios criados no HDFS via terminal (ou diretamente pela aba **Data Lake HDFS & HiveQL** no Streamlit):

```bash
docker compose exec -T namenode hdfs dfs -ls /sesgo/raw/comments /sesgo/processed/comments
```

### 4. Executar as 7 Consultas Analíticas no Apache Hive (HiveQL)

Com os arquivos Parquet gravados no HDFS (aguarde ~30–60s na primeira subida para o HiveServer2 finalizar a inicialização na porta `10000`):

```bash
docker compose exec -T hive beeline -u "jdbc:hive2://localhost:10000/default" -n hive -f /opt/sesgo-sql/hive.sql
```

As **7 consultas analíticas** executadas em `sql/hive.sql` abrangem:
1. **Indicador Global de Percepção e *Net Sentiment Score***;
2. **Comparativo de Volume e Insatisfação por Rede Social (`Instagram`, `Facebook` e `X`)**;
3. **Matriz de Criticidade por Área da Saúde Pública (`regulacao`, `medicamentos`, `atendimento`, `exames`, `vacinacao`, `infraestrutura`)**;
4. **Tendência Temporal Mensal (`year_month`) e Sazonalidade de Crises**;
5. **Ranking de Termos e Hashtags Críticas com `LATERAL VIEW explode`**;
6. **Padrão Comportamental de Extensão dos Relatos por Sentimento e Tema**;
7. **Top 10 Publicações com Maior Concentração de Reclamações**.

---

## Proteção de Dados (LGPD), Segurança e Ética

- **Acesso Governamental Restrito:** Credenciais produtivas pertencem exclusivamente à **Gerência de Comunicação da SES-GO**. Senhas informadas na interface de homologação passam por derivação criptográfica `PBKDF2-SHA256` com *salt* aleatório e jamais são exibidas em texto puro ou enviadas ao Git.
- **LGPD (Lei nº 13.709/2018):** Nenhum dado pessoal, identificador de paciente ou dataset bruto é armazenado no repositório público.
- **Apoio à Decisão:** Comentários em redes sociais representam manifestações espontâneas e devem ser interpretados em conjunto com indicadores oficiais da Ouvidoria do SUS.
