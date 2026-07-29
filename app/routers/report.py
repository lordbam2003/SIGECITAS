from fastapi import APIRouter, Depends, HTTPException, Query, Response, Request
from sqlalchemy.orm import Session
from datetime import datetime
from app.database import get_db
from app.models.appointment import Appointment, ProgramacionTurno
from app.services.pdf_service import PdfService
from app.routers import check_session_api

router = APIRouter(prefix="/reports", tags=["Reportes PDF - FUA e HIS"], dependencies=[Depends(check_session_api)])

@router.get("/his/download")
def download_his_report(
    programacion_id: int = Query(...),
    db: Session = Depends(get_db)
):
    """
    Descarga el reporte de programación HIS (A4 Horizontal, 25 registros por página)
    para un turno y especialidad específicos.
    """
    prog = db.query(ProgramacionTurno).filter_by(id=programacion_id).first()
    if not prog:
        raise HTTPException(status_code=404, detail="La programación de agenda especificada no existe.")
        
    # Obtener todas las citas activas vinculadas a este turno
    appointments = db.query(Appointment).filter(
        Appointment.id_programacion == programacion_id,
        Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
    ).order_by(Appointment.numero_cupo).all()

    if not appointments:
        raise HTTPException(status_code=400, detail="No existen citas reservadas o atendidas en este turno para generar el reporte HIS.")

    # Formatear datos para el motor de ReportLab
    appointments_list = []
    for appt in appointments:
        patient = appt.paciente
        # Calcular edad
        from app.services.rules_engine import calculate_age_at_date
        age = calculate_age_at_date(patient.fecha_nacimiento, prog.fecha)
        
        appointments_list.append({
            "patient_name": patient.full_name,
            "dni": patient.numero_documento,
            "age": age,
            "gender": patient.sexo,
            "day": appt.fecha_hora.day
        })

    # Generar bytes del PDF
    pdf_bytes = PdfService.generate_his_report(
        date_str=prog.fecha.strftime("%Y-%m-%d"),
        service_name=prog.servicio.nombre,
        prof_name=prog.profesional.full_name if prog.profesional else "N/A",
        prof_dni=prog.profesional.numero_documento if prog.profesional else "N/A",
        ups_code=prog.servicio.codigo_ups,
        turno=prog.turno,
        appointments=appointments_list
    )

    filename = f"reporte_his_{prog.servicio.nombre.replace(' ', '_')}_{prog.fecha.strftime('%Y%m%d')}.pdf"
    
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@router.get("/fua/{appointment_id}/download")
def download_fua_report(
    appointment_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Descarga el formato FUA (220mm x 340mm) con coordenadas precisas
    para calzar sobre el formulario oficial preimpreso del SIS.
    """
    appt = db.query(Appointment).filter_by(id=appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Cita no encontrada.")
        
    patient = appt.paciente
    ref = appt.referencia
    
    # Buscar nombre del EESS origen en el JSON
    ref_ipress_nombre = None
    if ref:
        ref_ipress_nombre = "Código: " + ref.codigo_ipress_origen
        import json
        import os
        filepath = "referencias_enriquecidas.json"
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    code_str = str(ref.codigo_ipress_origen).strip()
                    for item in data.get("items", []):
                        item_code = str(item.get("codunico")).strip()
                        if item_code == code_str:
                            ref_ipress_nombre = item.get("nombestorigen", "").strip()
                            break
                        try:
                            if int(item_code) == int(code_str):
                                ref_ipress_nombre = item.get("nombestorigen", "").strip()
                                break
                        except ValueError:
                            pass
            except Exception:
                pass

    # Formatear datos del FUA
    fua_data = {
        "tipo_doc": patient.id_tipo_documento,
        "documento": patient.numero_documento,
        "cod_asegurado": patient.numero_seguro or "",
        "nombre": patient.nombres,
        "apellido_p": patient.apellido_paterno,
        "apellido_m": patient.apellido_materno,
        "ref_nro_hoja": ref.numero_referencia if ref else None,
        "ref_ipress_id": ref.codigo_ipress_origen if ref else None,
        "ref_ipress_nombre": ref_ipress_nombre
    }

    # Generar bytes del PDF
    pdf_bytes = PdfService.generate_fua_pdf(fua_data)
    filename = f"fua_cita_{patient.numero_documento}_{appt.fecha_hora.strftime('%Y%m%d')}.pdf"
    
    # Actualizar cola de impresión si existe, o crearla
    from app.models.tracking import ColaImpresion, CitaCambioEstado
    print_job = db.query(ColaImpresion).filter_by(id_cita=appointment_id).first()
    if not print_job:
        print_job = ColaImpresion(id_cita=appointment_id)
    print_job.estado_impresion_PN = 'Y'
    print_job.fecha_impresion = datetime.now()
    db.add(print_job)
    
    # Registrar log en auditoría de cambios de estado
    operator_id = request.session.get("user_id", 1) if request else 1
    log = CitaCambioEstado(
        id_cita=appointment_id,
        estado_anterior=appt.estado,
        estado_nuevo=appt.estado,
        cambiado_por=operator_id,
        motivo="FUA impreso/descargado por el usuario"
    )
    db.add(log)
    db.commit()
    
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@router.get("/pending-histories/download")
def download_pending_histories_report(
    request: Request,
    fecha: str = Query(None),
    db: Session = Depends(get_db)
):
    """
    Genera y descarga un PDF A4 Vertical con la lista de historias clínicas
    físicas que aún no han sido entregadas a consultorio para la fecha especificada.
    """
    # Determinar fecha (por defecto hoy)
    if not fecha:
        from datetime import date
        fecha_date = date.today()
        fecha_str = fecha_date.strftime("%Y-%m-%d")
    else:
        try:
            fecha_date = datetime.strptime(fecha, "%Y-%m-%d").date()
            fecha_str = fecha
        except ValueError:
            from datetime import date
            fecha_date = date.today()
            fecha_str = fecha_date.strftime("%Y-%m-%d")

    # Obtener especialidades permitidas del usuario si existen
    user_id = request.session.get("user_id")
    from app.models.user import User
    user = db.query(User).filter_by(id=user_id).first()
    is_admin = any(role.name == "ADMIN" for role in user.roles) if user else False
    
    allowed_service_ids = None
    if user and user.servicios and not is_admin:
        allowed_service_ids = [s.id for s in user.servicios if s.activo]

    # Obtener citas de la fecha
    query = db.query(Appointment).join(ProgramacionTurno).filter(
        ProgramacionTurno.fecha == fecha_date,
        Appointment.estado == "RESERVADA"
    )
    
    if allowed_service_ids is not None:
        query = query.filter(ProgramacionTurno.id_servicio.in_(allowed_service_ids))

    appointments = query.order_by(Appointment.fecha_hora).all()

    from app.models.tracking import MovimientoHistoria

    # Filtrar aquellas cuya historia clínica no ha sido entregada (está en ARCHIVO)
    # 1. Obtener movimientos de historia activa
    active_movements = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.fecha_retorno.is_(None)
    ).all()
    active_movements_map = {m.id_paciente: m for m in active_movements}

    # 2. Obtener movimientos de las citas específicas
    appt_ids = [appt.id for appt in appointments]
    appt_movements = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.id_cita.in_(appt_ids)
    ).all() if appt_ids else []
    appt_movements_map = {m.id_cita: m for m in appt_movements}

    pending_list = []
    for appt in appointments:
        # Determinar el estado físico de la historia
        m_appt = appt_movements_map.get(appt.id)
        if m_appt:
            if m_appt.fecha_retorno is None:
                hcl_status_key = "CONSULTORIO"
            else:
                hcl_status_key = "DEVUELTO"
        else:
            # Si no hay movimiento para esta cita, verificar si está fuera por otra cita del mismo paciente
            move = active_movements_map.get(appt.id_paciente)
            if move:
                hcl_status_key = "CONSULTORIO_OTRO"
            else:
                hcl_status_key = "ARCHIVO"

        # Si el estado de la historia es 'ARCHIVO' (está en el archivo clínico, no entregada)
        if hcl_status_key == "ARCHIVO":
            pending_list.append({
                "numero_cupo": appt.numero_cupo,
                "hora": appt.fecha_hora.strftime("%H:%M"),
                "hcl": appt.paciente.nro_historia_clinica,
                "patient_name": appt.paciente.full_name,
                "dni": appt.paciente.numero_documento,
                "service_name": appt.programacion.servicio.nombre,
                "professional_name": appt.programacion.profesional.full_name if appt.programacion.profesional else "N/A"
            })

    if not pending_list:
        raise HTTPException(status_code=400, detail="No se encontraron citas con historias clínicas pendientes de entrega para esta fecha.")

    # Generar el PDF
    pdf_bytes = PdfService.generate_pending_histories_pdf(fecha_str, pending_list)
    filename = f"historias_pendientes_{fecha_str.replace('-', '')}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
