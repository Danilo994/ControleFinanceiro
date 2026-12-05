#!/bin/sh
set -e

# Cria o banco (se preciso), aplica as migrações e o seed inicial
python -m app.bootstrap

exec streamlit run app/main.py
