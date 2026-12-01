"""Exporta comentários e análises do PostgreSQL para Parquet no HDFS."""
import os
import psycopg2
from pyspark.sql import SparkSession
from pyspark.sql.functions import col, length, lower, trim
from pyspark.sql.types import StructType, StructField, StringType

DESTINATION = 'hdfs://namenode:8020/sesgo/processed/comments'
COLUMNS = ['id', 'content', 'post_url', 'published_at', 'normalized_text',
           'sentiment', 'topic', 'matched_terms', 'processed_at']

spark = (SparkSession.builder.appName('sesgo-instagram').master('local[2]')
         .config('spark.hadoop.fs.defaultFS', 'hdfs://namenode:8020')
         .config('spark.hadoop.dfs.client.use.datanode.hostname', 'true')
         .getOrCreate())

try:
    with psycopg2.connect(
        host=os.environ['DATABASE_HOST'],
        dbname=os.environ['DATABASE_NAME'],
        user=os.environ['DATABASE_USER'],
        password=os.environ['DATABASE_PASSWORD'],
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT c.id, c.content, COALESCE(c.post_url, ''),
                       COALESCE(to_char(c.published_at, 'YYYY-MM-DD HH24:MI:SS'), ''),
                       a.sentiment, a.topic, COALESCE(a.matched_terms, ''),
                       COALESCE(to_char(a.processed_at, 'YYYY-MM-DD HH24:MI:SS'), '')
                FROM comments AS c
                LEFT JOIN analysis AS a ON a.comment_id = c.id
            """)
            records = cur.fetchall()

    if not records:
        print('No comments available; existing Parquet was not overwritten.')
    else:
        schema = StructType([
            StructField(name, StringType(), True) for name in
            ['id', 'content', 'post_url', 'published_at', 'sentiment',
             'topic', 'matched_terms', 'processed_at']
        ])
        df = spark.createDataFrame(records, schema=schema)
        df = (df.withColumn('normalized_text', trim(lower(col('content'))))
                .filter(col('normalized_text').isNotNull() & (length(col('normalized_text')) > 0)))
        df = df.select(*COLUMNS)
        total = df.count()
        if total:
            df.write.mode('overwrite').parquet(DESTINATION)
            print('Processed rows:', total)
            print('Classified rows:', df.filter(col('sentiment').isNotNull()).count())
            print('Output:', DESTINATION)
        else:
            print('No non-empty comments; existing Parquet was not overwritten.')
finally:
    spark.stop()
