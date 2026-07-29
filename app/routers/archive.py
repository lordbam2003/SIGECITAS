from fastapi import APIRouter, Depends, HTTPException, Form, Query, Request
from sqlalchemy.orm import Session
from datetime import datetime
from app.database import get_db
from app.models.tracking import MovimientoHistoria
from app.models.patient import Patient
from app.routers import check_session_api

router = APIRouter(prefix="/archive", tags=["Archivo - Movimientos de Historias"], dependencies=[Depends(check_session_api)])

@router.get("/movements")
def get_movements(
    active_only: bool = Query(True),
    db: Session = Depends(get_db)
):
    """Consulta la lista de movimientos de expedientes clínicos físicos (activo o histórico)."""
    query = db.query(MovimientoHistoria)
    if active_only:
        query = query.filter(MovimientoHistoria.fecha_retorno.is_(None))
        
    movements = query.order_by(MovimientoHistoria.fecha_salida.desc()).all()
    
    return [
        {
            "id": m.id,
            "patient_name": m.paciente.full_name,
            "hcl": m.paciente.nro_historia_clinica,
            "document": m.paciente.numero_documento,
            "origen": m.origen,
            "destino": m.destino,
            "detalle_destino": m.detalle_destino,
            "responsable_entrega": m.entregador.username if m.entregador else "N/A",
            "responsable_recepcion": m.responsable_recepcion,
            "fecha_salida": m.fecha_salida.strftime("%Y-%m-%d %H:%M"),
            "fecha_retorno": m.fecha_retorno.strftime("%Y-%m-%d %H:%M") if m.fecha_retorno else None,
            "recibido_retorno_por": m.recibidor_retorno.username if m.recibidor_retorno else None,
            "observaciones": m.observaciones
        }
        for m in movements
    ]

@router.post("/checkout")
def checkout_medical_history(
    request: Request,
    patient_id: int = Form(...),
    destino: str = Form(...), # SERVICIO, HOSPITALIZACION, CALIDAD, ARCHIVO, OTRO
    detalle_destino: str = Form(None),
    responsable_recepcion: str = Form(...),
    operator_id: int = Form(...), # Personal de Archivo
    id_cita: int = Form(None),
    fecha_atencion: str = Form(None), # Fecha de atención
    observaciones: str = Form(None),
    db: Session = Depends(get_db)
):
    """Registra la salida física de una Historia Clínica desde el Archivo."""
    if "gestionar_archivo_prestamos" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Permisos insuficientes.")
    # Validar fecha_atencion si el destino es SERVICIO
    if destino.upper() == "SERVICIO" and fecha_atencion and fecha_atencion.strip():
        try:
            val_date = datetime.strptime(fecha_atencion.strip(), "%Y-%m-%d").date()
            if val_date < datetime.now().date():
                raise HTTPException(status_code=400, detail="La fecha de atención del consultorio no puede ser anterior a la fecha actual.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Formato de fecha de atención del consultorio inválido. Use YYYY-MM-DD.")

    # Verificar si el expediente ya está fuera (salida activa sin retorno)
    exist_out = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.id_paciente == patient_id,
        MovimientoHistoria.fecha_retorno.is_(None)
    ).first()

    if exist_out:
        raise HTTPException(
            status_code=400, 
            detail=f"La Historia Clínica física de este paciente ya se encuentra fuera del Archivo (Destino: {exist_out.destino} - {exist_out.detalle_destino}). Debe registrarse su retorno primero."
        )

    movement = MovimientoHistoria(
        id_paciente=patient_id,
        id_cita=id_cita,
        origen="ARCHIVO",
        destino=destino.upper(),
        detalle_destino=detalle_destino,
        responsable_entrega=operator_id,
        responsable_recepcion=responsable_recepcion,
        fecha_salida=datetime.now(),
        observaciones=observaciones
    )
    
    db.add(movement)
    db.commit()
    
    return {"status": "success", "message": "Salida de Historia Clínica física registrada con éxito.", "movement_id": movement.id}

