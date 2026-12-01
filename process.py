"""Spark local batch export of PostgreSQL comments to HDFS Parquet, with Hive-compatible SQL schema.
Requires a reachable HDFS namenode; this is an optional batch job.
"""
import os
import psycopg2
from pyspark.sql import SparkSession
from pyspark.sql.functions import lower, trim, length, col

spark = (SparkSession.builder.appName('sesgo-instagram').master('local[2]')
         .config('spark.hadoop.fs.defaultFS','hdfs://namenode:8020')
         .config('spark.hadoop.dfs.client.use.datanode.hostname','true')
         .getOrCreate())
conn = psycopg2.connect(host=os.environ['DATABASE_HOST'], dbname=os.environ['DATABASE_NAME'], user=os.environ['DATABASE_USER'],password=os.environ['DATABASE_PASSWORD'])
with conn.cursor() as cur:
    cur.execute("SELECT id,content,COALESCE(post_url,''),COALESCE(to_char(published_at,'YYYY-MM-DD HH24:MI:SS'),'') FROM comments")
    records = cur.fetchall()
conn.close()
if records:
    df = spark.createDataFrame(records,['id','content','post_url','published_at'])
    df = df.withColumn('normalized_text',trim(lower(col('content')))).filter(length(col('normalized_text'))>0)
    df = df.selectExpr('cast(id as string) id','cast(content as string) content','cast(post_url as string) post_url','cast(published_at as string) published_at','cast(normalized_text as string) normalized_text')
    df.write.mode('overwrite').parquet('hdfs://namenode:8020/sesgo/processed/comments')
    print('Processed rows:',df.count())
else:
    print('No comments available')
spark.stop()
