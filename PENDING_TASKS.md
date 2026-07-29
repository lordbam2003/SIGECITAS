# Tareas Pendientes (TODO / Roadmap Futuro)

Este archivo detalla las características, optimizaciones y módulos adicionales planificados para las siguientes fases del proyecto de Modernización del HIS.

---

## 📅 Próximos Pasos (Fase 1.5 - Estabilización y Optimización)

- [ ] **Módulo de Reprogramaciones por Contingencias**:
  - Implementar en la interfaz de administración la opción de reprogramar en lote todas las citas de un turno si un profesional falta por contingencia, permitiendo reasignar el profesional o el consultorio de forma directa.
- [ ] **Optimización del Consumo del ETL**:
  - Añadir soporte para colas de mensajería (ej. RabbitMQ o Redis Queue) para que el proceso ETL incremental se ejecute de fondo sin afectar los recursos del servidor web FastAPI.
- [ ] **Validación Biométrica RENIEC**:
  - Integrar el API de consulta de DNI de RENIEC (u otro proveedor del Estado) para autocompletar y verificar la filiación de los pacientes al registrarlos en la plataforma.

---

## 🔒 Fase 2 - Seguridad, Roles y Auditoría Avanzada

- [ ] **Autenticación con Proveedor Externo**:
  - Implementar integración con Single Sign-On (SSO) institucional o protocolo OAuth2 / OpenID Connect.
- [ ] **Auditoría de Acciones de Datos PII**:
  - Registrar logs detallados de auditoría inmutable (ej: quién visualizó la historia clínica o modificó el DNI del paciente) cumpliendo con regulaciones de protección de datos médicos.
- [ ] **Reporte Dinámico de Indicadores Clínicos (Dashboard)**:
  - Diseñar un módulo de reportes analíticos gráficos en tiempo real sobre la productividad de turnos, tasa de ausentismo (no-show), y volumen de exoneraciones.