@router.post("/checkin/{movement_id}")
def checkin_medical_history(
    movement_id: int,
    request: Request,
    operator_id: int = Form(...), # Personal de Archivo que recibe
    observaciones: str = Form(None),
    db: Session = Depends(get_db)
):
    """Registra el retorno físico de una Historia Clínica al Archivo."""
    if "gestionar_archivo_prestamos" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Permisos insuficientes.")
    movement = db.query(MovimientoHistoria).filter_by(id=movement_id).first()
    if not movement:
        raise HTTPException(status_code=404, detail="Movimiento de historia clínica no encontrado.")
        
    if movement.fecha_retorno is not None:
        raise HTTPException(status_code=400, detail="Esta historia clínica ya fue devuelta al Archivo.")

    movement.fecha_retorno = datetime.now()
    movement.recibido_retorno_por = operator_id
    if observaciones:
        # Concatenar observaciones
        existing_obs = movement.observaciones or ""
        movement.observaciones = f"{existing_obs} | Retorno: {observaciones}".strip(" | ")
        
    db.add(movement)
    db.commit()
    
    return {"status": "success", "message": "Retorno de Historia Clínica física al Archivo registrado con éxito."}

@router.post("/checkout/bulk-scan")
def bulk_scan_history_movement(
    request: Request,
    codes: str = Form(...),          # Códigos separados por saltos de línea
    action: str = Form(...),         # ENTREGAR o RETORNAR
    destino: str = Form("SERVICIO"), # SERVICIO, HOSPITALIZACION, etc.
    fecha: str = Form(...),          # Fecha de la bandeja (YYYY-MM-DD)
    fecha_atencion: str = Form(None),# Fecha de atención del consultorio (YYYY-MM-DD)
    operator_id: int = Form(1),      # ID del operador de archivo
    db: Session = Depends(get_db)
):
    """
    Procesa un lote de historias o DNIs escaneados.
    Valida contra la programación del día y realiza el checkout o checkin.
    Retorna listas de procesados y rechazados.
    """
    if "gestionar_archivo_prestamos" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Permisos insuficientes.")
    from app.models.appointment import Appointment, ProgramacionTurno, Service
    from datetime import datetime
    
    # 1. Parsear los códigos (limpiar espacios y vacíos)
    parsed_codes = [c.strip() for c in codes.splitlines() if c.strip()]
    
    # 2. Parsear fecha base
    try:
        fecha_date = datetime.strptime(fecha.strip(), "%Y-%m-%d").date()
    except ValueError:
        return {"status": "error", "message": "Formato de fecha inválido. Use YYYY-MM-DD."}
        
    # Determinar fecha de consulta: si es salida (ENTREGAR) y destino es SERVICIO, usamos fecha_atencion
    query_date = fecha_date
    if action.upper() == "ENTREGAR" and destino.upper() == "SERVICIO":
        if fecha_atencion and fecha_atencion.strip():
            try:
                query_date = datetime.strptime(fecha_atencion.strip(), "%Y-%m-%d").date()
                if query_date < datetime.now().date():
                    return {"status": "error", "message": "La fecha de atención del consultorio no puede ser anterior a la fecha actual."}
            except ValueError:
                return {"status": "error", "message": "Formato de fecha de atención del consultorio inválido. Use YYYY-MM-DD."}
                
    processed_list = []
    rejected_list = []
    
    for code in parsed_codes:
        # Intentar buscar al paciente por HCL o número de documento
        patient = db.query(Patient).filter(
            (Patient.nro_historia_clinica == code) |
            (Patient.nro_historia_clinica == f"H-{code}") |
            (Patient.numero_documento == code)
        ).first()
        
        if not patient:
            rejected_list.append({
                "code": code,
                "reason": "El código no corresponde a ningún paciente registrado."
            })
            continue
            
        # Buscar cita activa para la fecha indicada
        appt = db.query(Appointment).join(ProgramacionTurno).filter(
            Appointment.id_paciente == patient.id,
            ProgramacionTurno.fecha == query_date,
            Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
        ).first()
        
        if not appt:
            rejected_list.append({
                "code": code,
                "reason": f"Paciente {patient.full_name} sin cita programada activa para el día {query_date.strftime('%Y-%m-%d')}."
            })
            continue
            
        # Verificar estado físico de la historia
        exist_out = db.query(MovimientoHistoria).filter(
            MovimientoHistoria.id_paciente == patient.id,
            MovimientoHistoria.fecha_retorno.is_(None)
        ).order_by(MovimientoHistoria.fecha_salida.desc()).first()
        
        if action.upper() == "ENTREGAR":
            if exist_out:
                rejected_list.append({
                    "code": code,
                    "reason": f"La Historia Clínica de {patient.full_name} ya está fuera (Destino: {exist_out.destino} - {exist_out.detalle_destino or ''})."
                })
                continue
                
            # Procesar Salida
            movement = MovimientoHistoria(
                id_paciente=patient.id,
                id_cita=appt.id,
                origen="ARCHIVO",
                destino=destino.upper(),
                detalle_destino=f"Consultorio de {appt.programacion.servicio.nombre}",
                responsable_entrega=operator_id,
                responsable_recepcion="ENTREGA EN BLOQUE",
                fecha_salida=datetime.now(),
                observaciones="Salida registrada en bloque por lector de códigos"
            )
            db.add(movement)
            db.flush()
            processed_list.append({
                "code": code,
                "patient_name": patient.full_name,
                "hcl": patient.nro_historia_clinica,
                "action": "ENTREGADA",
                "detail": movement.detalle_destino
            })
            
        elif action.upper() == "RETORNAR":
            if not exist_out:
                rejected_list.append({
                    "code": code,
                    "reason": f"La Historia Clínica de {patient.full_name} ya se encuentra en el Archivo."
                })
                continue
                
            # Procesar Retorno
            exist_out.fecha_retorno = datetime.now()
            exist_out.recibido_retorno_por = operator_id
            existing_obs = exist_out.observaciones or ""
            exist_out.observaciones = f"{existing_obs} | Retorno en bloque".strip(" | ")
            
            db.add(exist_out)
            db.flush()
            processed_list.append({
                "code": code,
                "patient_name": patient.full_name,
                "hcl": patient.nro_historia_clinica,
                "action": "RETORNADA",
                "detail": "Archivo Clínico"
            })
            
    db.commit()
    return {
        "status": "success",
        "processed": processed_list,
        "rejected": rejected_list
    }

