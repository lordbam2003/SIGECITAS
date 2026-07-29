import json
from datetime import datetime, date, time
from sqlalchemy.orm import Session
from app.models.patient import Patient, Financiador
from app.models.appointment import Service, ProgramacionTurno, Referencia, AutorizacionConvenio, Appointment
from app.models.tracking import SystemConfig
from app.models.user import User

def calculate_age_at_date(birth_date: date, target_date: date) -> int:
    """Calcula la edad exacta en años a una fecha específica."""
    return target_date.year - birth_date.year - ((target_date.month, target_date.day) < (birth_date.month, birth_date.day))

class RulesEngine:
    @staticmethod
    def validate_booking_rules(
        db: Session, 
        patient_id: int, 
        service_id: int, 
        programacion_id: int,
        operator_id: int, 
        is_adicional: bool = False,
        financiador_id: int = None
    ) -> dict:
        """
        Valida todas las reglas de negocio para reservar o reprogramar una cita:
        - Horarios de entrega de citas del operador.
        - Reglas biológicas/edad del servicio.
        - Reglas del seguro/financiador (SIS, Convenios, Particular).
        - Capacidad y cupos adicionales.
        """
        
        # 1. Obtener Entidades
        patient = db.query(Patient).filter_by(id=patient_id).first()
        service = db.query(Service).filter_by(id=service_id).first()
        prog = db.query(ProgramacionTurno).filter_by(id=programacion_id).first()
        operator = db.query(User).filter_by(id=operator_id).first()

        if not patient:
            return {"allowed": False, "reason": "El paciente especificado no existe."}
        if not service:
            return {"allowed": False, "reason": "El servicio especificado no existe."}
        if not prog:
            return {"allowed": False, "reason": "La programación de turno no existe."}
        if not operator:
            return {"allowed": False, "reason": "El operador especificado no existe."}

        # Validación: Restricción de Especialidades por Operador
        if len(operator.servicios) > 0 and service not in operator.servicios:
            return {
                "allowed": False,
                "reason": f"El operador {operator.username} no está autorizado a entregar citas en la especialidad {service.nombre}."
            }

        # 2. VALIDACIÓN 1: Horarios de entrega de citas para el operador
        # Buscamos si existe una restricción de horarios para el rol del operador
        now_time = datetime.now().time()
        
        # Administradores pueden saltar restricciones de horarios
        if not operator.has_permission("gestionar_usuarios"):
            # Buscar si el rol tiene restricción de horario
            config_key = f"HORARIO_ENTREGA_{operator.roles[0].name}" if operator.roles else "HORARIO_ENTREGA_ADMISION"
            cfg = db.query(SystemConfig).filter_by(clave=config_key).first()
            if cfg:
                try:
                    limits = json.loads(cfg.valor)
                    start_time = datetime.strptime(limits["start"], "%H:%M:%S").time()
                    end_time = datetime.strptime(limits["end"], "%H:%M:%S").time()
                    if not (start_time <= now_time <= end_time):
                        if not is_adicional:
                            return {
                                "allowed": False, 
                                "reason": f"Su rol ({operator.roles[0].name}) solo tiene autorizado entregar citas entre las {limits['start']} y las {limits['end']}. Hora actual: {now_time.strftime('%H:%M:%S')}."
                            }
                except Exception as e:
                    print(f"Error al parsear config de horario: {e}")

        # 3. VALIDACIÓN 2: Reglas biológicas del Servicio (Edad y Sexo)
        patient_age = calculate_age_at_date(patient.fecha_nacimiento, prog.fecha)
        
        # Validación de Sexo
        if service.sexo_permitido and patient.sexo != service.sexo_permitido:
            sex_desc = "Femenino" if service.sexo_permitido == 'F' else "Masculino"
            return {
                "allowed": False, 
                "reason": f"El servicio {service.nombre} está restringido únicamente a pacientes de sexo {sex_desc}."
            }

        # Validación de Edad Mínima
        if service.edad_minima is not None and patient_age < service.edad_minima:
            return {
                "allowed": False, 
                "reason": f"El servicio {service.nombre} requiere una edad mínima de {service.edad_minima} años. Edad del paciente en el turno: {patient_age} años."
            }

        # Validación de Edad Máxima
        if service.edad_maxima is not None and patient_age > service.edad_maxima:
            return {
                "allowed": False, 
                "reason": f"El servicio {service.nombre} restringe la edad máxima a {service.edad_maxima} años. Edad del paciente en el turno: {patient_age} años."
            }

        # 3.5 VALIDACIÓN: Límite de 1 cita por día por paciente
        existing_appt = db.query(Appointment).join(ProgramacionTurno).filter(
            Appointment.id_paciente == patient_id,
            Appointment.estado.in_(["RESERVADA", "ATENDIDA", "CONFIRMADA"]),
            ProgramacionTurno.fecha == prog.fecha
        ).first()
        
        if existing_appt:
            srv_name = existing_appt.programacion.servicio.nombre if existing_appt.programacion and existing_appt.programacion.servicio else "N/A"
            return {
                "allowed": False,
                "reason": f"El paciente ya cuenta con una cita activa ({existing_appt.estado}) en la especialidad de {srv_name} para el día {prog.fecha.strftime('%Y-%m-%d')}."
            }

        # 4. VALIDACIÓN 3: Reglas del Seguro / Financiador
        if financiador_id:
            financiador = db.query(Financiador).filter_by(id=financiador_id).first()
        else:
            financiador = patient.financiador

        if not financiador:
            return {"allowed": False, "reason": "No se determinó el tipo de financiamiento de la cita."}

        # Validación especial: Exonerado requiere permiso específico
        if financiador.id == 11 or financiador.descripcion == "EXONERADO":
            if service.exonerable != "SI":
                if not (operator.has_permission("entregar_citas_exoneradas") or operator.has_permission("exonerar_cita")):
                    return {
                        "allowed": False,
                        "reason": "Su usuario no cuenta con el permiso adicional para entregar citas exoneradas."
                    }

        referencia_id = None
        autorizacion_convenio_id = None

        # --- CASO A: PACIENTES SIS ---
        if financiador.tipo == "PUBLICO" and (financiador.descripcion in ["S.I.S", "SIS"] or financiador.id == 2):
            cfg_renaes = db.query(SystemConfig).filter_by(clave="RENAES_LOCAL").first()
            renaes_local = cfg_renaes.valor.strip() if cfg_renaes else "00002421"
            is_adscrito_local = (patient.id_ipress == renaes_local)
            
            if service.requiere_referencia and not is_adscrito_local:
                # Buscar Hoja de Referencia Aprobada/Activa y Vigente (90 días) hacia este servicio
                ref_valida = db.query(Referencia).filter(
                    Referencia.id_paciente == patient.id,
                    Referencia.id_servicio_destino == service.id,
                    Referencia.estado == "APROBADA",
                    Referencia.fecha_emision >= datetime.now().date()
                ).first() # Nota: la fecha se evalúa según vigencia

                if not ref_valida:
                    return {
                        "allowed": False, 
                        "reason": f"El paciente SIS requiere una Hoja de Referencia aprobada y vigente hacia el servicio {service.nombre}."
                    }
                
                # Regla de primera atención
                # Verificar si el paciente tiene alguna cita finalizada (ATENDIDA) previa en este servicio
                atendido_previo = db.query(Appointment).join(ProgramacionTurno).filter(
                    Appointment.id_paciente == patient.id,
                    Appointment.estado == "ATENDIDA",
                    ProgramacionTurno.id_servicio == service.id
                ).first() is not None

                es_primera = not atendido_previo
                if es_primera:
                    # La primera atención de cualquier servicio que requiere referencia exige el permiso "aprobar_primera_atencion"
                    if ref_valida.autorizado_por is None:
                        # Si el operador actual tiene permiso, se autoriza en este instante
                        if operator.has_permission("aprobar_primera_atencion"):
                            ref_valida.autorizado_por = operator.id
                            ref_valida.fecha_autorizacion = datetime.now()
                            db.commit()
                        else:
                            return {
                                "allowed": False, 
                                "reason": f"El registro de la primera cita en el servicio {service.nombre} requiere que la Hoja de Referencia sea aprobada por personal con permiso de Referencias."
                            }
                
                referencia_id = ref_valida.id

        # --- CASO B: CONVENIOS (Ej. SALUDPOL) ---
        elif financiador.tipo == "CONVENIO":
            # Buscar Carta de Garantía (Autorización) activa y vigente
            aut = db.query(AutorizacionConvenio).filter(
                AutorizacionConvenio.id_paciente == patient.id,
                AutorizacionConvenio.id_financiador == financiador.id,
                AutorizacionConvenio.estado == "ACTIVO",
                AutorizacionConvenio.fecha_limite >= prog.fecha
            ).first()

            if not aut:
                return {
                    "allowed": False, 
                    "reason": f"El paciente no cuenta con una Carta de Garantía activa o vigente para el convenio {financiador.descripcion} a la fecha de la cita."
                }

            # Validar si el servicio está coberturado por la carta
            # SQLAlchemy handles relationship
            if service not in aut.servicios_coberturados:
                return {
                    "allowed": False, 
                    "reason": f"La Carta de Garantía N° {aut.numero_carta_garantia} no cubre la especialidad de {service.nombre}."
                }

            # Validar cupos autorizados
            if aut.cupos_usados >= aut.cupos_autorizados:
                aut.estado = "AGOTADO"
                db.commit()
                return {
                    "allowed": False, 
                    "reason": f"La Carta de Garantía N° {aut.numero_carta_garantia} ya agotó los {aut.cupos_autorizados} cupos autorizados."
                }
            
            autorizacion_convenio_id = aut.id

        # --- CASO C: PARTICULAR ---
        # No se ejecutan restricciones de financiamiento o cartas de garantía

        # 5. VALIDACIÓN 4: Capacidad del Turno y Cupos Adicionales
        if prog.cupos_disponibles <= 0:
            if is_adicional:
                # Validar si el operador tiene el permiso para saltar el tope
                if not operator.has_permission("registrar_citas_adicionales"):
                    return {
                        "allowed": False, 
                        "reason": "La agenda está llena (0 cupos libres). Registrar un cupo adicional requiere la autorización/permiso del médico programado."
                    }
            else:
                return {
                    "allowed": False, 
                    "reason": "La programación seleccionada no cuenta con cupos disponibles para reservas ordinarias."
                }

        # Validación superada
        return {
            "allowed": True,
            "referencia_id": referencia_id,
            "autorizacion_convenio_id": autorizacion_convenio_id,
            "message": "Validación de reglas del negocio superada."
        }
