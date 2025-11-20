FROM apache/airflow:2.10.2-python3.11

# Ne pas charger les exemples Airflow
ENV AIRFLOW__CORE__LOAD_EXAMPLES=False

# Installer les dépendances spécifiques à l'ETL
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt

# Le code du projet sera monté par docker-compose dans /opt/airflow
WORKDIR /opt/airflow

# Par défaut, Airflow utilise /opt/airflow/dags comme dossier DAGs
ENV AIRFLOW__CORE__DAGS_FOLDER=/opt/airflow/dags
ENV PYTHONPATH=/opt/airflow

USER airflow
