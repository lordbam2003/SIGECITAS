# Sistema Modernizado de Citas, Filiación y Control de Historias Clínicas (FastAPI + MySQL)

Este repositorio contiene el núcleo modernizado del **Sistema de Información Hospitalaria (HIS) - Fase 1**, diseñado bajo principios de Clean Architecture, SOLID, desacoplamiento de infraestructura y parametrización avanzada para reemplazar el sistema monolítico legacy en PHP/Yii2.

---

## 🚀 Arquitectura General y Módulos del Sistema

El sistema está estructurado bajo **FastAPI** (Python 3.10+) y utiliza **SQLAlchemy** como ORM sobre **MySQL 8.x**. Se conecta de forma segura a una base de datos legacy `HISMINSA` (SQL Server 2005) a través de una **Capa Anti-Corrupción (ACL)** para tareas de extracción y sincronización (ETL) incremental.

```mermaid
graph TD
    A[Base Legacy SQL Server 2005: HISMINSA] -->|ETL Incremental / ACL| B(Controlador ETL: run_patient_etl.py / import_legacy_schedule.py)
    B -->|Persistencia y Mapeo| C[(Base de Datos MySQL 8.x)]
    C --> D[Modelos SQLAlchemy: app/models/]
    D --> E[Motor de Reglas: RulesEngine]
    E --> F[API Endpoints: app/routers/]
    F --> G[Templates Frontend: app/templates/]
```

### 1. Núcleo de Citas y Motor de Reglas (`app/services/rules_engine.py`)
El motor de reglas de reserva valida dinámicamente las siguientes restricciones operativas y de negocio antes de permitir agendar un cupo:
* **Filtros Biológicos Preventivos**: Validación estricta del sexo y edad del paciente en comparación con las restricciones configuradas en el catálogo de especialidades (ej: Ginecología exclusiva para mujeres, Pediatría exclusiva para menores de edad).
* **Límite de Cita Única Diaria**: Impide que un paciente pueda programar más de una cita activa (`RESERVADA`, `CONFIRMADA`, `ATENDIDA`) para el mismo día en cualquier especialidad de la institución.
* **Control de Referencias (SIS)**:
  * El financiamiento **Seguro Integral de Salud (SIS)** requiere una Hoja de Referencia aprobada si el paciente proviene de fuera de la jurisdicción directa.
  * Si el servicio está configurado con atención directa (`requiere_referencia = False`), se permite agendar sin validar hojas de referencia.
* **Gestión de Convenios y Cartas de Garantía**: Soporte para convenios de financiamiento privado/público (SOAT, SALUDPOL, etc.) validando de forma estricta los límites de fecha y cupos autorizados de las cartas de garantía cargadas.
* **Exoneración de Citas**: 
  * Los operadores con rol `Jefe Admisión` (que dispongan del permiso `exonerar_cita`) pueden agendar bajo financiamiento "Exonerado".
  * Si la especialidad está parametrizada como **Servicio Exonerable** (`exonerable = "SI"`), cualquier operador podrá agendar citas exoneradas sin requerir explícitamente el permiso `exonerar_cita`.
* **Boleta de Caja Obligatoria**: Si el paciente solo califica para financiamiento "Particular" (USUARIO), el sistema exige el registro del número de boleta de caja de forma obligatoria y habilita dinámicamente el input en el modal de confirmación.

### 2. Panel de Administración y Conmutación Asíncrona
* El catálogo de **Especialidades (Servicios)** permite parametrizar todas las restricciones lógicas y biológicas.
* Incorpora switches interactivos asíncronos directamente en la tabla de listado para alternar de forma inmediata los estados de:
  * **Habilitado (Activo)**: Deshabilita el servicio de la lista de agendas.
  * **Requiere Referencia**: Alterna el control de referencias para pacientes SIS.
  * **Servicio Exonerable**: Habilita o deshabilita la exoneración directa de citas para la especialidad.
* Estos switches notifican al usuario visualmente con animaciones SweetAlert2 y aplican los cambios en la base de datos de manera atómica mediante peticiones fetch a `/web/admin/servicios/{service_id}/toggle-field`.

