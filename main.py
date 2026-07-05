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

app = FastAPI(
    title="Sistema de Citas - Reingeniería HIS",
    description="Fase 1: Núcleo de Citas, Pacientes, Archivo y ETL",
    version="1.0.0"
)

# Configurar middleware de sesiones
app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY)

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

# Registrar Routers
app.include_router(patient.router)
app.include_router(appointment.router)
app.include_router(archive.router)
app.include_router(report.router)
app.include_router(web.router)

@app.on_event("startup")
async def startup_event():
    # Arrancar la escucha en segundo plano para tickets de impresión
    asyncio.create_task(CronPrinter.run_print_loop())

@app.get("/")
async def root():
    # Redirigir la raíz al Dashboard web
    return RedirectResponse(url="/web/dashboard")

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
