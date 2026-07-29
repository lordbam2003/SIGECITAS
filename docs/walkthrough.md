# Walkthrough: Reestructuración de Seguridad (RBAC), ETL Basado en CSV, Inicialización de BD, Autocompletes, Visualización de Referencias, Auditoría de Citas, Hojas HIS, Menú Responsivo, Fecha Flexible y Filtros Avanzados de Agenda

Se han completado y validado con éxito las fases de **Control de Acceso Basado en Roles (RBAC)**, la simplificación del proceso **ETL local**, el **Script de Inicialización**, la **Importación completa de la programación** desde el sistema viejo Yii2, el **Filtrado de Servicios por Usuario**, el **Autocomplete**, la **Visualización y Gestión de Citas Vinculadas a Referencias**, el **Mapeo del Nombre del Establecimiento (EESS) en el PDF del FUA**, la **Visualización de Referencias en el Modal de Detalles de Citas**, el **Módulo de Consulta de Ubicación e Historial de Movimientos de Historias Clínicas**, el **Módulo de Impresión de Hojas HIS y Reportes de Historias Clínicas Pendientes**, el **Módulo de Menú Lateral Adaptativo/Colapsable y Flexibilidad de Fechas de Reserva**, y los **Filtros Avanzados y Relacionados en el Panel de Reserva**.

---

## Cambios Realizados y Resultados Obtenidos

### 1. Reestructuración de Seguridad (RBAC)
- **Catálogo de Permisos Fino:** Definición de un conjunto de permisos atómicos para admisiones, archivo clínico, citas y recursos humanos.
- **Seguridad en el Backend:**
  - El método `has_permission` de `User` resuelve permisos dinámicamente verificando la sesión activa.
  - Protección estricta a nivel de rutas en `app/routers/web.py`, bloqueando accesos no autorizados mediante código HTTP `403 Forbidden`.

### 2. Nuevo ETL Simplificado y Determinista Basado en CSV
- **Migración a Datos Locales:** Se reemplazó la lógica antigua de conexión directa al servidor SQL Server y emparejamiento difuso por la lectura directa de archivos CSV estáticos bajo `app/data/`.

### 3. Script Autónomo de Inicialización (`init_db_hisminsa.py`)
Se ha desarrollado un script completo en la raíz del proyecto para la preparación inicial del sistema listo para producción, el cual realiza limpiezas seguras de las tablas, exportación de base legacy a CSV e importación relacional.

### 4. Importación de la Programación de Profesionales (Yii2)
Se ha implementado el script `import_legacy_schedule.py` para la migración de agendas de turnos activos, aplicando reglas de equivalencia para especialidades (ej. Obstetrica, Medicina Física, etc.).

### 5. Filtrado de Servicios por Usuario (UserServices) y Autocompletes
- **Filtrado de Seguridad:** Si un usuario tiene servicios específicos asignados en `user_servicios`, las vistas y consultas se limitan de forma estricta.
- **Componente Reusable Autocomplete Search:** Se diseñó un componente ligero de JS/CSS integrado globalmente que transforma cualquier dropdown `<select>` grande en una caja de búsqueda interactiva autocomplete con sugerencias.

### 6. Visualización y Gestión de Citas Vinculadas a Referencias
- **Bandeja de Referencias (`/admin/referencias`)**: Muestra dinámicamente el servicio local al cual fue citada la referencia y oculta el formulario si ya cuenta con cita.
- **Bandeja de Pacientes Programados (`/admin/citas`)**: Lista explícitamente el **Número de Referencia** del paciente y el **Nombre del Establecimiento de Origen (EESS)**.

### 7. Integración de Nombre de EESS Origen en el PDF del FUA
- Reemplazo del texto estático `"IPRESS ORIGEN"` por la resolución dinámica del nombre de la IPRESS de procedencia desde `referencias_enriquecidas.json`.

### 8. Visualización de Referencias en el Modal de Detalles de Citas
- Se muestran dinámicamente los campos **N° Referencia** y **EESS Origen** en el modal de detalles de citas programadas.

### 9. Módulo de Consulta de Ubicación e Historial de Movimientos de HCL
- Se reestructuró la vista de archivo mediante un sistema de pestañas (Tabs): Gestión de Préstamos y Consulta de Historias.
- Ofrece búsqueda predictiva y ficha de disponibilidad física (badge verde `"DISPONIBLE EN ARCHIVO"` o badge naranja `"FUERA DE ARCHIVO"`), junto con la tabla de movimientos históricos.

