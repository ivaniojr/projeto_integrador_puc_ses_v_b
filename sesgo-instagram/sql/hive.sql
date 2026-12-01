-- =============================================================================
-- PROJETO INTEGRADOR V-B (PUC GOIÁS) — SES-GO SOCIAL MEDIA ANALYTICS
-- Data Warehouse Apache Hive sobre Apache Hadoop (HDFS / Parquet)
-- Pré-requisito: executar o job PySpark para popular /sesgo/raw e /sesgo/processed
-- =============================================================================

CREATE DATABASE IF NOT EXISTS sesgo;
USE sesgo;

-- -----------------------------------------------------------------------------
-- 1. Camada Bruta (Raw Zone no HDFS)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS comments_raw;
CREATE EXTERNAL TABLE comments_raw (
    id STRING,
    external_id STRING,
    platform STRING,
    content STRING,
    post_url STRING,
    published_at STRING,
    source STRING,
    imported_at STRING
)
STORED AS PARQUET
LOCATION 'hdfs://namenode:8020/sesgo/raw/comments';

-- -----------------------------------------------------------------------------
-- 2. Camada Tratada e Enriquecida (Processed/Curated Zone no HDFS)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS comments;
CREATE EXTERNAL TABLE comments (
    id STRING,
    external_id STRING,
    platform STRING,
    content STRING,
    post_url STRING,
    published_at STRING,
    year_month STRING,
    comment_length INT,
    normalized_text STRING,
    sentiment STRING,
    topic STRING,
    matched_terms STRING,
    method STRING,
    source STRING,
    processed_at STRING
)
STORED AS PARQUET
LOCATION 'hdfs://namenode:8020/sesgo/processed/comments';

-- -----------------------------------------------------------------------------
-- 3. View Analítica Consolidada para Consumo Gerencial
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_resumo_executivo_sesgo AS
SELECT
    platform AS rede_social,
    COALESCE(topic, 'nao_classificado') AS assunto_saude,
    COALESCE(sentiment, 'nao_classificado') AS sentimento,
    year_month AS ano_mes,
    COUNT(*) AS total_comentarios,
    ROUND(AVG(comment_length), 1) AS media_caracteres
FROM comments
GROUP BY
    platform,
    COALESCE(topic, 'nao_classificado'),
    COALESCE(sentiment, 'nao_classificado'),
    year_month;

-- =============================================================================
-- CONSULTA ANALÍTICA 1: Indicador Global de Percepção Pública e Net Sentiment Score
-- Objetivo: Medir cobertura de classificação, taxas percentuais e saldo líquido de percepção
-- =============================================================================
SELECT
    COUNT(*) AS total_comentarios,
    COUNT(sentiment) AS total_classificados,
    COUNT(*) - COUNT(sentiment) AS pendentes_classificacao,
    SUM(CASE WHEN sentiment = 'positivo' THEN 1 ELSE 0 END) AS qtd_positivos,
    SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) AS qtd_negativos,
    SUM(CASE WHEN sentiment = 'neutro' THEN 1 ELSE 0 END) AS qtd_neutros,
    CASE WHEN COUNT(sentiment) > 0
         THEN ROUND(100.0 * SUM(CASE WHEN sentiment = 'positivo' THEN 1 ELSE 0 END) / COUNT(sentiment), 2)
         ELSE 0.0 END AS pct_positivo,
    CASE WHEN COUNT(sentiment) > 0
         THEN ROUND(100.0 * SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) / COUNT(sentiment), 2)
         ELSE 0.0 END AS pct_negativo,
    CASE WHEN COUNT(sentiment) > 0
         THEN ROUND(
             100.0 * (
                 SUM(CASE WHEN sentiment = 'positivo' THEN 1 ELSE 0 END) -
                 SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END)
             ) / COUNT(sentiment), 2
         )
         ELSE 0.0 END AS net_sentiment_score
FROM comments;

-- =============================================================================
-- CONSULTA ANALÍTICA 2: Comparativo de Percepção e Volume por Rede Social (Instagram, Facebook e X)
-- Objetivo: Identificar em qual canal digital a SES-GO concentra maior demanda crítica
-- =============================================================================
SELECT
    COALESCE(platform, 'Instagram') AS rede_social,
    COUNT(*) AS volume_total,
    SUM(CASE WHEN sentiment = 'positivo' THEN 1 ELSE 0 END) AS positivos,
    SUM(CASE WHEN sentiment = 'neutro' THEN 1 ELSE 0 END) AS neutros,
    SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) AS negativos,
    CASE WHEN COUNT(sentiment) > 0
         THEN ROUND(100.0 * SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) / COUNT(sentiment), 2)
         ELSE 0.0 END AS taxa_insatisfacao_pct
