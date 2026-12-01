FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
WORKDIR /collector
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY collector.py .
ENTRYPOINT ["python", "/collector/collector.py"]
