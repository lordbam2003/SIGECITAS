import os
import sys
import pymysql
from sqlalchemy import create_engine, text

# Asegurar que el directorio raíz del proyecto esté en sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.config import settings
from app.database import Base, mysql_engine
from seed import seed_all

def initialize_database():
    print("=" * 70)
    print("🚀 INICIALIZADOR DE BASE DE DATOS - SIGECITAS HQ")
    print("=" * 70)

    db_host = settings.MYSQL_HOST
    db_port = settings.MYSQL_PORT
    db_user = settings.MYSQL_USER
    db_pass = settings.MYSQL_PASSWORD
    db_name = settings.MYSQL_DB

    print(f"📡 Conectando al servidor MySQL en {db_host}:{db_port} como usuario '{db_user}'...")

    # 1. Crear la base de datos si no existe
    try:
        connection = pymysql.connect(
            host=db_host,
            port=db_port,
            user=db_user,
            password=db_pass,
            charset="utf8mb4"
        )
        with connection.cursor() as cursor:
            print(f"🛠️  Verificando/Creando la base de datos '{db_name}'...")
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
        connection.commit()
        connection.close()
        print(f"✅ Base de datos '{db_name}' asegurada.")
    except Exception as e:
        print(f"⚠️  Aviso durante creación directa de BD vía PyMySQL: {e}")
        print("Intentando conexión mediante motor SQLAlchemy...")

    # 2. Crear las tablas mediante SQLAlchemy Metadata
    print("\n📦 Creando estructura de tablas (SQLAlchemy ORM)...")
    try:
        Base.metadata.create_all(bind=mysql_engine)
        try:
            with mysql_engine.connect() as conn:
                conn.execute(text("ALTER TABLE pacientes MODIFY COLUMN fecha_nacimiento DATE NULL"))
                conn.commit()
        except Exception:
            pass
        print("✅ Tablas e índices creados / actualizados con éxito.")
    except Exception as e:
        print(f"❌ Error al crear tablas de SQLAlchemy: {e}")
        sys.exit(1)

    # 3. Poblar datos iniciales y semilla (Seeders)
    print("\n🌱 Poblando catálogo inicial, roles, usuarios y configuraciones...")
    try:
        seed_all()
        print("\n" + "=" * 70)
        print("🎉 ¡INICIALIZACIÓN COMPLETADA CON ÉXITO!")
        print("=" * 70)
        print("📌 Usuario administrador por defecto: admin / admin123")
        print("📌 Servidor listo para iniciar con: uvicorn main:app --reload")
        print("=" * 70)
    except Exception as e:
        print(f"❌ Error durante el sembrado de datos iniciales: {e}")
        sys.exit(1)

if __name__ == "__main__":
    initialize_database()
