#!/bin/bash
set -e

echo "Initializing Airflow database..."
airflow db init

echo "Creating admin user..."
airflow users create \
  --username admin \
  --firstname Admin \
  --lastname User \
  --role Admin \
  --email admin@example.com \
  --password admin || echo "User already exists"

echo "Airflow initialization complete!"
