#!/bin/bash

# Script para ejecutar la aplicación de citas HIS en entornos POSIX / Git Bash

# Directorio del script como base
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$DIR"

# Activar entorno virtual
if [ -d ".venv" ]; then
    echo "[INFO] Activando entorno virtual (.venv)..."
    if [ -f ".venv/Scripts/activate" ]; then
        source .venv/Scripts/activate
    elif [ -f ".venv/bin/activate" ]; then
        source .venv/bin/activate
    fi
else
    echo "[WARNING] No se encontró la carpeta .venv. Se intentará ejecutar con el python global."
fi

# Iniciar servidor Uvicorn
echo "[INFO] Iniciando servidor web de la aplicación en http://localhost:8000"
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
