from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, BigInteger, TEXT, CHAR, func
from sqlalchemy.orm import relationship
from app.database import Base

class CitaCambioEstado(Base):
    __tablename__ = "citas_cambios_estado"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    id_cita = Column(BigInteger, ForeignKey("citas.id", ondelete="CASCADE"), nullable=False, index=True)
    estado_anterior = Column(String(20), nullable=False)
    estado_nuevo = Column(String(20), nullable=False)
    fecha_cambio = Column(DateTime, default=func.now(), nullable=False)
    cambiado_por = Column(Integer, ForeignKey("users.id"), nullable=False)
    motivo = Column(String(255), nullable=True)

    cita = relationship("Appointment")
    usuario = relationship("User")

class MovimientoHistoria(Base):
    __tablename__ = "movimientos_historias"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    id_paciente = Column(BigInteger, ForeignKey("pacientes.id"), nullable=False, index=True)
    id_cita = Column(BigInteger, ForeignKey("citas.id"), nullable=True) # Opcional si es por cita programada
    origen = Column(String(100), default="ARCHIVO", nullable=False)
    destino = Column(String(50), nullable=False) # SERVICIO, HOSPITALIZACION, CALIDAD, ARCHIVO, OTRO
    detalle_destino = Column(String(250), nullable=True) # ej. "Consultorio Medicina 3", "Auditoria de Calidad"
    
    responsable_entrega = Column(Integer, ForeignKey("users.id"), nullable=False) # Personal de Archivo
    responsable_recepcion = Column(String(150), nullable=True) # Persona que recibe en destino
    fecha_salida = Column(DateTime, default=func.now(), nullable=False)
    
    fecha_retorno = Column(DateTime, nullable=True) # Permanece NULL si está afuera
    recibido_retorno_por = Column(Integer, ForeignKey("users.id"), nullable=True) # Personal de Archivo que la recibe de vuelta
    observaciones = Column(TEXT, nullable=True)

    paciente = relationship("Patient")
    cita = relationship("Appointment")
    entregador = relationship("User", foreign_keys=[responsable_entrega])
    recibidor_retorno = relationship("User", foreign_keys=[recibido_retorno_por])

class SystemConfig(Base):
    __tablename__ = "configuraciones_sistema"

    id = Column(Integer, primary_key=True, autoincrement=True)
    clave = Column(String(100), unique=True, nullable=False, index=True) # ej. "HORARIO_ENTREGA_ADMISION"
    valor = Column(TEXT, nullable=False) # ej. "{"start": "07:00:00", "end": "08:00:00"}"
    descripcion = Column(String(255), nullable=True)

class ColaImpresion(Base):
    __tablename__ = "cola_impresion"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    id_cita = Column(BigInteger, ForeignKey("citas.id", ondelete="CASCADE"), nullable=False, index=True)
    estado_impresion_PN = Column(CHAR(1), default="N", nullable=False, index=True) # N: Pendiente, Y: Impreso
    fecha_creacion = Column(DateTime, default=func.now(), nullable=False)
    fecha_impresion = Column(DateTime, nullable=True)

    cita = relationship("Appointment")
