# Script de ejecución manual de pruebas unitarias y de integración
# Ejecute este script en una ventana de PowerShell desde la raíz del proyecto.

Write-Host "==========================================================" -ForegroundColor Green
Write-Host "Iniciando Suite de Pruebas: SISCITAS HQ" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green

# 1. Configurar PYTHONPATH con la raíz del proyecto
$env:PYTHONPATH=(Get-Location).Path
$env:TESTING="true"
Write-Host "PYTHONPATH configurado a: $env:PYTHONPATH" -ForegroundColor Cyan

# 2. Ruta de las pruebas unitarias
$test_dir = "scratch"
Write-Host "Ejecutando pruebas desde: $test_dir" -ForegroundColor Cyan

# 3. Lanzar ejecutor de unittest
& .venv\Scripts\python -m unittest discover -s $test_dir -p "test_*.py"

Write-Host "==========================================================" -ForegroundColor Green
Write-Host "Ejecución finalizada." -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