### 10. Módulo de Impresión de Hojas HIS y Reporte de Pendientes
- **Impresión de Hoja HIS Preimpresa (`/web/admin/citas`)**:
  - Incorporación del botón **"Imprimir Hojas HIS"** que abre el modal `#hisPrintModal`.
  - El motor de ReportLab lee y dibuja en los templates exactos `his_a.pdf` (anverso) y `his_b.pdf` (reverso) heredando las coordenadas exactas de la versión Yii2.
- **Reporte de Historias Clínicas Pendientes de Entrega (`/web/archive`)**:
  - Incorporación del botón **"Reporte Pendientes"** en el panel de expedientes.
  - Al presionarlo, un diálogo interactivo de fecha permite descargar en PDF la lista de historias clínicas de pacientes citados que aún no han sido despachadas a consultorio (es decir, en estado de archivo físico).

### 11. Flexibilidad de Fechas de Atención y Sidebar Colapsable/Responsivo
- **Flexibilidad de Fecha en Reserva (`/web/booking`)**:
  - Se modificó la vista de reserva para permitir que el campo de **Fecha de Atención** se deje en blanco por defecto.
  - El backend (`/appointments/shifts`) procesa de manera segura entradas vacías o con espacios en el parámetro `fecha`, permitiendo consultar todos los turnos activos de la especialidad elegida para múltiples días.
  - Las tarjetas de turnos (`shift-card`) ahora muestran dinámicamente tanto la **Fecha de Atención** (`Fecha: AAAA-MM-DD`) como la **Hora** (`Hora: HH:MM - HH:MM`) acompañados de iconos del sistema, para una navegación sumamente intuitiva.
- **Sidebar Colapsable y Adaptativo (base.html)**:
  - Se incorporó un **botón Sandwich** (icono de barras `fa-bars`) en la barra superior de la cabecera.
  - **Comportamiento en Escritorio**: Al hacer clic, colapsa suavemente el menú lateral disminuyendo los márgenes y permitiendo que el área de contenido se expanda al 100% del viewport.
  - **Comportamiento en Móviles**: Por defecto, el menú lateral permanece oculto y, al hacer clic en el botón, se despliega como una barra lateral flotante (`overlay`) para optimizar el espacio disponible.
  - **Visibilidad y Adaptabilidad**: Se agregó `overflow-y: auto;` y comportamiento flex-box para que la barra lateral muestre un scrollbar vertical si el número de opciones de menú o la resolución de pantalla vertical del usuario se reducen, previniendo recortes visuales.

### 12. Filtros Avanzados y Reorganización de Layout de Reservas
- **Endpoint de Relación Profesional-Servicio**:
  - Añadimos la ruta `/appointments/professionals-by-service?service_id=...` para retornar la lista de profesionales asociados de forma activa a la especialidad elegida.
- **Buscadores Avanzados en Reserva (`/web/booking`)**:
  - **Médico / Profesional**: Dropdown dinámico que se carga en cascada al elegir la especialidad/servicio, mostrando únicamente a los profesionales habilitados para el mismo.
  - **Turno**: Selector para filtrar turnos por `MAÑANA` o `TARDE` (removimos la opción de `NOCHE` ya que operativamente solo se manejan estos dos turnos).
  - **Filtro Combinado de 4 Criterios**: La consulta de agendas médicas (`/appointments/shifts`) se actualizó para filtrar simultáneamente por **Especialidad**, **Médico**, **Fecha** y **Turno** (cualquiera de los tres últimos siendo opcional), mostrando de forma instantánea el resultado en las tarjetas informativas.
- **Reorganización Estructural del Layout**:
  - Reubicamos el panel **"2. Filtrar Agenda"** de manera que se posicione a la par (lado derecho) de la tarjeta **"1. Seleccione Paciente"** en una misma fila, equilibrando el peso visual.
  - La sección **"3. Turnos y Horarios Disponibles"** se reubicó al ancho total justo debajo de los filtros.
  - Esto facilita visualizar el listado como un calendario semanal continuo (Lunes a Sábado).
- **Tarjetas Dinámicas con Día de la Semana**:
  - Modificamos el renderizador en JavaScript para que, a partir del campo fecha, calcule el día de la semana (`Lunes`, `Martes`, `Miércoles`, etc.).
  - Las tarjetas ahora muestran un badge distintivo superior que combina el día y el turno (ej. `Lunes - MAÑANA` o `Martes - TARDE`), haciendo el proceso de reserva sumamente visual y amigable.

### 13. Modal de Confirmación y Lógica del Cupo Adicional
- **Modal de Confirmación de Cita (`confirmBookingModal`)**:
  - Reemplazamos la sección de opciones adicionales estática al final de la página por un modal flotante e interactivo de Bootstrap 5.
  - Al hacer clic en un turno disponible (y habiendo seleccionado un paciente), se abre este modal resumiendo los datos de la reserva y mostrando los campos de financiamiento (SIS, Convenios, Particular), Boleta y Referencia correspondientes.
