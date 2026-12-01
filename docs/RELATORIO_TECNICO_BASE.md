# Base Estruturada para o Relatório Técnico (Até 10 Páginas)

> Este documento serve como roteiro técnico-acadêmico alinhado aos **7 tópicos obrigatórios** exigidos na Seção 3 (*Resultados — Relatório técnico*) da **Proposta do Projeto Integrador V-B (PUC Goiás — Prof. Thalles Bruno G. N. Santos)**.

---

## 1. Caracterização da Organização Parceira
- **Organização:** Secretaria de Estado da Saúde de Goiás (**SES-GO**), órgão da administração direta do Governo do Estado de Goiás responsável pela formulação, regulação e execução da política estadual de saúde pública no âmbito do **SUS**.
- **Presença Digital:** A SES-GO mantém canais oficiais de comunicação pública nas principais redes sociais (**Instagram**, **Facebook** e **X**), utilizados para campanhas de vacinação, orientações de acesso a medicamentos de alto custo, prestação de contas e avisos de serviços hospitalares.
- **Unidade Interlocutora:** **Gerência de Comunicação Institucional / Ouvidoria Setorial**, responsável pela administração oficial das contas digitais do órgão.

## 2. Problema Investigado
- Diante do elevado volume diário de interações públicas nas postagens institucionais (dúvidas recorrentes, elogios a equipes e reclamações sobre **fila de regulação, falta de medicamentos, agendamento de exames, vacinação, infraestrutura e atendimento**), a triagem manual torna-se lenta e fragmentada entre diferentes redes sociais.
- **Problema de negócio/gestão investigado:** Como consolidar, armazenar em arquitetura escalável de Big Data e classificar automaticamente manifestações provenientes do **Instagram, Facebook e X** para identificar padrões, tendências sazonais e gargalos prioritários que subsidiem a tomada de decisão da SES-GO?

## 3. Metodologia e Governança de Dados
- **Abordagem Extensionista e Restrição de Acesso Governamental:** Por tratar-se de contas governamentais oficiais, o acesso administrativo produtivo às plataformas sociais é **restrito à Gerência de Comunicação da SES-GO**, seguindo normas institucionais de segurança da informação e a **LGPD (Lei nº 13.709/2018)**.
- **Estratégia de Prototipação e Homologação:**
  1. Desenvolvimento da **interface administrativa multicanal** no protótipo para cadastro das contas institucionais (**X**, **Instagram** e **Facebook**), contemplando perfil da rede, URL, usuário administrativo e senha de acesso administrativo (protegida por hash `PBKDF2-SHA256`);
  2. Implementação de **coletor público em Python** (`collector/collector.py`) respeitando os termos das plataformas;
  3. Geração de **base sintética multicanal controlada** (`scripts/gerar_dados.py`) reproduzindo cenários sazonais e os 6 temas críticos da saúde estadual para validação integral do pipeline de Big Data, sem exposição de dados sensíveis de pacientes e sem envio de datasets ao repositório Git.
- **Classificação de Sentimentos e Assuntos:** Comparação entre abordagem léxica por regras de domínio e modelo Transformer multilíngue local (`cardiffnlp/twitter-xlm-roberta-base-sentiment`), avaliados contra gabarito por Acurácia e F1-Score Macro.

## 4. Arquitetura da Solução Computacional
- **Orquestração:** Contêineres Docker (`docker-compose.yml`) integrando:
  - **Camada de Aplicação e Credenciamento:** Python 3.11 + Streamlit (`app/main.py`) + PostgreSQL 16 (`sql/init.sql`);
  - **Camada de Processamento ETL:** Apache Spark 3.5.3 / PySpark (`processor/process.py`) realizando higienização textual, extração de competência mensal (`year_month`) e metrificação de extensão (`comment_length`);
  - **Camada de Armazenamento Distribuído (Data Lake):** **Apache Hadoop 3.4.1 (HDFS — NameNode + DataNode)** estruturado em duas zonas colunares **Parquet**:
    - Zona Bruta: `/sesgo/raw/comments`
    - Zona Tratada: `/sesgo/processed/comments`
  - **Camada de Data Warehouse Analítico:** **Apache Hive 4.0.1** (`sql/hive.sql`) expondo tabelas externas sobre o HDFS e a view `vw_resumo_executivo_sesgo`.

## 5. Análises Realizadas no Apache Hive (Consultas HiveQL)
Foram desenvolvidas **7 consultas analíticas em HiveQL** (`sesgo-instagram/sql/hive.sql`):
1. **Q1 — KPI Global e *Net Sentiment Score*:** Proporção geral entre manifestações positivas, negativas e neutras e cobertura de classificação.
2. **Q2 — Análise Multicanal (`Instagram`, `Facebook` e `X`):** Comparação do volume de engajamento e da taxa de insatisfação entre as três redes sociais.
3. **Q3 — Matriz de Criticidade por Área do SUS:** Ranking das 6 áreas temáticas pela taxa percentual de sentimento negativo.
4. **Q4 — Tendência Temporal Mensal:** Evolução histórica mês a mês (`year_month`) evidenciando variações trimestrais de percepção pública.
5. **Q5 — Incidência de Hashtags e Termos Críticos (`LATERAL VIEW explode`):** Desmembramento de múltiplos termos monitorados e correlação com reclamações.
6. **Q6 — Extensão Média dos Relatos por Sentimento:** Demonstração estatística de que reclamações apresentam maior extensão textual média que elogios e dúvidas.
7. **Q7 — Top 10 Publicações Críticas:** Identificação pontual das postagens com maior concentração de críticas para resposta prioritária.

## 6. Resultados e Dashboard Analítico
- Apresentar capturas de tela das abas do Streamlit:
  - Painel de KPIs, filtros multicanal (**Instagram**, **Facebook**, **X**), cruzamento tema × sentimento e curva de tendência mensal;
  - Interface administrativa de configuração das contas (**X**, **Instagram**, **Facebook**);
  - Monitoramento ao vivo do **Hadoop HDFS** (`WebHDFS`) e **Apache Hive**;
  - Avaliação comparativa `IA × Regras` (concordância, Acurácia e F1-Score).

## 7. Recomendações Fundamentadas para a SES-GO
- **Complexo Regulador Estadual (`regulacao`):** Publicação periódica de informativos didáticos sobre fluxos de regulação e priorização clínica para reduzir incerteza e reclamações nas redes.
- **Assistência Farmacêutica (`medicamentos`):** Divulgação ativa da relação de documentos e disponibilidade de medicamentos especializados antes do deslocamento do cidadão.
- **Comunicação Digital e Ouvidoria (`atendimento` / `exames` / `vacinacao`):** Uso do ranking de publicações críticas (Consulta HiveQL Q7) pela Gerência de Comunicação para respostas rápidas padronizadas e encaminhamento direto de demandas recorrentes à Ouvidoria Setorial.
