FROM apache/spark:3.5.3-python3
USER root
RUN pip install --no-cache-dir psycopg2-binary==2.9.10
COPY process.py /opt/process.py
CMD ["/opt/spark/bin/spark-submit", "--master", "local[2]", "/opt/process.py"]
