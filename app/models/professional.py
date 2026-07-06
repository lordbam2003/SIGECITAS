from sqlalchemy import Column, Integer, String, Boolean, ForeignKey, Table, DateTime, func
from sqlalchemy.orm import relationship
from app.database import Base

class ColegioProfesional(Base):
    __tablename__ = "colegios_profesionales"

    id_colegio = Column(String(2), primary_key=True) # CMP, CEP, etc.
    descripcion_colegio = Column(String(250), nullable=False)

class Profesion(Base):
    __tablename__ = "profesiones"

    id_profesion = Column(String(2), primary_key=True)
    descripcion_profesion = Column(String(150), nullable=False)
    id_colegio = Column(String(2), ForeignKey("colegios_profesionales.id_colegio"), nullable=True)

    colegio = relationship("ColegioProfesional")

# Tabla intermedia de relación operativa Profesional-Servicios
class ProfessionalService(Base):
    __tablename__ = "profesional_servicios"

    id_profesional = Column(Integer, ForeignKey("profesionales.id", ondelete="CASCADE"), primary_key=True)
    id_servicio = Column(Integer, ForeignKey("servicios.id", ondelete="CASCADE"), primary_key=True)

class Professional(Base):
    __tablename__ = "profesionales"

    id = Column(Integer, primary_key=True, autoincrement=True)
    nombres = Column(String(100), nullable=False)
    apellido_paterno = Column(String(100), nullable=False)
    apellido_materno = Column(String(100), nullable=False)
    id_tipo_documento = Column(Integer, ForeignKey("tipos_documento.id"), nullable=False)
    numero_documento = Column(String(30), nullable=False, index=True)
    id_profesion = Column(String(2), ForeignKey("profesiones.id_profesion"), nullable=False)
    numero_colegiatura = Column(String(30), nullable=True)
    activo = Column(Boolean, default=True, nullable=False)

    # Relaciones
    tipo_documento = relationship("TipoDocumento")
    profesion = relationship("Profesion")
    servicios = relationship("Service", secondary="profesional_servicios", back_populates="profesionales")

    @property
    def full_name(self) -> str:
        return f"{self.apellido_paterno} {self.apellido_materno}, {self.nombres}"

class ProfessionalAssignmentLog(Base):
    __tablename__ = "auditoria_asignacion_profesionales"

    id = Column(Integer, primary_key=True, autoincrement=True)
    id_profesional = Column(Integer, ForeignKey("profesionales.id", ondelete="CASCADE"), nullable=False)
    id_servicio = Column(Integer, ForeignKey("servicios.id", ondelete="CASCADE"), nullable=False)
    accion = Column(String(50), nullable=False) # ASIGNAR, DESASIGNAR
    fecha_registro = Column(DateTime, default=func.now(), nullable=False)
    registrado_por = Column(Integer, ForeignKey("users.id"), nullable=False)
    observaciones = Column(String(255), nullable=True)

    profesional = relationship("Professional")
    servicio = relationship("Service")
    usuario = relationship("User")
