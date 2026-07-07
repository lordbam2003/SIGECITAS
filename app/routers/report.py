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
        "ref_ipress_nombre": "IPRESS ORIGEN" if ref else None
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
