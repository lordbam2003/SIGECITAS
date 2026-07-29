import os
import sys
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

# Base para los modelos declarativos de MySQL
Base = declarative_base()

# Detectar si estamos ejecutando pruebas unitarias
IS_TESTING = (
    os.getenv("TESTING") == "true"
    or "unittest" in sys.modules
    or "pytest" in sys.modules
    or any("test" in arg for arg in sys.argv)
)

# Motores de base de datos
# MySQL App Database
if IS_TESTING:
    mysql_engine = create_engine(
        settings.mysql_url,
        poolclass=NullPool,
        pool_pre_ping=True
    )
else:
    mysql_engine = create_engine(
        settings.mysql_url, 
        pool_size=10, 
        max_overflow=20, 
        pool_recycle=3600,
        pool_pre_ping=True
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=mysql_engine)

# SQL Server HISMINSA Legacy Database
if IS_TESTING:
    mssql_engine = create_engine(
        settings.mssql_url,
        poolclass=NullPool,
        pool_pre_ping=True
    )
else:
    mssql_engine = create_engine(
        settings.mssql_url,
        pool_recycle=1800,
        pool_pre_ping=True
    )
MssqlSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=mssql_engine)

# SQL Server GALENHOS Legacy Database
if IS_TESTING:
    galenhos_engine = create_engine(
        settings.galenhos_url,
        poolclass=NullPool,
        pool_pre_ping=True
    )
else:
    galenhos_engine = create_engine(
        settings.galenhos_url,
        pool_recycle=1800,
        pool_pre_ping=True
    )
GalenhosSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=galenhos_engine)

# Dependencias para FastAPI (obtención de sesiones en endpoints)
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_mssql_db():
    db = MssqlSessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_galenhos_db():
    db = GalenhosSessionLocal()
    try:
        yield db
    finally:
        db.close()
