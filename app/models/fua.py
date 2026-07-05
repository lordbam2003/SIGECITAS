from sqlalchemy import Column, Integer, String, Date, DateTime, func, BigInteger
from app.database import Base

class Fua(Base):
    __tablename__ = "fua_registros"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    nro = Column(Integer, default=0, nullable=False)
    documento = Column(String(30), nullable=False, index=True)
    nombre = Column(String(100), nullable=False)
    apellido_p = Column(String(100), nullable=False)
    apellido_m = Column(String(100), nullable=False)
    hcl = Column(String(50), nullable=False)
    cod_asegurado = Column(String(50), nullable=True)
    sex = Column(String(2), nullable=True) # M / F
    fecha_atencion = Column(Date, nullable=False)
    nac = Column(String(30), nullable=True) # Fecha de nacimiento
    tipo_doc = Column(Integer, default=1, nullable=False)
    
    ref_nro_hoja = Column(String(50), nullable=True)
    ref_ipress_id = Column(String(20), nullable=True)
    ref_ipress_nombre = Column(String(250), nullable=True)
    
    created_at = Column(DateTime, default=func.now(), nullable=False)
    created_by = Column(Integer, nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)
    modified_by = Column(Integer, nullable=False)
