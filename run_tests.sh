#!/bin/bash
# Script de ejecución manual de pruebas para entornos Bash (Git Bash, WSL, Linux)
# Ejecute este script desde la raíz del proyecto: ./run_tests.sh

echo "=========================================================="
echo "Iniciando Suite de Pruebas: SISCITAS HQ"
echo "=========================================================="

export PYTHONPATH="$(pwd)"
export TESTING=true
echo "PYTHONPATH configurado a: $PYTHONPATH"

TEST_DIR="scratch"
echo "Ejecutando pruebas desde: $TEST_DIR"

# Determinar el ejecutable de Python de acuerdo al entorno
if [ -f ".venv/Scripts/python" ]; then
    PYTHON_BIN=".venv/Scripts/python"
elif [ -f ".venv/Scripts/python.exe" ]; then
    PYTHON_BIN=".venv/Scripts/python.exe"
else
    PYTHON_BIN=".venv/bin/python"
fi

echo "Usando intérprete: $PYTHON_BIN"
$PYTHON_BIN -m unittest discover -s "$TEST_DIR" -p "test_*.py"

echo "=========================================================="
echo "Ejecución finalizada."
echo "=========================================================="
