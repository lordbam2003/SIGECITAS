import os
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

class Config:
    # MySQL App Database
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", 3306))
    MYSQL_DB = os.getenv("MYSQL_DB", "ce")
    MYSQL_USER = os.getenv("MYSQL_USER", "ce")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "$erverHQ2021")
    
    @property
    def mysql_url(self) -> str:
        # Usamos pymysql como driver
        return f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}?charset=utf8mb4"

    # SQL Server HISMINSA Legacy Database
    MSSQL_HOST = os.getenv("MSSQL_HOST", "172.30.2.16")
    MSSQL_DB = os.getenv("MSSQL_DB", "BD_HIS21")
    MSSQL_USER = os.getenv("MSSQL_USER", "reportes")
    MSSQL_PASSWORD = os.getenv("MSSQL_PASSWORD", "reporteppr")

    @property
    def mssql_url(self) -> str:
        # Usamos pymssql como driver de conexión directa
        return f"mssql+pymssql://{self.MSSQL_USER}:{self.MSSQL_PASSWORD}@{self.MSSQL_HOST}/{self.MSSQL_DB}"

    # SQL Server GALENHOS Legacy Database
    GALENHOS_HOST = os.getenv("GALENHOS_HOST", "172.30.3.2")
    GALENHOS_DB = os.getenv("GALENHOS_DB", "sigh")
    GALENHOS_USER = os.getenv("GALENHOS_USER", "sa")
    GALENHOS_PASSWORD = os.getenv("GALENHOS_PASSWORD", "")

    @property
    def galenhos_url(self) -> str:
        if self.GALENHOS_PASSWORD:
            return f"mssql+pymssql://{self.GALENHOS_USER}:{self.GALENHOS_PASSWORD}@{self.GALENHOS_HOST}/{self.GALENHOS_DB}"
        else:
            return f"mssql+pymssql://{self.GALENHOS_USER}@{self.GALENHOS_HOST}/{self.GALENHOS_DB}"

    # Notificaciones y Hardware
    SEND_SMS = os.getenv("SEND_SMS", "true").lower() in ("true", "1", "yes")
    SMS_USER = os.getenv("SMS_USER", "JZOX1F")
    SMS_PASS = os.getenv("SMS_PASS", "dhtrfn3os6xvv5")
    
    PRINTER_IP = os.getenv("PRINTER_IP", "172.30.2.123")
    PRINTER_PORT = int(os.getenv("PRINTER_PORT", 9100))

    SECRET_KEY = os.getenv("SECRET_KEY", "HQSIS-CITAS-A7b9zL8pQfR2xW5yZ")

settings = Config()
