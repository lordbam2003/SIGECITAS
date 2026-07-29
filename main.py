import asyncio
import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from app.routers import patient, appointment, archive, report, web
from app.services.cron_printer import CronPrinter
from app.config import settings
from app.database import Base, mysql_engine
import app.models

from fastapi import Request
from fastapi.responses import JSONResponse
import json

app = FastAPI(
    title="Sistema de Citas - Reingeniería HIS",
    description="Fase 1: Núcleo de Citas, Pacientes, Archivo y ETL",
    version="1.0.0"
)

# Servir archivos estáticos (Bootstrap, SweetAlert, FontAwesome)
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Configuración CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Middleware de modo mantenimiento
@app.middleware("http")
async def maintenance_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/static") or path in ["/web/login", "/web/logout", "/web/maintenance"]:
        return await call_next(request)
        
    is_app_route = path.startswith("/web") or path.startswith("/patients") or path.startswith("/appointments") or path.startswith("/archive") or path.startswith("/reports")
    if is_app_route:
        from app.database import SessionLocal
        from app.models.tracking import SystemConfig
        
        maintenance_active = False
        try:
            db = SessionLocal()
            try:
                cfg = db.query(SystemConfig).filter_by(clave="MAINTENANCE_MODE").first()
                if cfg:
                    maintenance_active = cfg.valor.strip().lower() in ("true", "1", "yes")
            finally:
                db.close()
        except Exception:
            pass
            
        if maintenance_active:
            session = request.session
            user_id = session.get("user_id")
            permissions = session.get("permissions", [])
            
            if not user_id:
                if path.startswith("/web"):
                    return RedirectResponse(url="/web/login")
                else:
                    return JSONResponse(status_code=503, content={"detail": "Sistema en mantenimiento."})
            
            is_admin = "gestionar_configuracion" in permissions
            if not is_admin:
                if path.startswith("/web"):
                    return RedirectResponse(url="/web/maintenance")
                else:
                    return JSONResponse(status_code=503, content={"detail": "El sistema se encuentra en mantenimiento programado. Intente más tarde."})
                    
    return await call_next(request)

# Configurar middleware de sesiones (ejecutado antes de maintenance_middleware debido al orden LIFO en Starlette)
app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY)

# Registrar Routers
app.include_router(patient.router)
app.include_router(appointment.router)
app.include_router(archive.router)
app.include_router(report.router)
app.include_router(web.router)

@app.on_event("startup")
async def startup_event():
    # 1. Crear tablas si no existen (incluyendo auditoria_asignacion_profesionales)
    Base.metadata.create_all(bind=mysql_engine)
    
    # 2. Asegurar que las columnas y tablas adicionales existan
    from sqlalchemy import text
    with mysql_engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE servicios ADD COLUMN activo BOOLEAN NOT NULL DEFAULT TRUE"))
            print("[DB] Columna 'activo' agregada con éxito a la tabla 'servicios'.")
        except Exception:
            pass
            
        try:
            conn.execute(text("ALTER TABLE citas ADD COLUMN numero_comprobante VARCHAR(50) NULL"))
            print("[DB] Columna 'numero_comprobante' agregada con éxito a la tabla 'citas'.")
        except Exception:
            pass
 
        try:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS user_servicios (
                    id_user INT NOT NULL,
                    id_servicio INT NOT NULL,
                    PRIMARY KEY (id_user, id_servicio),
                    FOREIGN KEY (id_user) REFERENCES users(id) ON DELETE CASCADE,
                    FOREIGN KEY (id_servicio) REFERENCES servicios(id) ON DELETE CASCADE
                )
            """))
            print("[DB] Tabla 'user_servicios' asegurada con éxito.")
        except Exception as e:
            print(f"[DB] Error creando tabla user_servicios: {e}")
            
    # 2.5 Sembrar configuraciones del sistema si no existen
    from app.database import SessionLocal
    from app.models.tracking import SystemConfig
    try:
        db = SessionLocal()
        try:
            default_configs = [
                ("HORARIO_ENTREGA_ADMISION", '{"start": "00:00:00", "end": "23:59:59"}', "Horario de entrega de citas."),
                ("RENAES_LOCAL", "00002421", "Código RENAES del Hospital local."),
                ("NOMBRE_ESTABLECIMIENTO", "HOSPITAL DE APOYO DE QUILLABAMBA", "Nombre oficial del establecimiento de salud."),
                ("MIN_CUPOS_TURNO", "16", "Número mínimo de cupos permitidos al registrar un turno médico."),
                ("ENABLE_TICKET_PRINTING", "true", "Indica si la impresión física de tickets térmicos está habilitada."),
                ("MAX_TICKETS_BATCH", "15", "Número máximo de tickets a procesar e imprimir en un solo lote."),
                ("MAINTENANCE_MODE", "false", "Activa el modo mantenimiento global."),
                ("SEND_SMS", "true", "Activa el envío automatizado de notificaciones SMS."),
                ("PRINT_SCHEDULES", json.dumps({
                    "today_start": "06:00:00",
                    "today_end": "15:00:00",
                    "tomorrow_start": "12:00:00",
                    "saturday_start": "06:00:00",
                    "saturday_end": "09:00:00"
                }), "JSON con la programación permitida de impresión por ventanas de tiempo."),
                ("SMS_USER", "JZOX1F", "Usuario del Gateway SMS API."),
                ("SMS_PASS", "dhtrfn3os6xvv5", "Password/Key del Gateway SMS API."),
                ("SMS_GATEWAY_URL", "https://api.sms-gate.app/3rdparty/v1/message", "Dirección del endpoint del Gateway de envío de SMS."),
                ("PRINTER_IP", "172.30.2.123", "IP de red de la ticketera térmica."),
                ("PRINTER_PORT", "9100", "Puerto TCP de red de la ticketera térmica.")
            ]
            for clave, valor, desc in default_configs:
                exist = db.query(SystemConfig).filter_by(clave=clave).first()
                if not exist:
                    db.add(SystemConfig(clave=clave, valor=valor, descripcion=desc))
            db.commit()
            print("[DB] Configuraciones de sistema sembradas.")
        finally:
            db.close()
    except Exception as e:
        print(f"[DB] Error sembrando configuraciones: {e}")
            
    # Arrancar la escucha en segundo plano para tickets de impresión (excepto en modo pruebas)
    from app.database import IS_TESTING
    if not IS_TESTING:
        asyncio.create_task(CronPrinter.run_print_loop())

@app.get("/")
async def root():
    # Redirigir la raíz al Dashboard web
    return RedirectResponse(url="/web/dashboard")

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