FROM comments
GROUP BY COALESCE(platform, 'Instagram')
ORDER BY volume_total DESC;

-- =============================================================================
-- CONSULTA ANALÍTICA 3: Matriz de Criticidade por Área da Saúde Pública (Priorização SUS)
-- Objetivo: Ranquear os temas (regulação, medicamentos, exames, atendimento, vacinação, infraestrutura)
--           pela taxa percentual de sentimento negativo para orientar decisões gestoras
-- =============================================================================
SELECT
    COALESCE(topic, 'nao_classificado') AS area_tematica,
    COUNT(*) AS total_mencoes,
    SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) AS reclamacoes,
    SUM(CASE WHEN sentiment = 'positivo' THEN 1 ELSE 0 END) AS elogios,
    SUM(CASE WHEN sentiment = 'neutro' THEN 1 ELSE 0 END) AS duvidas_neutros,
    CASE WHEN COUNT(sentiment) > 0
         THEN ROUND(100.0 * SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) / COUNT(sentiment), 2)
         ELSE 0.0 END AS indice_criticidade_pct
FROM comments
WHERE sentiment IS NOT NULL
GROUP BY COALESCE(topic, 'nao_classificado')
ORDER BY indice_criticidade_pct DESC, reclamacoes DESC;

-- =============================================================================
-- CONSULTA ANALÍTICA 4: Tendência Temporal Mensal e Sazonalidade de Crises
-- Objetivo: Detectar evolução mensal do volume de interações e oscilações de sentimento ao longo do ano
-- =============================================================================
SELECT
    year_month AS competencia_mensal,
    COUNT(*) AS total_interacoes,
    SUM(CASE WHEN sentiment = 'positivo' THEN 1 ELSE 0 END) AS positivos,
    SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) AS negativos,
    SUM(CASE WHEN sentiment = 'neutro' THEN 1 ELSE 0 END) AS neutros,
    CASE WHEN COUNT(sentiment) > 0
         THEN ROUND(100.0 * SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) / COUNT(sentiment), 2)
         ELSE 0.0 END AS taxa_negativa_mensal_pct
FROM comments
WHERE year_month IS NOT NULL AND year_month <> 'sem_data'
GROUP BY year_month
ORDER BY competencia_mensal ASC;

-- =============================================================================
-- CONSULTA ANALÍTICA 5: Ranking de Termos Monitorados e Hashtags Críticas (LATERAL VIEW EXPLODE)
-- Objetivo: Desmembrar múltiplos termos identificados por comentário e medir associação com críticas
-- =============================================================================
SELECT
    trim(termo_individual) AS termo_monitorado,
    COUNT(*) AS ocorrencias_totais,
    SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) AS ocorrencias_negativas,
    ROUND(100.0 * SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_associado_critica
FROM comments
LATERAL VIEW explode(split(matched_terms, ',')) termos_exploded AS termo_individual
WHERE matched_terms IS NOT NULL
  AND trim(matched_terms) <> ''
  AND trim(termo_individual) <> ''
GROUP BY trim(termo_individual)
ORDER BY ocorrencias_totais DESC;

-- =============================================================================
-- CONSULTA ANALÍTICA 6: Padrão Comportamental de Extensão Textual por Sentimento e Tema
-- Objetivo: Verificar hipótese comportamental de que relatos negativos são mais extensos e detalhados
-- =============================================================================
SELECT
    COALESCE(sentiment, 'nao_classificado') AS sentimento,
    COALESCE(topic, 'nao_classificado') AS assunto,
    COUNT(*) AS quantidade,
    ROUND(AVG(comment_length), 1) AS media_caracteres,
    MIN(comment_length) AS menor_comentario,
    MAX(comment_length) AS maior_comentario
FROM comments
WHERE sentiment IS NOT NULL
GROUP BY COALESCE(sentiment, 'nao_classificado'), COALESCE(topic, 'nao_classificado')
ORDER BY media_caracteres DESC;

-- =============================================================================
-- CONSULTA ANALÍTICA 7: Top 10 Publicações com Maior Concentração de Engajamento Crítico
-- Objetivo: Apoiar a Gerência de Comunicação e Ouvidoria na resposta prioritária a postagens sensíveis
-- =============================================================================
SELECT
    platform AS rede_social,
    post_url AS publicacao_url,
    COUNT(*) AS total_comentarios,
    SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) AS total_reclamacoes,
    ROUND(100.0 * SUM(CASE WHEN sentiment = 'negativo' THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_reclamacoes
FROM comments
WHERE post_url IS NOT NULL AND trim(post_url) <> '' AND sentiment IS NOT NULL
GROUP BY platform, post_url
ORDER BY total_reclamacoes DESC, total_comentarios DESC
LIMIT 10;
