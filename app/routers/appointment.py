from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Form, Request
from sqlalchemy.orm import Session
from datetime import datetime, time, date
from app.database import get_db
from app.models.appointment import Appointment, ProgramacionTurno, Service, Referencia, AutorizacionConvenio
from app.models.patient import Patient, Financiador
from app.models.tracking import CitaCambioEstado, ColaImpresion
from app.models.professional import Professional
from app.services.rules_engine import RulesEngine
from app.services.sms_service import SmsService
from app.routers import check_session_api

router = APIRouter(prefix="/appointments", tags=["Citas"], dependencies=[Depends(check_session_api)])

@router.get("/professionals-by-service")
def get_professionals_by_service(
    service_id: int,
    db: Session = Depends(get_db)
):
    """Retorna los profesionales asociados a un servicio específico."""
    service = db.query(Service).filter_by(id=service_id, activo=True).first()
    if not service:
        raise HTTPException(status_code=404, detail="Servicio no encontrado.")
    
    active_profs = [p for p in service.profesionales if p.activo]
    active_profs.sort(key=lambda x: x.apellido_paterno)
    
    return [
        {
            "id": p.id,
            "full_name": p.full_name
        }
        for p in active_profs
    ]

@router.get("/shifts")
def get_available_shifts(
    request: Request,
    service_id: int = None, 
    fecha: str = None, 
    profesional_id: int = None,
    turno: str = None,
    db: Session = Depends(get_db)
):
    """Consulta los turnos programados (agendas) filtrados por servicio activo y otros parámetros."""
    from app.models.user import User
    from app.models.tracking import SystemConfig
    import json

    operator_id = request.session.get("user_id", 1)
    operator = db.query(User).filter_by(id=operator_id).first()

    is_outside_schedule = False
    if operator and not operator.has_permission("gestionar_usuarios"):
        now_time = datetime.now().time()
        config_key = f"HORARIO_ENTREGA_{operator.roles[0].name}" if operator.roles else "HORARIO_ENTREGA_ADMISION"
        cfg = db.query(SystemConfig).filter_by(clave=config_key).first()
        if cfg:
            try:
                limits = json.loads(cfg.valor)
                start_time = datetime.strptime(limits["start"], "%H:%M:%S").time()
                end_time = datetime.strptime(limits["end"], "%H:%M:%S").time()
                if not (start_time <= now_time <= end_time):
                    is_outside_schedule = True
            except Exception as e:
                pass

    query = db.query(ProgramacionTurno).join(Service).filter(
        ProgramacionTurno.estado == "ACTIVO",
        Service.activo == True
    )
    
    if service_id:
        query = query.filter(ProgramacionTurno.id_servicio == service_id)
    if fecha and fecha.strip():
        query = query.filter(ProgramacionTurno.fecha == datetime.strptime(fecha, "%Y-%m-%d").date())
    if profesional_id:
        query = query.filter(ProgramacionTurno.id_profesional == profesional_id)
    if turno and turno.strip():
        query = query.filter(ProgramacionTurno.turno == turno.strip())
        
    shifts = query.order_by(ProgramacionTurno.fecha, ProgramacionTurno.hora_inicio).all()
    
    return {
        "is_outside_schedule": is_outside_schedule,
        "shifts": [
            {
                "id": s.id,
                "professional": s.profesional.full_name if s.profesional else "N/A",
                "service": s.servicio.nombre,
                "fecha": s.fecha.strftime("%Y-%m-%d"),
                "time": f"{s.hora_inicio.strftime('%H:%M')} - {s.hora_fin.strftime('%H:%M')}",
                "cupos_totales": s.cupos_totales,
                "cupos_disponibles": s.cupos_disponibles,
                "turno": s.turno,
                "sexo_permitido": s.servicio.sexo_permitido,
                "edad_minima": s.servicio.edad_minima,
                "edad_maxima": s.servicio.edad_maxima,
                "exonerable": s.servicio.exonerable
            }
            for s in shifts
        ]
    }

