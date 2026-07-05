import hashlib
from fastapi import APIRouter, Depends, HTTPException, Request, Form
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session
from datetime import datetime, date
from app.database import get_db
from app.models.patient import Patient, Financiador
from app.models.appointment import Service, ProgramacionTurno, Referencia, AutorizacionConvenio, Appointment
from app.models.tracking import MovimientoHistoria, ColaImpresion
from app.models.user import User, Role

router = APIRouter(prefix="/web", tags=["Vistas Web (HTML/Jinja2)"])

def inject_permissions(request: Request):
    user_id = request.session.get("user_id")
    if user_id and "permissions" not in request.session:
        from app.database import SessionLocal
        db = SessionLocal()
        try:
            user = db.query(User).filter_by(id=user_id).first()
            if user:
                perms = []
                for r in user.roles:
                    if r.name == "ADMIN":
                        perms = ["gestionar_usuarios", "gestionar_convenios", "gestionar_archivo", "aprobar_primera_atencion", "registrar_citas_adicionales", "gestionar_historias", "ver_agenda"]
                        break
                    if r.permissions:
                        perms.extend([p.strip() for p in r.permissions.split(",") if p.strip()])
                request.session["permissions"] = list(set(perms))
        finally:
            db.close()
    return {}

templates = Jinja2Templates(directory="app/templates", context_processors=[inject_permissions])

def get_sha256_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

@router.get("/login", response_class=HTMLResponse)
def get_login_view(request: Request):
    """Muestra la pantalla de inicio de sesión."""
    # Si ya está logueado, redirigir al dashboard
    if request.session.get("user_id"):
        return RedirectResponse(url="/web/dashboard", status_code=303)
    return templates.TemplateResponse("login.html", {"request": request, "error": None})

@router.post("/login")
def process_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    """Procesa las credenciales del login."""
    hashed = get_sha256_hash(password)
    user = db.query(User).filter_by(username=username, password_hash=hashed, active=True).first()
    
    if not user:
        return templates.TemplateResponse(
            "login.html", 
            {"request": request, "error": "Nombre de usuario o contraseña incorrectos."}
        )
    
    # Guardar en sesión
    request.session["user_id"] = user.id
    request.session["username"] = user.username
    role_name = user.roles[0].name if user.roles else "OPERADOR"
    request.session["role"] = role_name
    
    # Cargar y guardar lista de permisos en la sesión
    perms = []
    for r in user.roles:
        if r.name == "ADMIN":
            perms = ["gestionar_usuarios", "gestionar_convenios", "gestionar_archivo", "aprobar_primera_atencion", "registrar_citas_adicionales", "gestionar_historias", "ver_agenda"]
            break
        if r.permissions:
            perms.extend([p.strip() for p in r.permissions.split(",") if p.strip()])
    request.session["permissions"] = list(set(perms))
    
    return RedirectResponse(url="/web/dashboard", status_code=303)

@router.get("/logout")
def process_logout(request: Request):
    """Cierra la sesión del usuario."""
    request.session.clear()
    return RedirectResponse(url="/web/login", status_code=303)


@router.get("/dashboard", response_class=HTMLResponse)
def get_dashboard_view(request: Request, db: Session = Depends(get_db)):
    """Renderiza la vista principal del Dashboard."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    today = date.today()
    
    # 1. Calcular estadísticas
    citas_hoy = db.query(Appointment).filter(
        Appointment.estado.in_(["RESERVADA", "ATENDIDA"]),
        func.date(Appointment.fecha_hora) == today
    ).count()

    historias_fuera = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.fecha_retorno.is_(None)
    ).count()

    tickets_pendientes = db.query(ColaImpresion).filter_by(estado_impresion_PN='N').count()
    total_pacientes = db.query(Patient).count()

    stats = {
        "citas_hoy": citas_hoy,
        "historias_fuera": historias_fuera,
        "tickets_pendientes": tickets_pendientes,
        "total_pacientes": total_pacientes
    }

    # 2. Consultar turnos/agendas de hoy
    agendas = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.fecha == today,
        ProgramacionTurno.estado == "ACTIVO"
    ).all()

    # 3. Consultar últimos movimientos de historias
    ultimos_movimientos = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.fecha_retorno.is_(None)
    ).order_by(MovimientoHistoria.fecha_salida.desc()).limit(5).all()

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "active_menu": "dashboard",
            "stats": stats,
            "agendas": agendas,
            "ultimos_movimientos": ultimos_movimientos,
            "today_date": today.strftime("%Y-%m-%d")
        }
    )

@router.get("/admission", response_class=HTMLResponse)
def get_admission_view(request: Request, db: Session = Depends(get_db)):
    """Renderiza la vista de admisiones y convenios."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    servicios = db.query(Service).order_by(Service.nombre).all()
    return templates.TemplateResponse(
        "admission.html",
        {
            "request": request,
            "active_menu": "admission",
            "servicios": servicios
        }
    )

