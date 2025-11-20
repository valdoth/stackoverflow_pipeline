from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

# On suppose que le répertoire racine du projet (celui qui contient main.py)
# est dans le PYTHONPATH de l'environnement Airflow.
# Si nécessaire, adaptez cet import (par ex. `from stackoverflow_pipeline.main import ...`).
from main import extract, transform, load


default_args = {
    "owner": "airflow",
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}


with DAG(
    dag_id="stackoverflow_most_popular_technologies",
    description="ETL Stack Overflow 2025 Technology -> Supabase",
    default_args=default_args,
    start_date=datetime(2025, 1, 1),
    schedule_interval=None,  # @daily pour une exécution quotidienne
    catchup=False,
    tags=["stackoverflow", "etl", "supabase"],
) as dag:

    extract_task = PythonOperator(
        task_id="extract",
        python_callable=extract,
    )

    transform_task = PythonOperator(
        task_id="transform",
        python_callable=transform,
    )

    load_task = PythonOperator(
        task_id="load",
        python_callable=load,
    )

    extract_task >> transform_task >> load_task
