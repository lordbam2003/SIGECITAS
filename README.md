# Sistema de Citas y Control de Historias Clínicas (FastAPI + MySQL)

Este proyecto corresponde a la reingeniería de la Fase 1 del HIS.

## Características
1. **Gestión de Pacientes y ETL:** Sincronización desde la base de datos legacy `HISMINSA` (SQL Server 2005) hacia MySQL 8.x.
2. **Motor de Reglas:** Validación de citas SIS, referencias, convenios (SALUDPOL, SOAT) y particular, además de restricciones de edad y sexo por especialidad.
3. **Módulo de Archivo:** Tracking de historias clínicas físicas de papel (salida, retorno, hospitalización, calidad).
4. **Ticketera de Archivo:** Impresión automatizada de tickets ESC/POS por red a la impresora térmica.
5. **PDFs Clínicos:** Reporte HIS horizontal A4 de 25 filas e impresión FUA por coordenadas.

## Requisitos e Instalación
1. Asegurar tener instalado Python 3.10+ y MySQL 8.0+.
2. Crear un entorno virtual e instalar las dependencias:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Configurar el archivo `.env` con las credenciales de base de datos e impresora.
4. Ejecutar las migraciones:
   ```bash
   alembic upgrade head
   ```
5. Iniciar el servidor de desarrollo:
   ```bash
   uvicorn main:app --reload
   ```
