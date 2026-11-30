FROM apache/airflow:2.11.0-python3.12

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium chromium-driver \
    && rm -rf /var/lib/apt/lists/*

USER airflow
COPY --chown=airflow:root requirements.txt /tmp/taginfo-requirements.txt
RUN pip install --no-cache-dir "apache-airflow==2.11.0" -r /tmp/taginfo-requirements.txt
