from fastapi import APIRouter, Depends, HTTPException, Query, Form, Request
from sqlalchemy.orm import Session
from sqlalchemy import or_
from datetime import date, datetime
from app.database import get_db
from app.models.patient import Patient
from app.models.user import User
from app.routers import check_session_api

from app.services.sis_validation_service import SisValidationService

router = APIRouter(prefix="/patients", tags=["Pacientes"], dependencies=[Depends(check_session_api)])

@router.get("/search")
async def search_patients(q: str = Query(..., min_length=3), db: Session = Depends(get_db)):
    """Buscador autocomplete asíncrono de pacientes por documento o nombres con consulta SIS en tiempo real."""
    q_clean = q.strip()
    
    # 1. Ejecutar consulta SIS en tiempo real si el término de búsqueda parece un documento completo
    is_dni = q_clean.isdigit() and (len(q_clean) == 8 or len(q_clean) == 7)
    is_temporal = q_clean.upper().startswith("E") and len(q_clean) >= 6
    is_contract = q_clean.isdigit() and len(q_clean) >= 8

    if is_dni or is_temporal or is_contract:
        sis_result = await SisValidationService.validate_sis_status(q_clean)
        if sis_result["valid"]:
            # Buscar si el paciente ya existe localmente en MySQL (por documento o seguro)
            seg_variations = [q_clean]
            if q_clean.startswith("E-"):
                seg_variations.append(q_clean[2:])
                seg_variations.append("SIS-" + q_clean)
                seg_variations.append("SIS-" + q_clean[2:])
            elif q_clean.isdigit():
                seg_variations.append("E-" + q_clean)
                seg_variations.append("SIS-" + q_clean)
                seg_variations.append("SIS-E-" + q_clean)

            patient = db.query(Patient).filter(
                or_(
                    Patient.numero_documento == q_clean,
                    Patient.numero_seguro.in_(seg_variations)
                )
            ).first()
            
            # Separar nombres y apellidos recibidos
            full_name = sis_result["full_name"]
            parts = full_name.split()
            if len(parts) >= 3:
                ap_p = parts[0]
                ap_m = parts[1]
                names = " ".join(parts[2:])
            elif len(parts) == 2:
                ap_p = parts[0]
                ap_m = ""
                names = parts[1]
            else:
                ap_p = ""
                ap_m = ""
                names = full_name

            # Configurar datos del seguro y documento
            fec_nac = sis_result["fec_nac"] or date(1990, 1, 1)

            if not patient:
                if is_temporal or is_contract:
                    # Autogenerar correlativo secuencial SD-XXXXXX para evitar duplicados en la base de datos
                    last_patient = db.query(Patient).filter(Patient.numero_documento.like("SD-%")).order_by(Patient.numero_documento.desc()).first()
                    if last_patient:
                        try:
                            last_num = int(last_patient.numero_documento.split("-")[1])
                            next_num = last_num + 1
                        except Exception:
                            next_num = 1
                    else:
                        next_num = 1
                    nr_doc = f"SD-{next_num:06d}"
                    id_tipo_doc = 5 # Sin Documento
                    hcl = f"H-{nr_doc}"
                else:
                    nr_doc = q_clean
                    id_tipo_doc = 1 # DNI
                    hcl = f"H-{q_clean}"

                # Asegurar formato E- para el seguro si es temporal/contrato
                seg_val = q_clean.upper()
                if is_contract or is_temporal:
                    if not seg_val.startswith("E-") and not seg_val.startswith("E"):
                        seg_val = f"E-{seg_val}"
                    elif seg_val.startswith("E") and not seg_val.startswith("E-"):
                        seg_val = f"E-{seg_val[1:]}"
                else:
                    seg_val = f"SIS-{q_clean}"

                patient = Patient(
                    nro_historia_clinica=hcl,
                    id_tipo_documento=id_tipo_doc,
                    numero_documento=nr_doc,
                    nombres=names,
                    apellido_paterno=ap_p,
                    apellido_materno=ap_m,
                    fecha_nacimiento=fec_nac,
                    sexo=sis_result.get("sex", "F"), 
                    id_financiador=2, # S.I.S (Nuevo código)
                    numero_seguro=seg_val,
                    id_ipress=sis_result.get("renaes")
                )
                db.add(patient)
            else:
                # Si existía, se actualiza su financiación a SIS
                patient.id_financiador = 2 # S.I.S (Nuevo código)
                patient.id_ipress = sis_result.get("renaes")
                
                # Asegurar formato E- para el seguro si es temporal/contrato
                seg_val = q_clean.upper()
                if is_contract or is_temporal:
                    if not seg_val.startswith("E-") and not seg_val.startswith("E"):
                        seg_val = f"E-{seg_val}"
                    elif seg_val.startswith("E") and not seg_val.startswith("E-"):
                        seg_val = f"E-{seg_val[1:]}"
                    patient.numero_seguro = seg_val
                else:
                    patient.numero_seguro = f"SIS-{q_clean}"
                    
                db.add(patient)
                
            db.commit()

    # 2. Realizar la consulta local en MySQL por aproximación (tokenización por espacios)
    query_local = db.query(Patient)
    tokens = [t.strip() for t in q_clean.split() if t.strip()]
    if tokens:
        from sqlalchemy import and_
        for token in tokens:
            query_local = query_local.filter(
                or_(
                    Patient.numero_documento.like(f"%{token}%"),
                    Patient.nro_historia_clinica.like(f"%{token}%"),
                    Patient.numero_seguro.like(f"%{token}%"),
                    Patient.nombres.like(f"%{token}%"),
                    Patient.apellido_paterno.like(f"%{token}%"),
                    Patient.apellido_materno.like(f"%{token}%")
                )
            )
    else:
        query_local = query_local.filter(False) # No retornar nada si está vacío

    patients = query_local.limit(10).all()
    
    return [
        {
            "id": p.id,
            "hcl": p.nro_historia_clinica,
            "document": p.numero_documento,
            "full_name": p.full_name,
            "age": p.fecha_nacimiento.strftime("%Y-%m-%d"),
            "sex": p.sexo,
            "financiador": p.financiador.descripcion if p.financiador else "Particular"
        }
        for p in patients
    ]

