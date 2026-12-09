# Source this before any airflow command:  source airflow/env.sh
export AIRFLOW_HOME="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)/airflow_home"
export AIRFLOW__CORE__DAGS_FOLDER="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__DEFAULT_TIMEZONE=Asia/Kolkata
export AIRFLOW__API__HOST=127.0.0.1
export AIRFLOW__API__PORT=8080
export PATH="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)/.venv-airflow/bin:$PATH"
