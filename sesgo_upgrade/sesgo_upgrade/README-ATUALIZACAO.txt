ATUALIZAÇÃO: Análise de sentimentos no Spark / Hive

1) Faça backup dos arquivos originais processor/process.py e sql/hive.sql.
2) Substitua processor/process.py e sql/hive.sql pelos arquivos deste pacote.
3) Na raiz do projeto (CMD Windows):
   docker compose --profile processing build spark
4) Execute o processamento:
   docker compose --profile processing run --rm spark
5) Verifique os arquivos HDFS:
   docker compose exec -T namenode hdfs dfs -ls /sesgo/processed/comments
6) Recrie APENAS os metadados da tabela EXTERNAL e rode as consultas:
   docker compose --profile hive exec -T hive beeline -u "jdbc:hive2://localhost:10000/default" -n hive -f /dev/stdin < sql\hive.sql

OBSERVAÇÕES:
- A classificação continua sendo feita pela aplicação Streamlit; este job não executa IA.
- sentiment e topic nulos significam que ainda não há análise cadastrada.
- O script SQL usa DROP TABLE somente na tabela EXTERNAL do Hive.
- Não execute o script hive.sql antes de o Spark gravar o Parquet atualizado.
- O job sobrescreve o diretório Parquet quando há comentários válidos.
- A tabela analysis não é alterada; o esquema PostgreSQL não muda.