@router.post("/admission/referencia")
def save_admission_referencia(
    request: Request,
    patient_id: int = Form(...),
    numero_referencia: str = Form(...),
    codigo_ipress_origen: str = Form(...),
    fecha_emision: str = Form(...),
    id_servicio_destino: int = Form(...),
    diagnostico_cie10: str = Form(...),
    db: Session = Depends(get_db)
):
    """Procesa el formulario web para registrar una Hoja de Referencia SIS."""
    operator_id = request.session.get("user_id", 1)
    try:
        ref = Referencia(
            id_paciente=patient_id,
            numero_referencia=numero_referencia.strip().upper(),
            codigo_ipress_origen=codigo_ipress_origen.strip(),
            fecha_emision=datetime.strptime(fecha_emision, "%Y-%m-%d").date(),
            id_servicio_destino=id_servicio_destino,
            diagnostico_cie10=diagnostico_cie10.strip().upper(),
            estado="APROBADA",
            autorizado_por=operator_id,
            fecha_autorizacion=datetime.now()
        )
        # Actualizar paciente a tipo financiamiento SIS (2)
        patient = db.query(Patient).filter_by(id=patient_id).first()
        if patient:
            patient.id_financiador = 2
            patient.numero_seguro = f"SIS-{numero_referencia}"
            db.add(patient)
            
        db.add(ref)
        db.commit()
        return {"status": "success", "message": "Hoja de Referencia registrada y afiliación del paciente actualizada a SIS."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.post("/admission/convenio")
def save_admission_convenio(
    request: Request,
    patient_id: int = Form(...),
    id_financiador: int = Form(...),
    numero_carta_garantia: str = Form(...),
    fecha_emision: str = Form(...),
    fecha_limite: str = Form(...),
    cupos_autorizados: int = Form(...),
    id_servicio: int = Form(...),
    db: Session = Depends(get_db)
):
    """Procesa el formulario web para registrar una Carta de Garantía por Convenio."""
    operator_id = request.session.get("user_id", 1)
    try:
        # Obtener especialidad a vincular
        srv = db.query(Service).filter_by(id=id_servicio).first()
        if not srv:
            raise Exception("Servicio no encontrado.")
            
        aut = AutorizacionConvenio(
            id_paciente=patient_id,
            id_financiador=id_financiador,
            numero_carta_garantia=numero_carta_garantia.strip().upper(),
            fecha_emision=datetime.strptime(fecha_emision, "%Y-%m-%d").date(),
            fecha_limite=datetime.strptime(fecha_limite, "%Y-%m-%d").date(),
            cupos_autorizados=cupos_autorizados,
            cupos_usados=0,
            estado="ACTIVO",
            autorizado_por=operator_id
        )
        aut.servicios_coberturados.append(srv)

        # Actualizar afiliación del paciente al convenio seleccionado
        patient = db.query(Patient).filter_by(id=patient_id).first()
        if patient:
            patient.id_financiador = id_financiador
            patient.numero_seguro = numero_carta_garantia.strip().upper()
            db.add(patient)

        db.add(aut)
        db.commit()
        
        fin = db.query(Financiador).filter_by(id=id_financiador).first()
        fin_name = fin.descripcion if fin else "Convenio"
        return {"status": "success", "message": f"Carta de Garantía registrada. Afiliación del paciente actualizada a {fin_name}."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.get("/booking", response_class=HTMLResponse)
def get_booking_view(request: Request, db: Session = Depends(get_db)):
    """Renderiza la vista de programación de citas."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    servicios = db.query(Service).order_by(Service.nombre).all()
    today_str = date.today().strftime("%Y-%m-%d")
    return templates.TemplateResponse(
        "booking.html",
        {
            "request": request,
            "active_menu": "booking",
            "servicios": servicios,
            "today_date": today_str
        }
    )

@router.get("/archive", response_class=HTMLResponse)
def get_archive_view(request: Request, db: Session = Depends(get_db)):
    """Renderiza la vista del área de Archivo clínico."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    return templates.TemplateResponse(
        "archive.html",
        {
            "request": request,
            "active_menu": "archive"
        }
    )

@router.get("/admin/financiadores", response_class=HTMLResponse)
def get_admin_financiadores_view(request: Request, db: Session = Depends(get_db)):
    """Muestra el panel de administración de financiadores (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requieren permisos de administrador.")
    
    financiadores = db.query(Financiador).order_by(Financiador.id).all()
    return templates.TemplateResponse(
        "admin_financiadores.html",
        {
            "request": request,
            "active_menu": "financiadores",
            "financiadores": financiadores
        }
    )

@router.post("/admin/financiadores/create")
def create_funder(
    request: Request,
    id: int = Form(...),
    descripcion: str = Form(...),
    tipo: str = Form(...),
    db: Session = Depends(get_db)
):
    """Crea un nuevo financiador (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    # Verificar si el ID ya existe
    existing = db.query(Financiador).filter_by(id=id).first()
    if existing:
        return {"status": "error", "detail": f"Ya existe un financiador con el código {id}."}
        
    funder = Financiador(
        id=id,
        descripcion=descripcion.strip().upper(),
        tipo=tipo.strip().upper()
    )
    try:
        db.add(funder)
        db.commit()
        return {"status": "success", "message": "Financiador registrado correctamente."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.post("/admin/financiadores/{funder_id}/update")
def update_funder(
    funder_id: int,
    request: Request,
    descripcion: str = Form(...),
    tipo: str = Form(...),
    db: Session = Depends(get_db)
):
    """Actualiza un financiador existente (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    funder = db.query(Financiador).filter_by(id=funder_id).first()
    if not funder:
        raise HTTPException(status_code=404, detail="Financiador no encontrado.")
        
    funder.descripcion = descripcion.strip().upper()
    funder.tipo = tipo.strip().upper()
    try:
        db.add(funder)
        db.commit()
        return {"status": "success", "message": "Financiador actualizado correctamente."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.get("/admin/users", response_class=HTMLResponse)
def get_admin_users_view(request: Request, db: Session = Depends(get_db)):
    """Muestra el panel de administración de usuarios y roles (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requieren permisos de administrador.")
    
    users = db.query(User).order_by(User.id).all()
    roles = db.query(Role).order_by(Role.id).all()
    return templates.TemplateResponse(
        "admin_users.html",
        {
            "request": request,
            "active_menu": "users",
            "users": users,
            "roles": roles
        }
    )

@router.post("/admin/users/create")
def create_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    email: str = Form(None),
    role_name: str = Form(...),
    db: Session = Depends(get_db)
):
    """Crea un nuevo usuario en el sistema (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    username_clean = username.strip().lower()
    # Validar si ya existe
    existing = db.query(User).filter_by(username=username_clean).first()
    if existing:
        return {"status": "error", "detail": f"El usuario {username_clean} ya está registrado."}
        
    role = db.query(Role).filter_by(name=role_name).first()
    if not role:
        return {"status": "error", "detail": f"El rol {role_name} no existe."}
        
    pwd_hash = get_sha256_hash(password)
    user = User(
        username=username_clean,
        password_hash=pwd_hash,
        email=email.strip().lower() if email else None,
        active=True
    )
    user.roles.append(role)
    
    try:
        db.add(user)
        db.commit()
        return {"status": "success", "message": f"Usuario {username_clean} creado con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.post("/admin/users/{user_id}/update")
def update_user(
    user_id: int,
    request: Request,
    email: str = Form(None),
    role_name: str = Form(...),
    active: str = Form("true"),
    db: Session = Depends(get_db)
):
    """Actualiza los datos de un usuario existente (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        return {"status": "error", "detail": "Usuario no encontrado."}
        
    role = db.query(Role).filter_by(name=role_name).first()
    if not role:
        return {"status": "error", "detail": f"El rol {role_name} no existe."}
        
    user.email = email.strip().lower() if email else None
    user.active = active == "true"
    
    # Actualizar rol
    user.roles.clear()
    user.roles.append(role)
    
    try:
        db.add(user)
        db.commit()
        return {"status": "success", "message": "Datos de usuario actualizados correctamente."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.post("/admin/users/{user_id}/reset-password")
def reset_user_password(
    user_id: int,
    request: Request,
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    """Restablece la contraseña de un usuario (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        return {"status": "error", "detail": "Usuario no encontrado."}
        
    user.password_hash = get_sha256_hash(password)
    try:
        db.add(user)
        db.commit()
        return {"status": "success", "message": "Contraseña restablecida con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.get("/admin/referencias/check-patient")
def check_patient_exists(doc: str = None, afil: str = None, db: Session = Depends(get_db)):
    """Verifica si un paciente ya existe en la base de datos local por documento o seguro."""
    patient = None
    if doc:
        patient = db.query(Patient).filter_by(numero_documento=doc.strip()).first()
    if not patient and afil:
        afil_clean = afil.strip().upper()
        patient = db.query(Patient).filter(
            Patient.numero_seguro.like(f"%{afil_clean}%")
        ).first()
    
    if patient:
        return {"exists": True, "hcl": patient.nro_historia_clinica}
    return {"exists": False}

@router.get("/admin/referencias", response_class=HTMLResponse)
def get_admin_referencias_view(request: Request, db: Session = Depends(get_db)):
    """Muestra la bandeja de hojas de referencia del padrón de REFCON."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    operator_id = request.session.get("user_id")
    operator = db.query(User).filter_by(id=operator_id).first()
    if not operator or not (operator.has_permission("aprobar_primera_atencion") or operator.has_permission("gestionar_historias")):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requieren permisos adecuados.")
        
    import json
    import os
    
    items = []
    filepath = "referencias_enriquecidas.json"
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                items = data.get("items", [])
        except Exception:
            items = []
            
    # Consultar estados locales de estas referencias en la BD
    ref_numbers = [item.get("nroreferencia") for item in items if item.get("nroreferencia")]
    local_refs = {}
    if ref_numbers:
        db_refs = db.query(Referencia).filter(Referencia.numero_referencia.in_(ref_numbers)).all()
        local_refs = {r.numero_referencia: r.estado for r in db_refs}
        
    # Enriquecer los items de la lista con su estado local
    for item in items:
        nro = item.get("nroreferencia")
        item["local_status"] = local_refs.get(nro, "PENDIENTE")
        
    return templates.TemplateResponse(
        "admin_referencias.html",
        {
            "request": request,
            "active_menu": "referencias",
            "items": items
        }
    )

@router.get("/admin/referencias/shifts/{service_id}")
def get_shifts_for_service(service_id: int, db: Session = Depends(get_db)):
    """Retorna turnos disponibles para una especialidad en formato JSON."""
    query = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.id_servicio == service_id,
        ProgramacionTurno.estado == "ACTIVO",
        ProgramacionTurno.fecha >= date.today(),
        ProgramacionTurno.cupos_disponibles > 0
    )
    shifts = query.order_by(ProgramacionTurno.fecha, ProgramacionTurno.hora_inicio).all()
    return [
        {
            "id": s.id,
            "fecha": s.fecha.strftime("%Y-%m-%d"),
            "turno": s.turno,
            "medico": (s.profesional.nombres + " " + s.profesional.apellido_paterno) if s.profesional else "Médico de Guardia",
            "hora_inicio": s.hora_inicio.strftime("%H:%M:%S"),
            "hora_fin": s.hora_fin.strftime("%H:%M:%S"),
            "cupos": s.cupos_disponibles
        }
        for s in shifts
    ]

@router.post("/admin/referencias/procesar")
def process_refcon_reference(
    request: Request,
    nroreferencia: str = Form(...),
    id_turno: str = Form(None),
    db: Session = Depends(get_db)
):
    """Procesa una referencia: registra/busca paciente SIS, aprueba la referencia y programa cita si se seleccionó."""
    operator_id = request.session.get("user_id")
    if not operator_id:
        raise HTTPException(status_code=401, detail="Sesión expirada.")
    operator = db.query(User).filter_by(id=operator_id).first()
    if not operator or not (operator.has_permission("aprobar_primera_atencion") or operator.has_permission("gestionar_historias")):
        raise HTTPException(status_code=403, detail="No cuenta con los permisos necesarios (aprobar_primera_atencion o gestionar_historias).")
        
    import json
    import os
    
    # 1. Encontrar la referencia en el JSON
    ref_item = None
    filepath = "referencias_enriquecidas.json"
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                for item in data.get("items", []):
                    if item.get("nroreferencia") == nroreferencia:
                        ref_item = item
                        break
        except Exception as e:
            return {"status": "error", "detail": f"Error al leer archivo JSON: {e}"}
            
    if not ref_item:
        return {"status": "error", "detail": "La referencia no se encuentra en el archivo REFCON."}
        
    # 2. Buscar o crear el paciente
    numdoc = ref_item.get("numdoc", "").strip()
    numafil = ref_item.get("numafil", "").strip()
    idtipodoc = ref_item.get("idtipodoc", "1").strip()
    
    # Validar si tiene SIS activo (DNI, CE o temporal E-...)
    is_temporal = numafil.upper().startswith("E-") or numafil.upper().startswith("E") or numdoc.upper().startswith("E-") or numdoc.upper().startswith("E")
    is_dni = idtipodoc == "1"
    is_ce = idtipodoc == "2"
    
    if not (is_dni or is_ce or is_temporal):
        return {"status": "error", "detail": "El paciente no tiene un seguro SIS activo válido (DNI, CE o Afiliación Temporal E-...)."}

    patient = db.query(Patient).filter_by(numero_documento=numdoc).first()
    if not patient and numafil:
        patient = db.query(Patient).filter_by(numero_seguro=numafil).first()
        
    if not patient:
        # Autocrear paciente
        nombres = ref_item.get("nombpac", "").strip().upper()
        ap_pat = ref_item.get("apelpatpac", "").strip().upper()
        ap_mat = ref_item.get("apelmatpac", "").strip().upper()
        
        # Parsear fecha de nacimiento
        fec_nac_str = ref_item.get("fechnacpac", "")
        try:
            fec_nac = datetime.strptime(fec_nac_str, "%d/%m/%Y").date()
        except ValueError:
            fec_nac = date(1990, 1, 1)
            
        sexo = ref_item.get("idsexo", "F").strip().upper()[:1]
        direccion = ref_item.get("direccion", "")
        
        # Determinar tipo de documento y correlativo si es temporal
        if is_temporal or idtipodoc == "5":
            id_tipo_doc = 5 # Sin Documento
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
            
            seg_val = numafil.upper() if numafil else numdoc.upper()
            if not seg_val.startswith("E-") and not seg_val.startswith("E"):
                seg_val = f"E-{seg_val}"
            elif seg_val.startswith("E") and not seg_val.startswith("E-"):
                seg_val = f"E-{seg_val[1:]}"
            numero_seguro = seg_val
        else:
            id_tipo_doc = int(idtipodoc)
            nr_doc = numdoc
            numero_seguro = numafil if numafil else f"SIS-{numdoc}"

        patient = Patient(
            nro_historia_clinica=f"H-{nr_doc}",
            id_tipo_documento=id_tipo_doc,
            numero_documento=nr_doc,
            nombres=nombres,
            apellido_paterno=ap_pat,
            apellido_materno=ap_mat,
            fecha_nacimiento=fec_nac,
            sexo=sexo,
            domicilio_actual=direccion,
            id_financiador=2, # S.I.S
            numero_seguro=numero_seguro
        )
        db.add(patient)
        db.flush()

    # 3. Registrar o actualizar la Referencia local
    reference = db.query(Referencia).filter_by(numero_referencia=nroreferencia).first()
    if not reference:
        cie10 = "Z00.0"
        diags = ref_item.get("diagnosticos", [])
        if diags and len(diags) > 0 and len(diags[0]) > 1:
            cie10 = diags[0][1]
            
        reference = Referencia(
            id_paciente=patient.id,
            numero_referencia=nroreferencia,
            codigo_ipress_origen=str(ref_item.get("codunico", "")),
            fecha_emision=datetime.strptime(ref_item.get("fechaini", ""), "%d/%m/%Y").date(),
            id_servicio_destino=ref_item.get("id_servicio_local"),
            diagnostico_cie10=cie10,
            estado="APROBADA",
            autorizado_por=operator.id,
            fecha_autorizacion=datetime.now()
        )
        db.add(reference)
        db.flush()
    else:
        reference.estado = "APROBADA"
        reference.autorizado_por = operator.id
        reference.fecha_autorizacion = datetime.now()
        db.add(reference)
        db.flush()
        
    # 4. Programar Cita si se especificó el turno
    booking_msg = ""
    if id_turno and id_turno.strip():
        turno_id = int(id_turno)
        turno = db.query(ProgramacionTurno).filter_by(id=turno_id).first()
        if not turno:
            db.rollback()
            return {"status": "error", "detail": "La agenda seleccionada no existe."}
            
        if turno.cupos_disponibles <= 0:
            db.rollback()
            return {"status": "error", "detail": "No hay cupos disponibles en el turno seleccionado."}
            
        cupo = turno.cupos_totales - turno.cupos_disponibles + 1
        
        cita_hora = datetime.combine(turno.fecha, turno.hora_inicio)
        appt = Appointment(
            id_paciente=patient.id,
            id_programacion=turno.id,
            fecha_hora=cita_hora,
            numero_cupo=cupo,
            id_financiador=2, # S.I.S
            id_referencia=reference.id,
            estado="RESERVADA",
            created_by=operator.id
        )
        
        turno.cupos_disponibles -= 1
        db.add(turno)
        db.add(appt)
        booking_msg = f" e ingresado en el turno del Dr(a). {turno.profesional.nombres if turno.profesional else ''}"

    try:
        db.commit()
        return {"status": "success", "message": f"Paciente y Referencia procesados con éxito{booking_msg}."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error en transacción: {e}"}

@router.post("/admin/referencias/cambiar-estado")
def change_reference_status(
    request: Request,
    nroreferencia: str = Form(...),
    nuevo_state: str = Form(...),
    db: Session = Depends(get_db)
):
    """Actualiza o inserta una referencia en estado CONTRAREFERIDA/ANULADA para bloquear reservas."""
    operator_id = request.session.get("user_id")
    if not operator_id:
        raise HTTPException(status_code=401, detail="Sesión expirada.")
    operator = db.query(User).filter_by(id=operator_id).first()
    if not operator or not (operator.has_permission("aprobar_primera_atencion") or operator.has_permission("gestionar_historias")):
        raise HTTPException(status_code=403, detail="Permisos insuficientes.")
        
    import json
    import os
    
    reference = db.query(Referencia).filter_by(numero_referencia=nroreferencia).first()
    if not reference:
        ref_item = None
        filepath = "referencias_enriquecidas.json"
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data.get("items", []):
                        if item.get("nroreferencia") == nroreferencia:
                            ref_item = item
                            break
            except Exception:
                pass
                
        if not ref_item:
            return {"status": "error", "detail": "La referencia no existe."}
            
        numdoc = ref_item.get("numdoc", "").strip()
        numafil = ref_item.get("numafil", "").strip()
        idtipodoc = ref_item.get("idtipodoc", "1").strip()
        
        patient = db.query(Patient).filter_by(numero_documento=numdoc).first()
        if not patient and numafil:
            patient = db.query(Patient).filter_by(numero_seguro=numafil).first()
            
        if not patient:
            nombres = ref_item.get("nombpac", "").strip().upper()
            ap_pat = ref_item.get("apelpatpac", "").strip().upper()
            ap_mat = ref_item.get("apelmatpac", "").strip().upper()
            fec_nac_str = ref_item.get("fechnacpac", "")
            try:
                fec_nac = datetime.strptime(fec_nac_str, "%d/%m/%Y").date()
            except ValueError:
                fec_nac = date(1990, 1, 1)
            sexo = ref_item.get("idsexo", "F").strip().upper()[:1]
            
            is_temporal = numafil.upper().startswith("E-") or numafil.upper().startswith("E") or numdoc.upper().startswith("E-") or numdoc.upper().startswith("E")
            if is_temporal or idtipodoc == "5":
                id_tipo_doc = 5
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
                seg_val = numafil.upper() if numafil else numdoc.upper()
                if not seg_val.startswith("E-") and not seg_val.startswith("E"):
                    seg_val = f"E-{seg_val}"
                elif seg_val.startswith("E") and not seg_val.startswith("E-"):
                    seg_val = f"E-{seg_val[1:]}"
                numero_seguro = seg_val
            else:
                id_tipo_doc = int(idtipodoc)
                nr_doc = numdoc
                numero_seguro = numafil if numafil else f"SIS-{numdoc}"
                
            patient = Patient(
                nro_historia_clinica=f"H-{nr_doc}",
                id_tipo_documento=id_tipo_doc,
                numero_documento=nr_doc,
                nombres=nombres,
                apellido_paterno=ap_pat,
                apellido_materno=ap_mat,
                fecha_nacimiento=fec_nac,
                sexo=sexo,
                id_financiador=2,
                numero_seguro=numero_seguro
            )
            db.add(patient)
            db.flush()
            
        cie10 = ref_item.get("diagnosticos", [])[0][1] if ref_item.get("diagnosticos") else "Z00.0"
        reference = Referencia(
            id_paciente=patient.id,
            numero_referencia=nroreferencia,
            codigo_ipress_origen=str(ref_item.get("codunico", "")),
            fecha_emision=datetime.strptime(ref_item.get("fechaini", ""), "%d/%m/%Y").date(),
            id_servicio_destino=ref_item.get("id_servicio_local"),
            diagnostico_cie10=cie10,
            estado=nuevo_state,
            autorizado_por=operator.id,
            fecha_autorizacion=datetime.now()
        )
    else:
        reference.estado = nuevo_state
        reference.autorizado_por = operator.id
        reference.fecha_autorizacion = datetime.now()
        
    try:
        db.add(reference)
        db.commit()
        return {"status": "success", "message": f"Referencia cambiada a estado {nuevo_state}."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.post("/admin/roles/create")
async def create_role(
    request: Request,
    db: Session = Depends(get_db)
):
    """Crea un nuevo rol en el sistema (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    form_data = await request.form()
    name = form_data.get("name", "").strip().upper()
    description = form_data.get("description", "").strip()
    permissions = form_data.getlist("permissions")
    
    if not name:
        return {"status": "error", "detail": "El nombre del rol es obligatorio."}
        
    existing = db.query(Role).filter_by(name=name).first()
    if existing:
        return {"status": "error", "detail": f"El rol {name} ya existe."}
        
    permissions_str = ",".join(permissions)
    role = Role(
        name=name,
        description=description,
        permissions=permissions_str
    )
    try:
        db.add(role)
        db.commit()
        return {"status": "success", "message": f"Rol {name} creado con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.post("/admin/roles/{role_id}/update")
async def update_role(
    role_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """Actualiza la descripción y permisos de un rol (exclusivo para ADMIN)."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if request.session.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    role = db.query(Role).filter_by(id=role_id).first()
    if not role:
        return {"status": "error", "detail": "Rol no encontrado."}
        
    form_data = await request.form()
    description = form_data.get("description", "").strip()
    permissions = form_data.getlist("permissions")
    
    role.description = description
    role.permissions = ",".join(permissions)
    
    try:
        db.add(role)
        db.commit()
        return {"status": "success", "message": f"Rol {role.name} actualizado con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}
