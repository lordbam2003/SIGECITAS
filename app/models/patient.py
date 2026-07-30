from sqlalchemy import Column, Integer, String, Date, CHAR, ForeignKey, DateTime, func, BigInteger
from sqlalchemy.orm import relationship
from app.database import Base

class TipoDocumento(Base):
    __tablename__ = "tipos_documento"

    id = Column(Integer, primary_key=True)
    abrev_tipo_doc = Column(String(20), nullable=False)
    descripcion_tipo_documento = Column(String(250), nullable=False)

class Financiador(Base):
    __tablename__ = "financiadores"

    id = Column(Integer, primary_key=True) # 1: SIS, 2: Particular, 3: SALUDPOL, etc.
    descripcion = Column(String(100), nullable=False)
    tipo = Column(String(20), nullable=False) # PUBLICO, PRIVADO, CONVENIO

class Patient(Base):
    __tablename__ = "pacientes"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    nro_historia_clinica = Column(String(50), unique=True, nullable=False, index=True)
    id_tipo_documento = Column(Integer, ForeignKey("tipos_documento.id"), nullable=False)
    numero_documento = Column(String(30), nullable=False, index=True)
    nombres = Column(String(100), nullable=False)
    apellido_paterno = Column(String(100), nullable=False)
    apellido_materno = Column(String(100), nullable=False)
    fecha_nacimiento = Column(Date, nullable=True)
    sexo = Column(CHAR(1), nullable=False) # M/F
    grupo_sanguineo = Column(String(5), nullable=True)
    factor_rh = Column(String(5), nullable=True)
    domicilio_actual = Column(String(255), nullable=True)
    domicilio_procedencia = Column(String(255), nullable=True)
    telefono = Column(String(20), nullable=True)
    numero_seguro = Column(String(50), nullable=True) # Nro SIS o seguro
    id_financiador = Column(Integer, ForeignKey("financiadores.id"), nullable=False)
    estado_civil = Column(String(20), nullable=True)
    grado_instruccion = Column(String(50), nullable=True)
    ocupacion = Column(String(100), nullable=True)
    religion = Column(String(50), nullable=True)
    acompanante_nombre = Column(String(150), nullable=True)
    acompanante_dni = Column(String(8), nullable=True)
    id_ipress = Column(String(10), nullable=True) # RENIPRESS de adscripcion
    categoria_ipress = Column(String(10), nullable=True)
    
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    # Relaciones
    tipo_documento = relationship("TipoDocumento")
    financiador = relationship("Financiador")
    
    @property
    def full_name(self) -> str:
        return f"{self.apellido_paterno} {self.apellido_materno}, {self.nombres}"