### 3. Módulo de Archivo y Ticketera ESC/POS
* **Trazabilidad (Tracking)**: Automatización de la salida, retorno y control de calidad de las carpetas físicas de historias clínicas de papel.
* **Ticketera Automatizada**: Encolamiento automático de impresiones ESC/POS para la ticketera del área de Archivo al confirmarse una cita, agilizando el retiro físico de las historias clínicas.

### 4. Reportes y PDFs Clínicos
* **Generación de FUA**: Impresión digital de la Ficha Única de Atención (FUA) de pacientes SIS por coordenadas en PDF.
* **Reporte HIS**: Generación automatizada de reportes clínicos consolidados en formato horizontal A4 de 25 filas.

---

## 🛠️ Instalación y Configuración del Entorno

### 1. Requisitos Previos
* Python 3.10 o superior.
* MySQL 8.0 o superior (con base de datos local llamada `sis_citas_db` u otra de su preferencia).
* Acceso a base de datos legacy `HISMINSA` (opcional si ya cuenta con la base local inicializada).

### 2. Clonación e Instalación de Dependencias
1. Clonar el repositorio.
2. Crear un entorno virtual de Python y activarlo:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate   # En Windows
   source .venv/bin/activate # En Linux/macOS
   ```
3. Instalar las dependencias de Python:
   ```bash
   pip install -r requirements.txt
   ```

### 3. Configuración de Variables de Entorno (`.env`)
Crear un archivo `.env` en la raíz del proyecto basado en `.env.example`:
```env
DATABASE_URL=mysql+pymysql://user:password@localhost:3006/sis_citas_db
LEGACY_DATABASE_URL=mssql+pyodbc://user:password@legacy-server/HISMINSA?driver=ODBC+Driver+17+for+SQL+Server
TESTING=false
PRINTER_IP=192.168.1.100
PRINTER_PORT=9100
```

### 4. Migraciones de Base de Datos
Ejecutar Alembic para inicializar las tablas de la base de datos MySQL local:
```bash
alembic upgrade head
```

### 5. Carga de Semilla (Datos de Prueba iniciales)
Para poblar la base de datos con catálogos, roles, permisos y administradores de prueba:
```bash
python seed.py
```

### 6. Ejecución del Servidor
Iniciar el servidor web de FastAPI con recarga automática:
```bash
uvicorn main:app --reload
```
Acceda a la aplicación en su navegador en `http://127.0.0.1:8000/web/login`.

---

## 📁 Estructura del Proyecto

```
sis_citas/
├── alembic/                  # Historial de migraciones de la base de datos.
├── app/
│   ├── models/               # Modelos SQLAlchemy (Patient, Service, User, Role, etc.).
│   ├── routers/              # Endpoints HTTP (appointment.py, patient.py, web.py, etc.).
│   ├── services/             # Lógica de negocio (rules_engine.py, sis_validation.py).
│   └── templates/            # Vistas HTML (booking.html, admin_asignaciones.html, base.html).
├── scratch/                  # Scripts de prueba y validaciones.
├── requirements.txt          # Dependencias del proyecto.
├── seed.py                   # Script de datos iniciales / semilla.
├── init_db_hisminsa.py       # Inicializador y mock de la base legacy.
├── import_legacy_schedule.py # Script de importación y ETL de la agenda médica.
└── main.py                   # Punto de entrada de FastAPI.
```

---

## 🧪 Pruebas Unitarias

La suite de pruebas automatizadas valida la lógica del motor de reglas, la carga de datos, impresión de FUAs y asignaciones.

Para ejecutar todas las pruebas unitarias:
```bash
$env:PYTHONPATH='.'; $env:TESTING='true'; .venv\Scripts\python -m unittest scratch.test_print_reports
```
*(Asegúrese de que el entorno `.venv` esté activado y la variable de entorno `TESTING=true` esté configurada para usar una base de datos SQLite en memoria en lugar de escribir a MySQL).*
