"""Pipeline ETL PySpark — Organiza camadas Raw e Processed em Parquet no Hadoop HDFS."""
import os
import time
import psycopg2
from pyspark.sql import SparkSession
from pyspark.sql.functions import coalesce, col, length, lit, lower, regexp_replace, substring, trim, when
from pyspark.sql.types import IntegerType, StringType, StructField, StructType

RAW_DESTINATION = 'hdfs://namenode:8020/sesgo/raw/comments'
PROCESSED_DESTINATION = 'hdfs://namenode:8020/sesgo/processed/comments'

RAW_COLUMNS = [
    'id', 'external_id', 'platform', 'content',
    'post_url', 'published_at', 'source', 'imported_at',
]

PROCESSED_COLUMNS = [
    'id', 'external_id', 'platform', 'content', 'post_url',
    'published_at', 'year_month', 'comment_length', 'normalized_text',
    'sentiment', 'topic', 'matched_terms', 'method', 'source', 'processed_at',
]


def write_parquet_with_retry(df, path, retries=5, delay_seconds=4):
    """Aguarda automaticamente caso o NameNode ainda esteja saindo do Safe Mode."""
    for attempt in range(1, retries + 1):
        try:
            df.write.mode('overwrite').parquet(path)
            return
        except Exception as exc:
            if 'SafeModeException' in str(exc) and attempt < retries:
                print(f'HDFS em Safe Mode (tentativa {attempt}/{retries}); aguardando {delay_seconds}s...')
                time.sleep(delay_seconds)
            else:
                raise


spark = (
    SparkSession.builder
    .appName('sesgo-social-bigdata-etl')
    .master('local[2]')
    .config('spark.hadoop.fs.defaultFS', 'hdfs://namenode:8020')
    .config('spark.hadoop.dfs.client.use.datanode.hostname', 'true')
    .getOrCreate()
)

try:
    with psycopg2.connect(
        host=os.environ['DATABASE_HOST'],
        dbname=os.environ['DATABASE_NAME'],
        user=os.environ['DATABASE_USER'],
        password=os.environ['DATABASE_PASSWORD'],
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT c.id,
                       COALESCE(c.external_id, ''),
                       COALESCE(c.platform, 'Instagram'),
                       c.content,
                       COALESCE(c.post_url, ''),
                       COALESCE(to_char(c.published_at, 'YYYY-MM-DD HH24:MI:SS'), ''),
                       COALESCE(c.source, 'synthetic'),
                       COALESCE(to_char(c.imported_at, 'YYYY-MM-DD HH24:MI:SS'), ''),
                       a.sentiment,
                       a.topic,
                       COALESCE(a.matched_terms, ''),
                       COALESCE(a.method, ''),
                       COALESCE(to_char(a.processed_at, 'YYYY-MM-DD HH24:MI:SS'), '')
                FROM comments AS c
                LEFT JOIN analysis AS a ON a.comment_id = c.id
            """)
            records = cur.fetchall()

    if not records:
        print('Nenhum comentário disponível no PostgreSQL; arquivos Parquet no HDFS foram preservados.')
    else:
        schema = StructType([
            StructField(name, StringType(), True)
            for name in [
                'id', 'external_id', 'platform', 'content', 'post_url',
                'published_at', 'source', 'imported_at', 'sentiment',
                'topic', 'matched_terms', 'method', 'processed_at',
            ]
        ])
        raw_df = spark.createDataFrame(records, schema=schema)

        # 1. Camada Bruta (Raw Zone no HDFS)
        df_raw_layer = raw_df.select(*RAW_COLUMNS)
        write_parquet_with_retry(df_raw_layer, RAW_DESTINATION)

        # 2. Camada Tratada e Enriquecida (Processed/Curated Zone no HDFS)
        df_processed = (
            raw_df
            .withColumn('normalized_text', trim(regexp_replace(lower(col('content')), r'\s+', ' ')))
            .filter(col('normalized_text').isNotNull() & (length(col('normalized_text')) > 0))
            .withColumn(
                'year_month',
                when(length(col('published_at')) >= 7, substring(col('published_at'), 1, 7))
                .otherwise(lit('sem_data'))
            )
            .withColumn('comment_length', length(col('content')).cast(IntegerType()))
            .withColumn('platform', coalesce(when(length(trim(col('platform'))) > 0, col('platform')), lit('Instagram')))
            .select(*PROCESSED_COLUMNS)
        )

        total = df_processed.count()
        if total:
            write_parquet_with_retry(df_processed, PROCESSED_DESTINATION)
            classified_count = df_processed.filter(col('sentiment').isNotNull() & (length(col('sentiment')) > 0)).count()
            print(f'Camada RAW gravada em: {RAW_DESTINATION}')
            print(f'Camada PROCESSED gravada em: {PROCESSED_DESTINATION}')
            print(f'Total de registros tratados: {total} | Classificados: {classified_count}')
        else:
            print('Nenhum comentário válido após normalização; camada PROCESSED não sobrescrita.')
finally:
    spark.stop()
