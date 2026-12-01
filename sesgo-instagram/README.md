# SES-GO — Módulo Principal da Solução Computacional

Consulte o guia completo de arquitetura, governança e execução no [README.md principal da raiz do repositório](../README.md).

## Comandos Rápidos (dentro desta pasta `sesgo-instagram`)

```bash
# 1. Iniciar Hadoop (NameNode/DataNode), Apache Hive, PostgreSQL e Streamlit
docker compose up -d --build

# 2. Processar e gravar camadas Raw e Processed em Parquet no HDFS via PySpark
docker compose --profile processing build spark
docker compose --profile processing run --rm spark

# 3. Executar as 7 Consultas Analíticas em HiveQL no Apache Hive
docker compose exec -T hive beeline -u "jdbc:hive2://localhost:10000/default" -n hive -f /opt/sesgo-sql/hive.sql
```