- **Visibilidad y Activación Condicional de Cupo Adicional**:
  - El switch **"Cupo Adicional"** permanece completamente oculto por defecto.
  - Solo se muestra y se activa de manera automática (como obligatorio y editable) si se cumple la doble condición:
    1. El turno seleccionado está agotado (`cupos_disponibles <= 0`) o el operador está fuera de su horario de entrega de citas.
    2. El operador en sesión cuenta con la autorización o permiso correspondiente (`registrar_citas_adicionales`).
  - En caso de que se requiera cupo adicional (agenda llena u horario vencido) pero el operador no cuente con dicho permiso, el sistema bloquea inmediatamente la selección mostrando un aviso de advertencia claro.
- **Bypass de Reglas Horarias en Backend**:
  - Actualizamos el motor de reglas de negocio (`RulesEngine`) en el servidor para que, si `is_adicional` es verdadero, se omita el bloqueo del horario de admisión ordinario, permitiendo que operadores autorizados registren estas citas especiales en cualquier momento.
- **Remoción de Bandera Cita Web**:
  - Eliminamos el switch de Cita Web de la interfaz y del proceso de envío, ya que su funcionalidad completa formará parte de un release posterior.

### 14. Filtro Dinámico de Financiadores y Rol Jefe de Admisión
- **API de Convenios Activos (`/patients/{patient_id}/active-agreements`)**:
  - Implementamos una ruta en el backend para consultar las cartas de garantía y autorizaciones de convenio activas del paciente.
- **Validación y Filtrado Dinámico de Opciones de Financiamiento**:
  - Al seleccionar un paciente, realizamos la validación en tiempo real:
    - Si el paciente cuenta con **SIS Activo**, la opción de financiamiento "SIS" se habilita y se preselecciona de forma automática.
    - Si el paciente cuenta con autorizaciones de **Convenios Activos**, esos convenios específicos se habilitan en el dropdown.
    - La opción de financiamiento **Particular (USUARIO)** siempre permanece disponible y habilitada.
    - Si el paciente no tiene ni SIS Activo ni convenios registrados en estado activo, todas las demás opciones se deshabilitan y ocultan, quedando únicamente "Particular (USUARIO)" como opción disponible.
- **Acceso Restringido a Citas Exoneradas**:
  - La opción de financiamiento **Exonerado** se filtra dinámicamente y solo se habilita si el operador cuenta con el permiso `exonerar_cita`.
- **Nuevo Rol Jefe de Admisión**:
  - Registramos y migramos en la base de datos el nuevo rol **`JEFE_ADMISION`** (Jefe de Admisión de Citas) el cual hereda todos los permisos ordinarios de admisión (`ver_citas`, `imprimir_fua`, `registrar_citas`) e incorpora los permisos especiales de **`exonerar_cita`** y **`registrar_citas_adicionales`**.

### 15. Validación de Restricciones Biológicas en el Cliente
- **Enriquecimiento del Endpoint de Agendas**:
  - Incorporamos en la respuesta del listado de turnos (`/appointments/shifts`) los campos de regla biológica del servicio: `sexo_permitido`, `edad_minima` y `edad_maxima`.
- **Validación al Hacer Clic en el Turno (`selectShift`)**:
  - Añadimos la validación en tiempo real cuando el operador selecciona un turno en el lado del cliente (JS):
    - **Validación de Sexo**: Compara el sexo del paciente con la restricción del servicio. Para máxima seguridad contra inconsistencias de red o caché, el validador JS evalúa múltiples variantes de propiedades (`sex`/`sexo` del paciente, `sexo_permitido`/`sexo` del servicio) en mayúsculas sin espacios (`.trim().toUpperCase()`). Si hay inconsistencia (ej. hombre seleccionando Ginecología), bloquea la acción inmediatamente lanzando una alerta explícita y no abre el modal de confirmación.
    - **Validación de Edad**: Calcula la edad exacta del paciente a la fecha programada de la cita médica y valida que cumpla con los límites de `edad_minima` y/o `edad_maxima` del servicio, impidiendo la selección si está fuera del rango biológico.
- **Sincronización Dinámica de Sexo desde el Webservice del SIS**:
  - Corregimos el parser en `SisValidationService` para extraer dinámicamente el campo de género/sexo (`sexo`, `genero`, `sex`) retornado por el servicio web real del SIS.
  - Reemplazamos la asignación estática (`sexo="F"`) en el registro local del paciente en `patient.py`, asegurando que los nuevos pacientes masculinos sincronizados en tiempo real queden correctamente guardados como `'M'` y se aplique correctamente la restricción del servicio.
