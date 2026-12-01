CREATE DATABASE IF NOT EXISTS sesgo;
USE sesgo;
CREATE EXTERNAL TABLE IF NOT EXISTS comments (
 id STRING, content STRING, post_url STRING, published_at STRING, normalized_text STRING
) STORED AS PARQUET LOCATION 'hdfs://namenode:8020/sesgo/processed/comments';
-- Spark must run before SELECT; external schema must match Parquet types.
SELECT count(*) AS total FROM comments;
