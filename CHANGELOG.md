# Changelog (Historial de Cambios)

Todos los cambios notables en este proyecto serán documentados en este archivo.

---

## [1.2.0] - 2026-07-14
### Added
- **Restricción de 1 Cita Diaria por Paciente**:
  - Implementación de lógica en `RulesEngine.validate_booking_rules` para bloquear reservas si el paciente ya tiene alguna cita activa (`RESERVADA`, `CONFIRMADA`, `ATENDIDA`) en la misma fecha de atención.
  - Retorno de un mensaje de error descriptivo indicando la especialidad y el estado de la cita preexistente.
  - Prueba unitaria `test_booking_duplicate_daily_limit` en `test_print_reports.py`.
- **Switches Interactivos en Tabla de Especialidades**:
  - Reemplazo de los badges estáticos de **Requiere Referencia** y **Exonerable** por controles switch Bootstrap interactivos en la tabla del panel de control de especialidades.
  - Nueva ruta `/web/admin/servicios/{service_id}/toggle-field` en `web.py` para persistir la conmutación de estos atributos de forma asíncrona.
  - Función JavaScript asíncrona `toggleServiceField` en `admin_asignaciones.html` con retroalimentación visual no invasiva mediante SweetAlert2.

### Fixed
- **Nesting HTML en Panel de Administración**:
  - Corrección de la etiqueta de cierre `</div>` huérfana en la pestaña *Especialidades (Servicios)* que descolocaba la tabla, el buscador y el paginador.

---

## [1.1.0] - 2026-07-13
### Added
- **Control de Especialidades Exonerables**:
  - Columna `exonerable` (VARCHAR(10) NOT NULL DEFAULT 'NO') en la tabla `servicios` y modelo SQLAlchemy `Service`.
  - Exoneración directa: Si el servicio está configurado como exonerable (`exonerable = "SI"`), se permite agendar la cita bajo financiamiento *Exonerado* directamente, omitiendo las validaciones de permisos del operador en el backend.
  - Añadido el control switch "Servicio Exonerable" en el formulario modal `#service-form` y listado de especialidades.
  - Endpoint de guardado de especialidades `/admin/servicios/save` en `web.py` adaptado para capturar y persistir este campo.
- **Sincronización Automática de Sexo desde SIS**:
  - El parseador del webservice de SIS en `sis_validation_service.py` y el endpoint `/patients/search` ahora extraen dinámicamente el sexo real del paciente (`M` o `F`) en lugar de forzar `"F"` por defecto.
- **Visibilidad Dinámica de Boleta de Caja**:
  - En `booking.html`, si el paciente solo tiene disponible el financiamiento "Particular" (USUARIO), el sistema fuerza la selección y despliega de forma obligatoria el campo para registrar el "Número de Boleta de Caja" al confirmar la cita.

---

## [1.0.0] - 2026-07-12
### Added
- **Núcleo de Citas, Filiación y ETL**:
  - Modelos base para Filiación de Pacientes (conforme a NTS 139), Servicios, Profesionales, Citas y Referencias.
  - Tareas de ETL incremental de pacientes y agendas de SQL Server 2005 (`HISMINSA`) a MySQL 8.x.
  - Módulo de Archivo para la trazabilidad de historias clínicas físicas.
  - Impresión de tickets ESC/POS y FUAs.
  - Motor de reglas de reserva inicial.