- **Filtro Preventivo en el Buscador de Especialidad**:
  - Inyectamos los atributos de restricción biológica (`data-sexo`, `data-min-edad`, `data-max-edad`) en las opciones del selector Jinja2 de especialidades.
  - Modificamos el componente de autocompletado en `base.html` para ignorar y saltar las opciones deshabilitadas (`opt.disabled`).
  - Implementamos la función `filterServicesByPatient()` en `booking.html` para que, al seleccionar un paciente (ej. varón como Bitler Arriola Mora, DNI `44335195`), evalúe las reglas y deshabilite los servicios incompatibles (como Ginecología), de manera que no figuren en la lista de autocompletado de especialidades ni puedan ser buscados o seleccionados por el operador.
- **Reseteo Preventivo al Cambiar de Paciente**:
  - Al cambiar o buscar un nuevo paciente en la interfaz, el sistema automáticamente deselecciona y quita el resalto de cualquier tarjeta de turno previamente elegida para evitar programaciones inconsistentes.

### 16. Soporte a Servicios Exonerables y Visibilidad Dinámica de Boleta
- **Columna `exonerable` en la tabla de Servicios**:
  - Agregamos la columna `exonerable` (VARCHAR(10) NOT NULL DEFAULT 'NO') a la tabla `servicios`.
  - Actualizamos el modelo SQLAlchemy `Service` en `appointment.py` y expusimos esta propiedad en la respuesta JSON de turnos (`/appointments/shifts`).
- **Exoneración Flexible Basada en Servicio (Frontend y Backend)**:
  - Modificamos `applyFinancingFilters` en `booking.html` para recibir el parámetro `isServiceExonerable`.
  - Si un servicio está configurado como exonerable (`exonerable === "SI"`), la opción de financiamiento **Exonerado** se habilitará y se podrá seleccionar directamente, saltándose las restricciones ordinarias de permisos del operador.
  - En el backend, actualizamos el motor de reglas en `rules_engine.py` para permitir la reserva de citas bajo el financiamiento "Exonerado" si el servicio tiene `exonerable == "SI"`, sin importar que el operador cuente o no con el permiso de exoneración (`exonerar_cita` o `entregar_citas_exoneradas`).
- **Visibilidad Dinámica Obligatoria de Boleta para Pacientes Particulares**:
  - Aseguramos que `onFinanciadorChanged()` sea invocado al final de `applyFinancingFilters` para sincronizar perfectamente la visibilidad del contenedor del campo "Número de Boleta de Caja" (`#boleta-input-container`).
  - Si el paciente solo tiene disponible el financiamiento "Particular" (USUARIO), el dropdown se forzará al valor `"1"` ("Particular") y mostrará de manera obligatoria el input para ingresar la boleta de caja al abrir el modal de confirmación.
- **Administración de Propiedad Exonerable en Panel de Control**:
  - En la pestaña **Especialidades (Servicios)** del panel de control de asignaciones (`admin_asignaciones.html`), añadimos la columna **Exonerable** a la tabla para visualizar el estado actual (`SÍ`/`NO`) de cada servicio.
  - Añadimos el interruptor de tipo switch **"Servicio Exonerable"** en el formulario modal `#service-form`, vinculándolo para que cuando sea editado o creado un servicio, se actualice en la base de datos a través de la ruta `/admin/servicios/save` en `web.py`.
- **Switches Interactivos en Listado de Especialidades**:
  - Reemplazamos los badges estáticos en la tabla del panel de control por elementos switch interactivos para los campos **Requiere Referencia** y **Exonerable**.
  - Creamos el endpoint `/web/admin/servicios/{service_id}/toggle-field` en `web.py` para procesar y persistir la conmutación de estos atributos lógicos asíncronamente.
  - Implementamos la función JS `toggleServiceField(checkbox)` en `admin_asignaciones.html` para despachar la actualización vía fetch y mostrar notificaciones Toast asíncronas con SweetAlert2 ante cada cambio.
- **Límite de 1 Cita por Día por Paciente**:
  - Implementamos una validación en `RulesEngine.validate_booking_rules` que comprueba si el paciente ya tiene alguna cita activa (`RESERVADA`, `CONFIRMADA`, `ATENDIDA`) en la misma fecha del turno destino.
  - Si ya existe una cita activa para ese día, la validación deniega la reserva con un mensaje claro que detalla la especialidad y el estado de la cita preexistente, impidiendo programaciones duplicadas.
  - Agregamos la prueba unitaria `test_booking_duplicate_daily_limit` en `test_print_reports.py` para verificar que el backend bloquee correctamente los intentos de duplicar citas el mismo día, y adaptamos `test_booking_exonerable_service` para limpiar su cita previa antes de evaluar. Ambas pruebas pasan satisfactoriamente.