@router.get("/patient/{patient_id}/history-tracking")
def get_patient_history_tracking(patient_id: int, db: Session = Depends(get_db)):
    """Retorna la ubicación actual y todo el historial de movimientos de la historia clínica física de un paciente."""
    # 1. Verificar si hay un movimiento activo (fecha_retorno es nulo)
    active = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.id_paciente == patient_id,
        MovimientoHistoria.fecha_retorno.is_(None)
    ).first()
    
    current_location = {
        "is_out": active is not None,
        "destino": active.destino if active else "ARCHIVO CLÍNICO",
        "detalle_destino": active.detalle_destino if active else None,
        "responsable_recepcion": active.responsable_recepcion if active else None,
        "fecha_salida": active.fecha_salida.strftime("%Y-%m-%d %H:%M") if active else None,
        "entregado_por": active.entregador.username if (active and active.entregador) else None,
        "observaciones": active.observaciones if active else None
    }
    
    # 2. Cargar historial completo de movimientos
    movements = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.id_paciente == patient_id
    ).order_by(MovimientoHistoria.fecha_salida.desc()).all()
    
    history = [
        {
            "id": m.id,
            "origen": m.origen,
            "destino": m.destino,
            "detalle_destino": m.detalle_destino,
            "responsable_recepcion": m.responsable_recepcion,
            "entregado_por": m.entregador.username if m.entregador else "N/A",
            "fecha_salida": m.fecha_salida.strftime("%Y-%m-%d %H:%M"),
            "fecha_retorno": m.fecha_retorno.strftime("%Y-%m-%d %H:%M") if m.fecha_retorno else None,
            "recibido_retorno_por": m.recibidor_retorno.username if m.recibidor_retorno else None,
            "observaciones": m.observaciones
        }
        for m in movements
    ]
    
    return {
        "current_location": current_location,
        "history": history
    }
