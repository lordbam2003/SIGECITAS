from sqlalchemy import Column, Integer, String, Date, Time, DateTime, CHAR, ForeignKey, Boolean, BigInteger, func
from sqlalchemy.orm import relationship
from app.database import Base

class Service(Base):
    __tablename__ = "servicios"

    id = Column(Integer, primary_key=True, autoincrement=True)
    codigo_ups = Column(String(10), unique=True, nullable=False, index=True)
    nombre = Column(String(150), nullable=False)
    requiere_referencia = Column(Boolean, default=True, nullable=False)
    autorizacion_primera_atencion = Column(Boolean, default=False, nullable=False)

    # Nuevos atributos de validación biológica/edad configurables
    sexo_permitido = Column(CHAR(1), nullable=True) # M, F, NULL (ambos)
    edad_minima = Column(Integer, nullable=True) # En años (ej. 11 años para ginecología)
    edad_maxima = Column(Integer, nullable=True) # En años (ej. 10 años para pediatría)
    activo = Column(Boolean, default=True, nullable=False)
    exonerable = Column(String(10), default="NO", nullable=False)

    profesionales = relationship("Professional", secondary="profesional_servicios", back_populates="servicios")
    turnos = relationship("ProgramacionTurno", back_populates="servicio")

class ProgramacionTurno(Base):
    __tablename__ = "programacion_turnos"

    id = Column(Integer, primary_key=True, autoincrement=True)
    id_profesional = Column(Integer, ForeignKey("profesionales.id"), nullable=False)
    id_servicio = Column(Integer, ForeignKey("servicios.id"), nullable=False)
    fecha = Column(Date, nullable=False, index=True)
    hora_inicio = Column(Time, nullable=False)
    hora_fin = Column(Time, nullable=False)
    cupos_totales = Column(Integer, nullable=False)
    cupos_disponibles = Column(Integer, nullable=False)
    intervalo_minutos = Column(Integer, default=15, nullable=False)
    estado = Column(String(20), default="ACTIVO", nullable=False) # ACTIVO, SUSPENDIDO, SUSTITUIDO, CONTINGENCIA
    id_profesional_sustituto = Column(Integer, ForeignKey("profesionales.id"), nullable=True)
    motivo_contingencia = Column(String(255), nullable=True)
    turno = Column(String(20), nullable=False) # MAÑANA, TARDE, NOCHE

    # Relaciones
    profesional = relationship("Professional", foreign_keys=[id_profesional])
    profesional_sustituto = relationship("Professional", foreign_keys=[id_profesional_sustituto])
    servicio = relationship("Service", back_populates="turnos")
    citas = relationship("Appointment", back_populates="programacion")

class Referencia(Base):
    __tablename__ = "referencias"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    id_paciente = Column(BigInteger, ForeignKey("pacientes.id"), nullable=False)
    numero_referencia = Column(String(50), nullable=False, index=True)
    codigo_ipress_origen = Column(String(10), nullable=False)
    fecha_emision = Column(Date, nullable=False)
    id_servicio_destino = Column(Integer, ForeignKey("servicios.id"), nullable=False)
    diagnostico_cie10 = Column(String(10), nullable=False)
    estado = Column(String(20), default="APROBADA", nullable=False) # PENDIENTE, APROBADA, USADA, VENCIDA
    autorizado_por = Column(Integer, ForeignKey("users.id"), nullable=True)
    fecha_autorizacion = Column(DateTime, nullable=True)

    # Relaciones
    paciente = relationship("Patient")
    servicio_destino = relationship("Service")
    autorizador = relationship("User")

class AutorizacionConvenio(Base):
    __tablename__ = "autorizaciones_convenio"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    id_paciente = Column(BigInteger, ForeignKey("pacientes.id"), nullable=False)
    id_financiador = Column(Integer, ForeignKey("financiadores.id"), nullable=False)
    numero_carta_garantia = Column(String(50), nullable=False, index=True)
    fecha_emision = Column(Date, nullable=False)
    fecha_limite = Column(Date, nullable=False)
    cupos_autorizados = Column(Integer, nullable=False)
    cupos_usados = Column(Integer, default=0, nullable=False)
    estado = Column(String(20), default="ACTIVO", nullable=False) # ACTIVO, AGOTADO, VENCIDO, ANULADO
    autorizado_por = Column(Integer, ForeignKey("users.id"), nullable=False) # Personal de Seguros
    created_at = Column(DateTime, default=func.now(), nullable=False)

    # Relaciones
    paciente = relationship("Patient")
    financiador = relationship("Financiador")
    autorizador = relationship("User")
    servicios_coberturados = relationship("Service", secondary="autorizacion_servicios")

# Tabla intermedia de servicios cubiertos en la carta de garantía
class AutorizacionServicio(Base):
    __tablename__ = "autorizacion_servicios"

    id_autorizacion = Column(BigInteger, ForeignKey("autorizaciones_convenio.id", ondelete="CASCADE"), primary_key=True)
    id_servicio = Column(Integer, ForeignKey("servicios.id", ondelete="CASCADE"), primary_key=True)

class Appointment(Base):
    __tablename__ = "citas"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    id_paciente = Column(BigInteger, ForeignKey("pacientes.id"), nullable=False)
    id_programacion = Column(Integer, ForeignKey("programacion_turnos.id"), nullable=False)
    fecha_hora = Column(DateTime, nullable=False, index=True)
    numero_cupo = Column(Integer, nullable=False)
    id_financiador = Column(Integer, ForeignKey("financiadores.id"), nullable=False)
    id_referencia = Column(BigInteger, ForeignKey("referencias.id"), nullable=True)
    id_autorizacion_convenio = Column(BigInteger, ForeignKey("autorizaciones_convenio.id"), nullable=True)
    estado = Column(String(20), default="RESERVADA", nullable=False) # RESERVADA, ATENDIDA, CANCELADA, REPROGRAMADA
    id_cita_reprogramada = Column(BigInteger, ForeignKey("citas.id"), nullable=True)
    numero_comprobante = Column(String(50), nullable=True)
    
    # Banderas operativas
    es_cita_web = Column(Boolean, default=False, nullable=False)
    es_adicional = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime, default=func.now(), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=False)

    # Relaciones
    paciente = relationship("Patient")
    programacion = relationship("ProgramacionTurno", back_populates="citas")
    financiador = relationship("Financiador")
    referencia = relationship("Referencia")
    autorizacion_convenio = relationship("AutorizacionConvenio")
    cita_reprogramada = relationship("Appointment", remote_side=[id])
    creador = relationship("User", foreign_keys=[created_by])
    editor = relationship("User", foreign_keys=[updated_by])