@router.post("/book")
def book_appointment(
    request: Request,
    background_tasks: BackgroundTasks,
    patient_id: int = Form(...),
    programacion_id: int = Form(...),
    financiador_id: int = Form(...),
    is_adicional: bool = Form(False),
    es_web: bool = Form(False),
    numero_comprobante: str = Form(None),
    numero_referencia: str = Form(None),
    codigo_ipress_origen: str = Form(None),
    db: Session = Depends(get_db)
):
    """Registra una cita evaluando las reglas del motor de reglas."""
    operator_id = request.session.get("user_id", 1)
    
    # Validación especial de Boleta de Caja para Particular (USUARIO)
    if financiador_id == 1:
        if not numero_comprobante or not numero_comprobante.strip():
            raise HTTPException(
                status_code=400, 
                detail="Para pacientes particulares (USUARIO), se requiere obligatoriamente registrar el número de boleta de caja."
            )

    # 1. Obtener programación para sacar el servicio (asegurando especialidad activa)
    prog = db.query(ProgramacionTurno).join(Service).filter(
        ProgramacionTurno.id == programacion_id,
        Service.activo == True
    ).first()
    if not prog:
        raise HTTPException(
            status_code=404, 
            detail="La programación de turno seleccionada no existe o pertenece a una especialidad inactiva."
        )

    # Si se envían datos de Hoja de Referencia (SIS de otro establecimiento), registrarlos primero
    if numero_referencia and numero_referencia.strip() and codigo_ipress_origen and codigo_ipress_origen.strip():
        ref_valida = db.query(Referencia).filter_by(
            id_paciente=patient_id,
            numero_referencia=numero_referencia.strip(),
            id_servicio_destino=prog.id_servicio
        ).first()
        
        if not ref_valida:
            ref_valida = Referencia(
                id_paciente=patient_id,
                numero_referencia=numero_referencia.strip(),
                codigo_ipress_origen=codigo_ipress_origen.strip(),
                fecha_emision=datetime.now().date(),
                id_servicio_destino=prog.id_servicio,
                diagnostico_cie10="Z000",
                estado="APROBADA"
            )
            db.add(ref_valida)
            db.flush()

    # 2. Ejecutar reglas de negocio (pasando financiador seleccionado)
    validation = RulesEngine.validate_booking_rules(
        db=db,
        patient_id=patient_id,
        service_id=prog.id_servicio,
        programacion_id=programacion_id,
        operator_id=operator_id,
        is_adicional=is_adicional,
        financiador_id=financiador_id
    )

    if not validation["allowed"]:
        raise HTTPException(status_code=400, detail=validation["reason"])

    # 3. Calcular número de cupo y fecha/hora estimada de atención
    # Sumar la cantidad de citas reservadas o atendidas en el turno
    citas_existentes = db.query(Appointment).filter(
        Appointment.id_programacion == programacion_id,
        Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
    ).count()

    cupo_nro = citas_existentes + 1
    
    # Calcular hora estimada de atención
    import datetime as dt
    start_dt = dt.datetime.combine(prog.fecha, prog.hora_inicio)
    estimated_time = start_dt + dt.timedelta(minutes=(prog.intervalo_minutos * (cupo_nro - 1)))

    # 4. Crear registro de cita
    appt = Appointment(
        id_paciente=patient_id,
        id_programacion=programacion_id,
        fecha_hora=estimated_time,
        numero_cupo=cupo_nro,
        id_financiador=financiador_id,
        id_referencia=validation.get("referencia_id"),
        id_autorizacion_convenio=validation.get("autorizacion_convenio_id"),
        estado="RESERVADA",
        es_cita_web=es_web,
        es_adicional=is_adicional,
        numero_comprobante=numero_comprobante,
        created_by=operator_id,
        updated_by=operator_id
    )
    
    db.add(appt)
    db.flush() # Para obtener el ID autogenerado de la cita

    # 5. Decrementar cupos disponibles (solo si no es un adicional)
    if not is_adicional:
        prog.cupos_disponibles -= 1
        db.add(prog)

    # 6. Actualizar consumo de cartas de garantía (si aplica)
    if validation.get("autorizacion_convenio_id"):
        aut = db.query(AutorizacionConvenio).filter_by(id=validation["autorizacion_convenio_id"]).first()
        if aut:
            aut.cupos_usados += 1
            if aut.cupos_usados >= aut.cupos_autorizados:
                aut.estado = "AGOTADO"
            db.add(aut)

    # 7. Registrar historial inicial de estado
    log = CitaCambioEstado(
        id_cita=appt.id,
        estado_anterior="NINGUNO",
        estado_nuevo="RESERVADA",
        cambiado_por=operator_id,
        motivo="Reserva inicial de cupo."
    )
    db.add(log)

    # 8. Agregar a la cola de impresión automatizada para Archivo
    # HelloController se encarga de imprimir los tickets cuya estado_impresion_PN = 'N'
    print_job = ColaImpresion(
        id_cita=appt.id,
        estado_impresion_PN='N'
    )
    db.add(print_job)

    db.commit()

    # 9. Enviar SMS de confirmación en segundo plano de manera asíncrona
    patient = db.query(Patient).filter_by(id=patient_id).first()
    if patient and patient.telefono:
        background_tasks.add_task(
            SmsService.send_confirmation_sms,
            phone=patient.telefono,
            appointment_date=appt.fecha_hora.strftime("%Y-%m-%d"),
            shift=prog.turno,
            service_name=prog.servicio.nombre
        )

    return {
        "status": "success",
        "message": "Cita reservada exitosamente.",
        "appointment_id": appt.id,
        "nro_cupo": cupo_nro,
        "fecha_estimada": appt.fecha_hora.strftime("%Y-%m-%d %H:%M")
    }

