# Guía de Base de Datos y Lógica del Motor de Reglas

Esta guía detalla la estructura relacional de la base de datos MySQL (Fase 1) y el flujo de ejecución lógica del motor de reglas de reserva (`RulesEngine`).

---

## 🗄️ 1. Estructura de Base de Datos (MySQL)

### Diagrama de Relaciones Principal (MER)

```mermaid
erDiagram
    pacientes ||--o{ citas : tiene
    financiadores ||--o{ citas : financia
    programacion_turnos ||--o{ citas : asigna
    servicios ||--o{ programacion_turnos : contiene
    profesionales ||--o{ programacion_turnos : atiende
    referencias ||--o{ citas : autoriza
    pacientes ||--o{ referencias : pertenece
    users ||--o{ user_roles : asigna
    roles ||--o{ user_roles : agrupa
```

### Tablas Críticas y Campos Especiales

1. **`pacientes`**:
   - `id_financiador`: Vinculación por defecto (1: Particular, 2: SIS, otros).
   - Cumple con la NTS 139 (almacena dirección, sexo, teléfono, fecha de nacimiento, historia clínica, etc.).

2. **`servicios`** (Especialidades):
   - `requiere_referencia` (Boolean): Si es `True`, obliga a que los pacientes SIS cuenten con una referencia válida.
   - `exonerable` (VARCHAR): Si es `"SI"`, permite la exoneración rápida de citas independientemente de los permisos individuales del operador.
   - `sexo_permitido` (VARCHAR): Filtro biológico ('M' o 'F').
   - `edad_minima` y `edad_maxima` (Integer): Filtros biológicos de rango de edad.

3. **`citas`**:
   - `estado`: `"RESERVADA"`, `"ATENDIDA"`, `"CANCELADA"`, `"REPROGRAMADA"`.
   - `id_cita_reprogramada`: Enlace recursivo en caso de reprogramaciones.
   - `numero_comprobante`: Almacena el número de boleta de caja obligatorio para pacientes Particulares.

---

## ⚙️ 2. Lógica del Motor de Reglas (`RulesEngine`)

El motor de reglas se ejecuta en el archivo [rules_engine.py](file:///D:/tmp/test_cita/sis_citas/app/services/rules_engine.py) y evalúa los siguientes pasos de forma secuencial al agendar una cita:

```
               [Inicio: Reservar Cita]
                          │
                          ▼
           ¿Cumple Restricción de Sexo? ──(No)──► [Bloquear]
                          │ (Sí)
                          ▼
           ¿Cumple Rango de Edad? ────────(No)──► [Bloquear]
                          │ (Sí)
                          ▼
           ¿Tiene otra cita hoy? ─────────(Sí)──► [Bloquear]
                          │ (No)
                          ▼
           ¿El servicio es Exonerable?
             │ (Sí)                 │ (No)
             ▼                      ▼
      [Omitir Permiso]      ¿Operador tiene Permiso? ──(No)──► [Bloquear]
             │                      │ (Sí)
             └──────────┬───────────┘
                        ▼
                ¿Es Paciente SIS?
             │ (Sí)                 │ (No)
             ▼                      ▼
      ¿Requiere Referencia?  ¿Carta de Garantía válida? ──(No)──► [Bloquear]
       │ (Sí)         │ (No)        │ (Sí)
       ▼              └──────┬──────┘
  ¿Referencia                │
  Aprobada? ──(No)──► [Bloque]
       │ (Sí)                │
       └─────────────────────┴───► [Reserva Permitida]
```

### Detalle de Métodos Clave

* **`validate_booking_rules(db, patient_id, service_id, programacion_id, operator_id, is_adicional, financiador_id)`**:
  1. Recupera y valida la existencia del paciente y del turno (`ProgramacionTurno`).
  2. Calcula la edad exacta del paciente a la fecha del turno programado.
  3. Ejecuta la validación de sexo permitiendo únicamente mayúsculas sin espacios (`M` o `F`).
  4. Ejecuta la validación de límites de edad.
  5. Ejecuta la regla de **Cita Única Diaria** buscando si el paciente ya tiene otra cita en estado activo en el mismo día.
  6. Si el financiamiento solicitado es `EXONERADO` (ID = 11):
     - Si el servicio es exonerable (`service.exonerable == "SI"`), permite la reserva.
     - Si no, valida que el operador en sesión (`User`) disponga de los permisos `exonerar_cita` o `entregar_citas_exoneradas` en base a sus roles activos.
  7. Si el financiamiento solicitado es `SIS` (ID = 2):
     - Comprueba si el servicio requiere referencia (`service.requiere_referencia`).
     - Si es requerido, busca una referencia en estado `"APROBADA"` emitida por otra IPRESS de origen hacia la especialidad de destino para este paciente.
  8. Si el financiamiento es de tipo `CONVENIO` (ej. SOAT, SALUDPOL):
     - Busca una `AutorizacionConvenio` activa asociada al paciente, asegurando que la fecha límite no haya expirado y que los cupos autorizados no se hayan agotado.
