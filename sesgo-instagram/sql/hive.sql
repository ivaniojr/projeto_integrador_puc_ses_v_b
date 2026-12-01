CREATE DATABASE IF NOT EXISTS sesgo;
USE sesgo;

-- Execute após o Spark atualizar o Parquet. A tabela anterior possui 5 colunas.
-- DROP TABLE remove somente os metadados da tabela EXTERNAL, não os arquivos HDFS.
DROP TABLE IF EXISTS comments;
CREATE EXTERNAL TABLE comments (
    id STRING,
    content STRING,
    post_url STRING,
    published_at STRING,
    normalized_text STRING,
    sentiment STRING,
    topic STRING,
    matched_terms STRING,
    processed_at STRING
)
STORED AS PARQUET
LOCATION 'hdfs://namenode:8020/sesgo/processed/comments';

SELECT COUNT(*) AS total,
       COUNT(sentiment) AS classificados,
       COUNT(*) - COUNT(sentiment) AS nao_classificados
FROM comments;

SELECT COALESCE(sentiment, 'Não classificado') AS sentimento,
       COUNT(*) AS quantidade
FROM comments
GROUP BY COALESCE(sentiment, 'Não classificado')
ORDER BY quantidade DESC;

SELECT COALESCE(topic, 'Não classificado') AS assunto,
       COALESCE(sentiment, 'Não classificado') AS sentimento,
       COUNT(*) AS quantidade
FROM comments
GROUP BY COALESCE(topic, 'Não classificado'),
         COALESCE(sentiment, 'Não classificado')
ORDER BY quantidade DESC;
