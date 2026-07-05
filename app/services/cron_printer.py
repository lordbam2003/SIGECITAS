import asyncio
from datetime import datetime
from sqlalchemy import func
from app.database import SessionLocal
from app.models.tracking import ColaImpresion
from app.models.appointment import Appointment
from app.services.printer_service import PrinterService

class CronPrinter:
    _running = False

    @classmethod
    async def run_print_loop(cls):
        """Tarea periódica en segundo plano para procesar la cola de impresión de tickets de Archivo."""
        if cls._running:
            return
        cls._running = True
        print("Impresión: Iniciando daemon de impresión de tickets...")

        while cls._running:
            try:
                db = SessionLocal()
                # Buscar hasta 10 tickets pendientes en la cola
                tickets = db.query(ColaImpresion).filter_by(estado_impresion_PN='N').limit(10).all()
                
                for t in tickets:
                    appointment = t.cita
                    if not appointment:
                        continue
                    
                    patient = appointment.paciente
                    programacion = appointment.programacion
                    professional = programacion.profesional if programacion else None
                    service = programacion.servicio if programacion else None

                    # Datos para el ticket
                    ticket_data = {
                        "hcl": patient.nro_historia_clinica if patient else "N/A",
                        "fecha_atencion": appointment.fecha_hora.strftime("%Y-%m-%d"),
                        "turno": programacion.turno if programacion else "",
                        "ups_atc": service.nombre if service else "N/A",
                        "prof_name": professional.full_name if professional else "N/A",
                        "full_name": patient.full_name if patient else "N/A",
                        "orden": appointment.numero_cupo,
                        # Para emular de manera limpia las consultas históricas
                        "last_atc_ups": None,
                        "last_atc_date": None,
                        "date_return": None,
                        "ups_egreso": None,
                        "date_egreso": None,
                        "is_new": 'N',
                        "is_updated": 'N'
                    }

                    # Intentar buscar la última atención previa en la base de datos MySQL local
                    last_appointment = db.query(Appointment).filter(
                        Appointment.id_paciente == patient.id,
                        Appointment.estado == "ATENDIDA",
                        Appointment.fecha_hora < appointment.fecha_hora
                    ).order_by(Appointment.fecha_hora.desc()).first()

                    if last_appointment:
                        last_prog = last_appointment.programacion
                        ticket_data["last_atc_ups"] = last_prog.servicio.nombre if last_prog else "N/A"
                        ticket_data["last_atc_date"] = last_appointment.fecha_hora.strftime("%Y-%m-%d")

                    # Consultar si tiene movimientos de retorno
                    # Esto emula el getDatereturn
                    print(f"Impresión: Procesando ticket ID {t.id} para cita ID {appointment.id}...")
                    
                    # Llamar al servicio de ticketera física
                    success = PrinterService.print_archive_ticket(ticket_data)
                    
                    if success:
                        t.estado_impresion_PN = 'Y'
                        t.fecha_impresion = datetime.now()
                        db.commit()
                        print(f"Impresión: Ticket ID {t.id} impreso y marcado exitoso.")
                    else:
                        print(f"Impresión: Reintentando ticket ID {t.id} en el siguiente ciclo.")

                db.close()
            except Exception as e:
                print(f"Impresión: Excepción en el ciclo de impresión: {e}")
            
            # Esperar 30 segundos antes de volver a verificar la cola
            await asyncio.sleep(30)

    @classmethod
    def stop(cls):
        cls._running = False
