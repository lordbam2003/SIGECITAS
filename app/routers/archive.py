from fastapi import APIRouter, Depends, HTTPException, Form, Query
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
    patient_id: int = Form(...),
    destino: str = Form(...), # SERVICIO, HOSPITALIZACION, CALIDAD, ARCHIVO, OTRO
    detalle_destino: str = Form(None),
    responsable_recepcion: str = Form(...),
    operator_id: int = Form(...), # Personal de Archivo
    id_cita: int = Form(None),
    observaciones: str = Form(None),
    db: Session = Depends(get_db)
):
    """Registra la salida física de una Historia Clínica desde el Archivo."""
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
    operator_id: int = Form(...), # Personal de Archivo que recibe
    observaciones: str = Form(None),
    db: Session = Depends(get_db)
):
    """Registra el retorno físico de una Historia Clínica al Archivo."""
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