@router.post("/{appointment_id}/cancel")
def cancel_appointment(
    appointment_id: int,
    request: Request,
    motivo: str = Form(...),
    db: Session = Depends(get_db)
):
    """Cancela una cita liberando el cupo y registrando la auditoría."""
    operator_id = request.session.get("user_id", 1)
    appt = db.query(Appointment).filter_by(id=appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Cita no encontrada.")
    
    if appt.estado in ["CANCELADA", "ATENDIDA"]:
        raise HTTPException(status_code=400, detail="La cita ya está cancelada o atendida.")

    # 1. Registrar cambio de estado
    log = CitaCambioEstado(
        id_cita=appt.id,
        estado_anterior=appt.estado,
        estado_nuevo="CANCELADA",
        cambiado_por=operator_id,
        motivo=motivo
    )
    db.add(log)

    # 2. Devolver cupo disponible en el turno
    prog = appt.programacion
    if prog and not appt.es_adicional:
        prog.cupos_disponibles += 1
        db.add(prog)

    # 3. Restar consumo de carta de garantía si aplica
    if appt.id_autorizacion_convenio:
        aut = appt.autorizacion_convenio
        if aut:
            aut.cupos_usados = max(0, aut.cupos_usados - 1)
            if aut.estado == "AGOTADO":
                aut.estado = "ACTIVO"
            db.add(aut)

    # 4. Actualizar estado
    appt.estado = "CANCELADA"
    appt.updated_by = operator_id
    db.add(appt)
    
    db.commit()
    return {"status": "success", "message": "Cita cancelada correctamente."}

@router.post("/{appointment_id}/reschedule")
def reschedule_appointment(
    appointment_id: int,
    request: Request,
    id_programacion: int = Form(...),
    is_adicional: bool = Form(False),
    db: Session = Depends(get_db)
):
    """Reprograma una cita existente a un nuevo turno/horario."""
    operator_id = request.session.get("user_id", 1)
    
    # 1. Obtener la cita original
    old_appt = db.query(Appointment).filter_by(id=appointment_id).first()
    if not old_appt:
        raise HTTPException(status_code=404, detail="Cita original no encontrada.")
        
    if old_appt.estado in ["CANCELADA", "ATENDIDA", "REPROGRAMADA"]:
        raise HTTPException(status_code=400, detail="No se puede reprogramar una cita ya cancelada, atendida o reprogramada.")
        
    # 2. Obtener el nuevo turno
    new_prog = db.query(ProgramacionTurno).join(Service).filter(
        ProgramacionTurno.id == id_programacion,
        Service.activo == True,
        ProgramacionTurno.estado == "ACTIVO"
    ).first()
    if not new_prog:
        raise HTTPException(status_code=404, detail="El turno destino seleccionado no existe, está inactivo o pertenece a un servicio inactivo.")
        
    # 3. Validar cupos si no es adicional
    if not is_adicional and new_prog.cupos_disponibles <= 0:
        raise HTTPException(status_code=400, detail="El turno seleccionado no cuenta con cupos disponibles.")
        
    # 4. Calcular número de cupo y hora estimada de atención
    citas_existentes = db.query(Appointment).filter(
        Appointment.id_programacion == id_programacion,
        Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
    ).count()
    cupo_nro = citas_existentes + 1
    
    import datetime as dt
    start_dt = dt.datetime.combine(new_prog.fecha, new_prog.hora_inicio)
    estimated_time = start_dt + dt.timedelta(minutes=(new_prog.intervalo_minutos * (cupo_nro - 1)))
    
    # 5. Crear la nueva cita (copiando paciente, financiador, etc.)
    new_appt = Appointment(
        id_paciente=old_appt.id_paciente,
        id_programacion=id_programacion,
        fecha_hora=estimated_time,
        numero_cupo=cupo_nro,
        id_financiador=old_appt.id_financiador,
        id_referencia=old_appt.id_referencia,
        id_autorizacion_convenio=old_appt.id_autorizacion_convenio,
        estado="RESERVADA",
        es_cita_web=old_appt.es_cita_web,
        es_adicional=is_adicional,
        numero_comprobante=old_appt.numero_comprobante,
        created_by=operator_id,
        updated_by=operator_id
    )
    db.add(new_appt)
    db.flush()
    
    # 6. Actualizar la cita anterior a "REPROGRAMADA" y enlazarla
    old_appt.estado = "REPROGRAMADA"
    old_appt.id_cita_reprogramada = new_appt.id
    old_appt.updated_by = operator_id
    db.add(old_appt)
    
    # 7. Liberar cupo del turno anterior (si no era adicional)
    old_prog = old_appt.programacion
    if old_prog and not old_appt.es_adicional:
        old_prog.cupos_disponibles = min(old_prog.cupos_totales, old_prog.cupos_disponibles + 1)
        db.add(old_prog)
        
    # 8. Ocupar cupo del nuevo turno (si no es adicional)
    if not is_adicional:
        new_prog.cupos_disponibles = max(0, new_prog.cupos_disponibles - 1)
        db.add(new_prog)
        
    # 9. Registrar logs de auditoría
    log_old = CitaCambioEstado(
        id_cita=old_appt.id,
        estado_anterior="RESERVADA",
        estado_nuevo="REPROGRAMADA",
        cambiado_por=operator_id,
        motivo=f"Cita reprogramada a la nueva cita ID {new_appt.id}."
    )
    log_new = CitaCambioEstado(
        id_cita=new_appt.id,
        estado_anterior="NINGUNO",
        estado_nuevo="RESERVADA",
        cambiado_por=operator_id,
        motivo=f"Reserva creada por reprogramación desde la cita ID {old_appt.id}."
    )
    db.add_all([log_old, log_new])
    
    # 10. Agregar a cola de impresión para que el archivo imprima el nuevo ticket
    print_job = ColaImpresion(
        id_cita=new_appt.id,
        estado_impresion_PN='N'
    )
    db.add(print_job)
    
    db.commit()
    return {"status": "success", "message": "Cita reprogramada exitosamente.", "new_appointment_id": new_appt.id}

@router.post("/{appointment_id}/update")
def update_appointment_details(
    appointment_id: int,
    request: Request,
    id_financiador: int = Form(...),
    numero_comprobante: str = Form(None),
    numero_referencia: str = Form(None),
    codigo_ipress_origen: str = Form(None),
    db: Session = Depends(get_db)
):
    """Modifica detalles de financiamiento o comprobante de una cita programada."""
    operator_id = request.session.get("user_id", 1)
    appt = db.query(Appointment).filter_by(id=appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Cita no encontrada.")
        
    if appt.estado in ["CANCELADA", "REPROGRAMADA"]:
        raise HTTPException(status_code=400, detail="No se pueden modificar detalles de citas canceladas o reprogramadas.")
        
    # Validaciones específicas por financiador
    if id_financiador == 1: # Particular
        if not numero_comprobante or not numero_comprobante.strip():
            raise HTTPException(status_code=400, detail="Para pacientes particulares, se requiere ingresar el número de comprobante.")
        appt.numero_comprobante = numero_comprobante.strip()
        appt.id_referencia = None
    else:
        # Si es SIS, vincular o actualizar número de referencia
        if numero_referencia and numero_referencia.strip():
            # Buscar o crear referencia
            ref = db.query(Referencia).filter_by(id_paciente=appt.id_paciente, numero_referencia=numero_referencia.strip()).first()
            if not ref:
                ref = Referencia(
                    id_paciente=appt.id_paciente,
                    numero_referencia=numero_referencia.strip(),
                    codigo_ipress_origen=codigo_ipress_origen.strip() if codigo_ipress_origen else "111111",
                    fecha_emision=date.today(),
                    id_servicio_destino=appt.programacion.id_servicio,
                    diagnostico_cie10="Z000",
                    estado="APROBADA"
                )
                db.add(ref)
                db.flush()
            else:
                if codigo_ipress_origen and codigo_ipress_origen.strip():
                    ref.codigo_ipress_origen = codigo_ipress_origen.strip()
                    db.add(ref)
            appt.id_referencia = ref.id
            appt.numero_comprobante = None
        else:
            appt.id_referencia = None
            appt.numero_comprobante = None
               
    appt.id_financiador = id_financiador
    appt.updated_by = operator_id
    
    db.add(appt)
    db.commit()
    return {"status": "success", "message": "Datos de la cita actualizados correctamente."}

@router.get("/convenios")
def list_patient_convenios(patient_id: int, db: Session = Depends(get_db)):
    """Lista las autorizaciones/cartas de garantía activas y registradas de un paciente."""
    auths = db.query(AutorizacionConvenio).filter_by(id_paciente=patient_id).all()
    
    # Referencias SIS
    refs = db.query(Referencia).filter_by(id_paciente=patient_id).all()
    
    return {
        "convenios": [
            {
                "id": a.id,
                "numero_carta": a.numero_carta_garantia,
                "financiador": a.financiador.descripcion if a.financiador else "Convenio",
                "fecha_emision": a.fecha_emision.strftime("%Y-%m-%d"),
                "fecha_limite": a.fecha_limite.strftime("%Y-%m-%d"),
                "cupos_autorizados": a.cupos_autorizados,
                "cupos_usados": a.cupos_usados,
                "estado": a.estado
            }
            for a in auths
        ],
        "referencias": [
            {
                "id": r.id,
                "numero_referencia": r.numero_referencia,
                "fecha_emision": r.fecha_emision.strftime("%Y-%m-%d"),
                "servicio_destino": r.servicio_destino.nombre if r.servicio_destino else "N/A",
                "estado": r.estado
            }
            for r in refs
        ]
    }

@router.post("/convenios/{auth_id}/update")
def update_convenio(
    auth_id: int,
    fecha_limite: str = Form(...),
    cupos_autorizados: int = Form(...),
    cupos_usados: int = Form(...),
    estado: str = Form(...),
    db: Session = Depends(get_db)
):
    """Actualiza una carta de garantía existente."""
    aut = db.query(AutorizacionConvenio).filter_by(id=auth_id).first()
    if not aut:
        raise HTTPException(status_code=404, detail="Autorización de convenio no encontrada.")
        
    try:
        lim_date = datetime.strptime(fecha_limite, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha inválido.")

    aut.fecha_limite = lim_date
    aut.cupos_autorizados = cupos_autorizados
    aut.cupos_usados = cupos_usados
    aut.estado = estado.strip().upper()

    try:
        db.add(aut)
        db.commit()
        return {"status": "success", "message": "Carta de Garantía actualizada exitosamente."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al actualizar: {e}")

@router.post("/convenios/{auth_id}/delete")
def delete_convenio(auth_id: int, db: Session = Depends(get_db)):
    """Elimina o anula una carta de garantía."""
    aut = db.query(AutorizacionConvenio).filter_by(id=auth_id).first()
    if not aut:
        raise HTTPException(status_code=404, detail="Autorización de convenio no encontrada.")
        
    try:
        # Poner estado ANULADO en lugar de delete físico para mantener integridad histórica de citas
        aut.estado = "ANULADO"
        db.add(aut)
        db.commit()
        return {"status": "success", "message": "Carta de Garantía anulada correctamente."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al anular: {e}")

@router.get("/professionals")
def list_professionals(db: Session = Depends(get_db)):
    """Obtiene el catálogo de profesionales y sus especialidades asociadas."""
    profs = db.query(Professional).filter_by(activo=True).order_by(Professional.apellido_paterno).all()
    return [
        {
            "id": p.id,
            "full_name": p.full_name,
            "documento": p.numero_documento,
            "profesion": p.profesion.descripcion_profesion if p.profesion else "N/A",
            "colegiatura": p.numero_colegiatura,
            "servicios": [{"id": s.id, "nombre": s.nombre} for s in p.servicios if s.activo]
        }
        for p in profs
    ]

@router.post("/professionals/{prof_id}/services/sync")
def sync_professional_services(
    prof_id: int,
    service_ids: str = Form(""),  # Recibe lista separada por comas (ej: "1,2,3")
    db: Session = Depends(get_db)
):
    """Sincroniza y reasigna dinámicamente las especialidades/servicios de un profesional en MySQL."""
    prof = db.query(Professional).filter_by(id=prof_id).first()
    if not prof:
        raise HTTPException(status_code=404, detail="Profesional no encontrado.")

    id_list = []
    if service_ids.strip():
        try:
            id_list = [int(x.strip()) for x in service_ids.split(",") if x.strip()]
        except ValueError:
            raise HTTPException(status_code=400, detail="Formato de IDs de servicio inválido.")

    # Cargar servicios correspondientes
    services = db.query(Service).filter(Service.id.in_(id_list)).all()
    
    try:
        prof.servicios = services
        db.add(prof)
        db.commit()
        return {"status": "success", "message": f"Especialidades asociadas al profesional {prof.full_name} actualizadas correctamente."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al guardar relaciones profesional-servicio: {e}")