@router.get("/search-cache")
async def search_patient_cache(
    doc: str = Query(..., min_length=3),
    type: str = Query(..., pattern="^(DNI|CE)$")
):
    """Consulta la caché local externa para DNI o CE con un timeout de 3 segundos."""
    import httpx
    url = f"http://172.30.4.21:8200/cache/paciente/{doc.strip()}?doc_type={type.strip().upper()}"
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(url)
            if response.status_code != 200:
                raise HTTPException(status_code=404, detail="El paciente no se encuentra en la caché local.")
            
            data = response.json()
            return {
                "status": "success",
                "name": data.get("name", "").strip().upper(),
                "last_name": data.get("last_name", "").strip().upper(),
                "last_name_m": data.get("last_name_m", "").strip().upper(),
                "gender": data.get("gender", "").strip().upper(),
                "birth_date": data.get("birth_date", ""),
                "type_doc": data.get("type_doc", 1),
                "direccion_his": data.get("direccion_his")
            }
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503, 
            detail="Servidor de consulta rápida no disponible temporalmente (Timeout o error de conexión)."
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error al consultar la caché local: {str(exc)}"
        )

@router.get("/{patient_id}")
def get_patient(patient_id: int, db: Session = Depends(get_db)):
    """Obtiene los detalles de un paciente específico."""
    patient = db.query(Patient).filter_by(id=patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Paciente no encontrado.")
    return {
        "id": patient.id,
        "hcl": patient.nro_historia_clinica,
        "nombres": patient.nombres,
        "apellido_paterno": patient.apellido_paterno,
        "apellido_materno": patient.apellido_materno,
        "id_tipo_documento": patient.id_tipo_documento,
        "numero_documento": patient.numero_documento,
        "fecha_nacimiento": patient.fecha_nacimiento.strftime("%Y-%m-%d"),
        "sexo": patient.sexo,
        "domicilio_actual": patient.domicilio_actual,
        "id_financiador": patient.id_financiador,
        "numero_seguro": patient.numero_seguro,
        "financiador": patient.financiador.descripcion if patient.financiador else "Particular",
        "domicilio_procedencia": patient.domicilio_procedencia,
        "telefono": patient.telefono,
        "estado_civil": patient.estado_civil,
        "grado_instruccion": patient.grado_instruccion,
        "ocupacion": patient.ocupacion,
        "religion": patient.religion,
        "grupo_sanguineo": patient.grupo_sanguineo,
        "factor_rh": patient.factor_rh,
        "acompanante_nombre": patient.acompanante_nombre,
        "acompanante_dni": patient.acompanante_dni
    }

@router.post("/create")
def create_patient(
    request: Request,
    nro_historia_clinica: str = Form(None),
    id_tipo_documento: str = Form(None),
    numero_documento: str = Form(None),
    nombres: str = Form(None),
    apellido_paterno: str = Form(None),
    apellido_materno: str = Form(None),
    fecha_nacimiento: str = Form(None),
    sexo: str = Form(None),
    domicilio_actual: str = Form(None),
    id_financiador: str = Form(None),
    numero_seguro: str = Form(None),
    # Nuevos campos
    domicilio_procedencia: str = Form(None),
    telefono: str = Form(None),
    estado_civil: str = Form(None),
    grado_instruccion: str = Form(None),
    ocupacion: str = Form(None),
    religion: str = Form(None),
    grupo_sanguineo: str = Form(None),
    factor_rh: str = Form(None),
    acompanante_nombre: str = Form(None),
    acompanante_dni: str = Form(None),
    db: Session = Depends(get_db)
):
    """Crea un nuevo paciente manualmente en la base de datos MySQL."""
    operator_id = request.session.get("user_id")
    operator = db.query(User).filter_by(id=operator_id).first()
    if not operator or not operator.has_permission("gestionar_historias"):
        raise HTTPException(status_code=403, detail="No cuenta con el permiso 'gestionar_historias' para crear o modificar historias clínicas.")

    if not nombres or not apellido_paterno or not apellido_materno or not fecha_nacimiento or not sexo:
        raise HTTPException(status_code=400, detail="Los campos Nombres, Apellidos, Fecha de Nacimiento y Sexo son obligatorios.")

    try:
        id_tipo_doc = int(id_tipo_documento) if id_tipo_documento else 1
    except ValueError:
        id_tipo_doc = 1
        
    try:
        id_fin = int(id_financiador) if id_financiador else 1
    except ValueError:
        id_fin = 1

    nr_doc = numero_documento.strip() if numero_documento else ""
    if id_tipo_doc == 5 or nr_doc == "AUTOGENERADO" or not nr_doc:
        # Autogenerar correlativo secuencial SD-XXXXXX para evitar duplicados en la base de datos
        last_patient = db.query(Patient).filter(Patient.numero_documento.like("SD-%")).order_by(Patient.numero_documento.desc()).first()
        if last_patient:
            try:
                last_num = int(last_patient.numero_documento.split("-")[1])
                next_num = last_num + 1
            except Exception:
                next_num = 1
        else:
            next_num = 1
        nr_doc = f"SD-{next_num:06d}"
        
        # Validar y formatear código de asegurado (N° de Seguro) E-XXXX
        if numero_seguro:
            seg_clean = numero_seguro.strip().upper()
            if not seg_clean.startswith("E-") and not seg_clean.startswith("E"):
                seg_clean = f"E-{seg_clean}"
            elif seg_clean.startswith("E") and not seg_clean.startswith("E-"):
                seg_clean = f"E-{seg_clean[1:]}"
            numero_seguro = seg_clean

    # Validar si ya existe
    existing = db.query(Patient).filter_by(numero_documento=nr_doc).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Ya existe un paciente con el número de documento {nr_doc}.")
        
    hcl = nro_historia_clinica.strip() if nro_historia_clinica else f"H-{nr_doc}"
    
    try:
        fec_nac = datetime.strptime(fecha_nacimiento, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha de nacimiento inválido. Debe ser YYYY-MM-DD.")

    patient = Patient(
        nro_historia_clinica=hcl[:50],
        id_tipo_documento=id_tipo_doc,
        numero_documento=nr_doc[:30],
        nombres=nombres.strip().upper()[:100],
        apellido_paterno=apellido_paterno.strip().upper()[:100],
        apellido_materno=apellido_materno.strip().upper()[:100],
        fecha_nacimiento=fec_nac,
        sexo=sexo.strip().upper()[:1],
        domicilio_actual=domicilio_actual.strip()[:255] if domicilio_actual else "",
        id_financiador=id_fin,
        numero_seguro=numero_seguro.strip()[:50] if numero_seguro else None,
        # Nuevos campos
        domicilio_procedencia=domicilio_procedencia.strip()[:255] if domicilio_procedencia else "",
        telefono=telefono.strip()[:20] if telefono else "",
        estado_civil=estado_civil.strip().upper()[:20] if estado_civil else "",
        grado_instruccion=grado_instruccion.strip().upper()[:50] if grado_instruccion else "",
        ocupacion=ocupacion.strip().upper()[:100] if ocupacion else "",
        religion=religion.strip().upper()[:50] if religion else "",
        grupo_sanguineo=grupo_sanguineo.strip().upper()[:5] if grupo_sanguineo else "",
        factor_rh=factor_rh.strip()[:5] if factor_rh else "",
        acompanante_nombre=acompanante_nombre.strip().upper()[:150] if acompanante_nombre else "",
        acompanante_dni=acompanante_dni.strip()[:8] if acompanante_dni else ""
    )
    
    try:
        db.add(patient)
        db.commit()
        return {"status": "success", "message": f"Paciente {patient.full_name} creado con éxito.", "patient_id": patient.id}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al registrar paciente: {e}")

@router.post("/{patient_id}/update")
def update_patient(
    patient_id: int,
    request: Request,
    id_tipo_documento: str = Form(None),
    numero_documento: str = Form(None),
    nro_historia_clinica: str = Form(None),
    nombres: str = Form(None),
    apellido_paterno: str = Form(None),
    apellido_materno: str = Form(None),
    fecha_nacimiento: str = Form(None),
    sexo: str = Form(None),
    domicilio_actual: str = Form(None),
    id_financiador: str = Form(None),
    numero_seguro: str = Form(None),
    # Nuevos campos
    domicilio_procedencia: str = Form(None),
    telefono: str = Form(None),
    estado_civil: str = Form(None),
    grado_instruccion: str = Form(None),
    ocupacion: str = Form(None),
    religion: str = Form(None),
    grupo_sanguineo: str = Form(None),
    factor_rh: str = Form(None),
    acompanante_nombre: str = Form(None),
    acompanante_dni: str = Form(None),
    db: Session = Depends(get_db)
):
    """Actualiza la información de un paciente en MySQL."""
    operator_id = request.session.get("user_id")
    operator = db.query(User).filter_by(id=operator_id).first()
    if not operator or not operator.has_permission("gestionar_historias"):
        raise HTTPException(status_code=403, detail="No cuenta con el permiso 'gestionar_historias' para crear o modificar historias clínicas.")

    patient = db.query(Patient).filter_by(id=patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Paciente no encontrado.")
        
    if not nombres or not apellido_paterno or not apellido_materno or not fecha_nacimiento or not sexo:
        raise HTTPException(status_code=400, detail="Los campos Nombres, Apellidos, Fecha de Nacimiento y Sexo son obligatorios.")

    try:
        fec_nac = datetime.strptime(fecha_nacimiento, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha de nacimiento inválido.")

    try:
        id_fin = int(id_financiador) if id_financiador else 1
    except ValueError:
        id_fin = 1

    try:
        id_tipo_doc = int(id_tipo_documento) if id_tipo_documento else patient.id_tipo_documento
    except ValueError:
        id_tipo_doc = patient.id_tipo_documento

    # Actualizar tipo y número de documento si corresponde
    if id_tipo_doc:
        patient.id_tipo_documento = id_tipo_doc
    if numero_documento and numero_documento != "AUTOGENERADO":
        nr_doc_clean = numero_documento.strip()
        if nr_doc_clean and nr_doc_clean != patient.numero_documento:
            existing = db.query(Patient).filter_by(numero_documento=nr_doc_clean).first()
            if existing and existing.id != patient.id:
                raise HTTPException(status_code=400, detail=f"Ya existe otro paciente con el número de documento {nr_doc_clean}.")
            patient.numero_documento = nr_doc_clean

    patient.nro_historia_clinica = nro_historia_clinica.strip()[:50] if nro_historia_clinica else patient.nro_historia_clinica
    patient.nombres = nombres.strip().upper()[:100]
    patient.apellido_paterno = apellido_paterno.strip().upper()[:100]
    patient.apellido_materno = apellido_materno.strip().upper()[:100]
    patient.fecha_nacimiento = fec_nac
    patient.sexo = sexo.strip().upper()[:1]
    patient.domicilio_actual = domicilio_actual.strip()[:255] if domicilio_actual else ""
    patient.id_financiador = id_fin
    
    # Validar y formatear código de asegurado (N° de Seguro) E-XXXX si es Sin Documento (ID 5)
    if patient.id_tipo_documento == 5 and numero_seguro:
        seg_clean = numero_seguro.strip().upper()
        if not seg_clean.startswith("E-") and not seg_clean.startswith("E"):
            seg_clean = f"E-{seg_clean}"
        elif seg_clean.startswith("E") and not seg_clean.startswith("E-"):
            seg_clean = f"E-{seg_clean[1:]}"
        patient.numero_seguro = seg_clean[:50]
    else:
        patient.numero_seguro = numero_seguro.strip()[:50] if numero_seguro else None

    # Nuevos campos
    patient.domicilio_procedencia = domicilio_procedencia.strip()[:255] if domicilio_procedencia else ""
    patient.telefono = telefono.strip()[:20] if telefono else ""
    patient.estado_civil = estado_civil.strip().upper()[:20] if estado_civil else ""
    patient.grado_instruccion = grado_instruccion.strip().upper()[:50] if grado_instruccion else ""
    patient.ocupacion = ocupacion.strip().upper()[:100] if ocupacion else ""
    patient.religion = religion.strip().upper()[:50] if religion else ""
    patient.grupo_sanguineo = grupo_sanguineo.strip().upper()[:5] if grupo_sanguineo else ""
    patient.factor_rh = factor_rh.strip()[:5] if factor_rh else ""
    patient.acompanante_nombre = acompanante_nombre.strip().upper()[:150] if acompanante_nombre else ""
    patient.acompanante_dni = acompanante_dni.strip()[:8] if acompanante_dni else ""

    try:
        db.add(patient)
        db.commit()
        return {"status": "success", "message": "Filiación del paciente actualizada correctamente."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al actualizar paciente: {e}")

@router.get("/{patient_id}/validate-sis")
async def validate_patient_sis(patient_id: int, db: Session = Depends(get_db)):
    """Valida el estado del SIS del paciente contra el webservice externo en tiempo real."""
    patient = db.query(Patient).filter_by(id=patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Paciente no encontrado.")
        
    # Solo validar si su financiador es SIS
    if patient.id_financiador != 2:
        return {"valid": True, "is_sis": False, "reason": "El paciente no cuenta con financiamiento SIS."}
        
    doc_to_check = patient.numero_documento
    # Si es un documento temporal autogenerado (SD-), usar el número de seguro
    if doc_to_check.startswith("SD-") and patient.numero_seguro:
        doc_to_check = patient.numero_seguro.replace("SIS-", "")
        
    res = await SisValidationService.validate_sis_status(doc_to_check, db=db)
    return {
        "valid": res["valid"],
        "is_sis": True,
        "reason": res["reason"],
        "requires_referral": res.get("requires_referral", False),
        "renaes_origen": res.get("renaes_origen"),
        "renaes": res.get("renaes"),
        "full_name": res.get("full_name")
    }

@router.get("/{patient_id}/active-agreements")
def get_patient_active_agreements(
    patient_id: int,
    db: Session = Depends(get_db)
):
    """Retorna la lista de IDs de financiadores de tipo CONVENIO con autorizaciones activas para este paciente."""
    from app.models.appointment import AutorizacionConvenio
    
    active_convs = db.query(AutorizacionConvenio).filter(
        AutorizacionConvenio.id_paciente == patient_id,
        AutorizacionConvenio.estado == "ACTIVO"
    ).all()
    
    financiador_ids = list(set([c.id_financiador for c in active_convs]))
    return {"financiadores": financiador_ids}

