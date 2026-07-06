import asyncio
import json
from datetime import datetime, date, time, timedelta
from sqlalchemy import func
from app.database import SessionLocal
from app.models.tracking import ColaImpresion
from app.models.appointment import Appointment
from app.services.printer_service import PrinterService

class CronPrinter:
    _running = False

    @classmethod
    def evaluar_horario_impresion(cls, db, fecha_cita: date) -> bool:
        """
        Valida la fecha de la cita contra el día y hora actual según PRINT_SCHEDULES de la BD.
        Reglas:
        - Citas de hoy: Solo imprimen en ventana de hoy (default: 6:00 a 15:00).
        - Citas de mañana: Solo imprimen a partir del inicio de mañana (default: desde las 12:00).
        - Día sábado (hoy): Sólo imprime de 06:00 a 09:00.
        """
        from app.models.tracking import SystemConfig
        
        now = datetime.now()
        now_time = now.time()
        now_date = now.date()
        weekday = now.weekday() # 0=Lunes, ..., 5=Sábado, 6=Domingo
        
        # 1. Cargar configuración desde la BD
        cfg = db.query(SystemConfig).filter_by(clave="PRINT_SCHEDULES").first()
        schedules = {}
        if cfg:
            try:
                schedules = json.loads(cfg.valor)
            except Exception:
                pass
                
        # Fallbacks por defecto si no existen las llaves
        today_start = datetime.strptime(schedules.get("today_start", "06:00:00"), "%H:%M:%S").time()
        today_end = datetime.strptime(schedules.get("today_end", "15:00:00"), "%H:%M:%S").time()
        tomorrow_start = datetime.strptime(schedules.get("tomorrow_start", "12:00:00"), "%H:%M:%S").time()
        saturday_start = datetime.strptime(schedules.get("saturday_start", "06:00:00"), "%H:%M:%S").time()
        saturday_end = datetime.strptime(schedules.get("saturday_end", "09:00:00"), "%H:%M:%S").time()

        # 2. Regla 1: Si HOY es sábado, se restringe la impresión física global de 6 a 9
        if weekday == 5:
            if not (saturday_start <= now_time <= saturday_end):
                return False
                
        # 3. Regla 2: Cita es para HOY
        if fecha_cita == now_date:
            if not (today_start <= now_time <= today_end):
                return False
                
        # 4. Regla 3: Cita es para MAÑANA
        elif fecha_cita == now_date + timedelta(days=1):
            if now_time < tomorrow_start:
                return False
                
        # 5. Citas de fechas más lejanas que mañana no se imprimen aún
        elif fecha_cita > now_date + timedelta(days=1):
            return False
            
        return True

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
                
                # Consultar límite de lote dinámico desde SystemConfig
                from app.models.tracking import SystemConfig
                cfg_limit = db.query(SystemConfig).filter_by(clave="MAX_TICKETS_BATCH").first()
                limit_val = int(cfg_limit.valor.strip()) if cfg_limit else 15
                
                today = date.today()
                tomorrow = today + timedelta(days=1)
                
                # Buscar hasta limit_val tickets pendientes programados para hoy o mañana
                tickets = db.query(ColaImpresion).join(Appointment).filter(
                    ColaImpresion.estado_impresion_PN == 'N',
                    Appointment.fecha_hora >= datetime.combine(today, time.min),
                    Appointment.fecha_hora <= datetime.combine(tomorrow, time.max)
                ).limit(limit_val).all()
                
                for t in tickets:
                    appointment = t.cita
                    if not appointment:
                        continue
                    
                    # Validar reglas de horarios de impresión
                    appointment_date = appointment.fecha_hora.date()
                    if not cls.evaluar_horario_impresion(db, appointment_date):
                        # Omitir en esta vuelta, permanece en la cola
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
                        "last_atc_ups": None,
                        "last_atc_date": None,
                        "date_return": None,
                        "ups_egreso": None,
                        "date_egreso": None,
                        "is_new": 'N',
                        "is_updated": 'N'
                    }

                    # Buscar última atención previa
                    last_appointment = db.query(Appointment).filter(
                        Appointment.id_paciente == patient.id,
                        Appointment.estado == "ATENDIDA",
                        Appointment.fecha_hora < appointment.fecha_hora
                    ).order_by(Appointment.fecha_hora.desc()).first()

                    if last_appointment:
                        last_prog = last_appointment.programacion
                        ticket_data["last_atc_ups"] = last_prog.servicio.nombre if last_prog else "N/A"
                        ticket_data["last_atc_date"] = last_appointment.fecha_hora.strftime("%Y-%m-%d")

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
