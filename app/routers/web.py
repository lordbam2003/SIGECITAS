import hashlib
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Form, Query
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from datetime import datetime, date, timedelta
from app.database import get_db
from app.models.patient import Patient, Financiador
from app.models.appointment import Service, ProgramacionTurno, Referencia, AutorizacionConvenio, Appointment
from app.models.tracking import MovimientoHistoria, ColaImpresion
from app.models.user import User, Role
from app.models.professional import Professional, ProfessionalAssignmentLog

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
    
    perms = request.session.get("permissions", [])
    if "registrar_citas" not in perms and "aprobar_referencias" not in perms:
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'registrar_citas' o 'aprobar_referencias'.")
        
    user_id = request.session.get("user_id")
    user = db.query(User).filter_by(id=user_id).first()
    is_admin = any(role.name == "ADMIN" for role in user.roles) if user else False
    if user and user.servicios and not is_admin:
        servicios = [s for s in user.servicios if s.activo]
        servicios.sort(key=lambda x: x.nombre)
    else:
        servicios = db.query(Service).filter_by(activo=True).order_by(Service.nombre).all()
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
    if "aprobar_referencias" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'aprobar_referencias'.")
        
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
    if "registrar_citas" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'registrar_citas'.")
        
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
    if "registrar_citas" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'registrar_citas'.")
        
    user_id = request.session.get("user_id")
    user = db.query(User).filter_by(id=user_id).first()
    is_admin = any(role.name == "ADMIN" for role in user.roles) if user else False
    if user and user.servicios and not is_admin:
        servicios = [s for s in user.servicios if s.activo]
        servicios.sort(key=lambda x: x.nombre)
    else:
        servicios = db.query(Service).filter_by(activo=True).order_by(Service.nombre).all()
    financiadores = db.query(Financiador).order_by(Financiador.descripcion).all()
    today_str = date.today().strftime("%Y-%m-%d")
    return templates.TemplateResponse(
        "booking.html",
        {
            "request": request,
            "active_menu": "booking",
            "servicios": servicios,
            "financiadores": financiadores,
            "today_date": today_str
        }
    )

@router.get("/archive", response_class=HTMLResponse)
def get_archive_view(request: Request, db: Session = Depends(get_db)):
    """Renderiza la vista del área de Archivo clínico."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
        
    perms = request.session.get("permissions", [])
    if "ver_citas" not in perms and "gestionar_archivo_prestamos" not in perms:
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'ver_citas' o 'gestionar_archivo_prestamos'.")
        
    return templates.TemplateResponse(
        "archive.html",
        {
            "request": request,
            "active_menu": "archive"
        }
    )

@router.get("/admin/financiadores", response_class=HTMLResponse)
def get_admin_financiadores_view(request: Request, db: Session = Depends(get_db)):
    """Muestra el panel de administración de financiadores."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    if "gestionar_configuracion" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_configuracion'.")
    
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
    """Muestra el panel de administración de usuarios y roles."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    if "gestionar_usuarios_sistema" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_usuarios_sistema'.")
    
    users = db.query(User).order_by(User.id).all()
    roles = db.query(Role).order_by(Role.id).all()
    servicios = db.query(Service).filter_by(activo=True).order_by(Service.nombre).all()
    return templates.TemplateResponse(
        "admin_users.html",
        {
            "request": request,
            "active_menu": "users",
            "users": users,
            "roles": roles,
            "servicios": servicios
        }
    )

@router.post("/admin/users/create")
def create_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    email: str = Form(None),
    role_name: str = Form(...),
    service_ids: str = Form(""),
    db: Session = Depends(get_db)
):
    """Crea un nuevo usuario en el sistema."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if "gestionar_usuarios_sistema" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_usuarios_sistema'.")
        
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

    # Asociar especialidades si se especificaron
    if service_ids.strip():
        try:
            ids = [int(x.strip()) for x in service_ids.split(",") if x.strip()]
            for s_id in ids:
                srv = db.query(Service).filter_by(id=s_id).first()
                if srv:
                    user.servicios.append(srv)
        except Exception as e:
            print(f"Error asociando servicios a usuario: {e}")
            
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
    service_ids: str = Form(""),
    db: Session = Depends(get_db)
):
    """Actualiza los datos de un usuario existente."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if "gestionar_usuarios_sistema" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_usuarios_sistema'.")
        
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

    # Sincronizar especialidades permitidas
    user.servicios.clear()
    if service_ids.strip():
        try:
            ids = [int(x.strip()) for x in service_ids.split(",") if x.strip()]
            for s_id in ids:
                srv = db.query(Service).filter_by(id=s_id).first()
                if srv:
                    user.servicios.append(srv)
        except Exception as e:
            print(f"Error actualizando servicios de usuario: {e}")
            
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
    """Restablece la contraseña de un usuario."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
    if "gestionar_usuarios_sistema" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_usuarios_sistema'.")
        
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
    if not operator or not operator.has_permission("aprobar_referencias"):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'aprobar_referencias'.")
        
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
    ref_appts = {}
    if ref_numbers:
        db_refs = db.query(Referencia).filter(Referencia.numero_referencia.in_(ref_numbers)).all()
        local_refs = {r.numero_referencia: r.estado for r in db_refs}
        
        # Cargar citas asociadas con estas referencias
        ref_ids = [r.id for r in db_refs]
        if ref_ids:
            appointments = db.query(Appointment).options(
                joinedload(Appointment.programacion).joinedload(ProgramacionTurno.servicio),
                joinedload(Appointment.programacion).joinedload(ProgramacionTurno.profesional)
            ).filter(Appointment.id_referencia.in_(ref_ids)).all()
            
            # Mapear número de referencia a la cita
            ref_id_to_num = {r.id: r.numero_referencia for r in db_refs}
            for appt in appointments:
                nro_ref = ref_id_to_num.get(appt.id_referencia)
                if nro_ref:
                    ref_appts[nro_ref] = appt
        
    # Enriquecer los items de la lista con su estado local y datos de cita
    for item in items:
        nro = item.get("nroreferencia")
        item["local_status"] = local_refs.get(nro, "PENDIENTE")
        
        appt = ref_appts.get(nro)
        if appt:
            item["appointment_info"] = {
                "servicio": appt.programacion.servicio.nombre,
                "profesional": f"{appt.programacion.profesional.nombres} {appt.programacion.profesional.apellido_paterno}" if appt.programacion.profesional else "Médico de Guardia",
                "fecha": appt.programacion.fecha.strftime("%Y-%m-%d"),
                "hora": appt.programacion.hora_inicio.strftime("%H:%M"),
                "cupo": appt.numero_cupo
            }
        else:
            item["appointment_info"] = None
        
    # Extraer especialidades únicas del catálogo de referencias
    unique_specialties = sorted(list(set(item.get("especialidad_procesada", "").strip() for item in items if item.get("especialidad_procesada"))))
        
    return templates.TemplateResponse(
        "admin_referencias.html",
        {
            "request": request,
            "active_menu": "referencias",
            "items": items,
            "unique_specialties": unique_specialties
        }
    )

@router.get("/admin/referencias/match-service")
def match_local_service(name: str, id_local: str = None, db: Session = Depends(get_db)):
    """Busca una coincidencia con el servicio existente en la base de datos local."""
    # 1. Intentar por ID
    if id_local and id_local.strip() and id_local.isdigit():
        srv = db.query(Service).filter_by(id=int(id_local), activo=True).first()
        if srv:
            return {"matched": True, "id": srv.id, "nombre": srv.nombre}
            
    # 2. Intentar coincidencia exacta de nombre (limpiando prefijos)
    clean_name = name.strip().upper()
    for prefix in ["CONSULTA EXTERNA -", "TELEMEDICINA -"]:
        if clean_name.startswith(prefix):
            clean_name = clean_name.replace(prefix, "").strip()
            
    srv = db.query(Service).filter(Service.nombre == clean_name, Service.activo == True).first()
    if srv:
        return {"matched": True, "id": srv.id, "nombre": srv.nombre}
        
    # 3. Intentar coincidencia difusa (like)
    srv = db.query(Service).filter(Service.nombre.like(f"%{clean_name}%"), Service.activo == True).first()
    if srv:
        return {"matched": True, "id": srv.id, "nombre": srv.nombre}
        
    return {"matched": False}

@router.get("/admin/referencias/programmed-specialties")
def get_programmed_specialties(db: Session = Depends(get_db)):
    """Retorna las especialidades locales activas que tienen turnos programados desde la fecha actual."""
    query = db.query(Service).join(ProgramacionTurno).filter(
        ProgramacionTurno.estado == "ACTIVO",
        ProgramacionTurno.fecha >= date.today(),
        ProgramacionTurno.cupos_disponibles > 0,
        Service.activo == True
    ).distinct()
    services = query.order_by(Service.nombre).all()
    return [{"id": s.id, "nombre": s.nombre, "codigo_ups": s.codigo_ups} for s in services]

@router.get("/admin/referencias/shifts/{service_id}")
def get_shifts_for_service(service_id: int, db: Session = Depends(get_db)):
    """Retorna turnos disponibles para una especialidad activa en formato JSON."""
    query = db.query(ProgramacionTurno).join(Service).filter(
        ProgramacionTurno.id_servicio == service_id,
        Service.id == service_id,
        Service.activo == True,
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
    id_servicio_local: int = Form(None),
    db: Session = Depends(get_db)
):
    """Procesa una referencia: registra/busca paciente SIS, aprueba la referencia y programa cita si se seleccionó."""
    operator_id = request.session.get("user_id")
    if not operator_id:
        raise HTTPException(status_code=401, detail="Sesión expirada.")
    operator = db.query(User).filter_by(id=operator_id).first()
    if not operator or not operator.has_permission("aprobar_referencias"):
        raise HTTPException(status_code=403, detail="No cuenta con el permiso 'aprobar_referencias'.")
        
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
            id_servicio_destino=id_servicio_local if id_servicio_local else ref_item.get("id_servicio_local"),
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
            created_by=operator.id,
            updated_by=operator.id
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

    try:
        db.add(role)
        db.commit()
        return {"status": "success", "message": f"Rol {role.name} actualizado con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.get("/admin/asignaciones", response_class=HTMLResponse)
def get_admin_asignaciones_view(request: Request, db: Session = Depends(get_db)):
    """Muestra el panel de control de asignaciones médicas y catálogo de especialidades."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_personal_servicios'.")
        
    professionals = db.query(Professional).options(joinedload(Professional.profesion), joinedload(Professional.servicios)).order_by(Professional.apellido_paterno).all()
    all_services = db.query(Service).order_by(Service.nombre).all()
    active_services = db.query(Service).filter_by(activo=True).order_by(Service.nombre).all()
    
    return templates.TemplateResponse(
        "admin_asignaciones.html",
        {
            "request": request,
            "active_menu": "asignaciones",
            "professionals": professionals,
            "all_services": all_services,
            "active_services": active_services
        }
    )

@router.get("/admin/asignaciones/logs")
def get_assignment_logs(request: Request, db: Session = Depends(get_db)):
    """Retorna los logs de auditoría de asignaciones en formato JSON."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="No autorizado.")
    if "gestionar_usuarios" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    logs = db.query(ProfessionalAssignmentLog).options(
        joinedload(ProfessionalAssignmentLog.profesional),
        joinedload(ProfessionalAssignmentLog.servicio),
        joinedload(ProfessionalAssignmentLog.usuario)
    ).order_by(ProfessionalAssignmentLog.fecha_registro.desc()).limit(50).all()
    return [
        {
            "id": log.id,
            "profesional": log.profesional.full_name if log.profesional else "Desconocido",
            "servicio": log.servicio.nombre if log.servicio else "Desconocido",
            "accion": log.accion,
            "fecha": log.fecha_registro.strftime("%Y-%m-%d %H:%M:%S"),
            "usuario": log.usuario.username if log.usuario else "Sistema",
            "observaciones": log.observaciones
        }
        for log in logs
    ]

@router.post("/admin/servicios/save")
async def save_service_crud(request: Request, db: Session = Depends(get_db)):
    """Crea o edita una especialidad/servicio en el catálogo."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión no iniciada."}
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    form_data = await request.form()
    srv_id_str = form_data.get("id", "").strip()
    codigo_ups = form_data.get("codigo_ups", "").strip().upper()
    nombre = form_data.get("nombre", "").strip().upper()
    req_ref = form_data.get("requiere_referencia") == "true"
    aut_prim = form_data.get("autorizacion_primera_atencion") == "true"
    
    sexo = form_data.get("sexo_permitido", "").strip().upper()
    sexo_permitido = sexo if sexo in ["M", "F"] else None
    
    edad_min = form_data.get("edad_minima", "").strip()
    edad_minima = int(edad_min) if edad_min.isdigit() else None
    
    edad_max = form_data.get("edad_maxima", "").strip()
    edad_maxima = int(edad_max) if edad_max.isdigit() else None
    
    activo = form_data.get("activo") == "true"
    exonerable = form_data.get("exonerable", "NO").strip().upper()
    if exonerable not in ["SI", "NO"]:
        exonerable = "NO"
    
    if not codigo_ups or not nombre:
        return {"status": "error", "detail": "Código UPS y Nombre de Servicio son obligatorios."}
        
    if srv_id_str:
        # Modo Edición
        srv_id = int(srv_id_str)
        srv = db.query(Service).filter_by(id=srv_id).first()
        if not srv:
            return {"status": "error", "detail": "Servicio no encontrado."}
            
        # Si se está desactivando, verificar que no tenga turnos activos vigentes
        if not activo and srv.activo:
            clash_turnos = db.query(ProgramacionTurno).filter(
                ProgramacionTurno.id_servicio == srv_id,
                ProgramacionTurno.estado == "ACTIVO",
                ProgramacionTurno.fecha >= date.today()
            ).all()
            if clash_turnos:
                dates = ", ".join(list(set([t.fecha.strftime("%Y-%m-%d") for t in clash_turnos])))
                return {
                    "status": "error", 
                    "detail": f"No se puede desactivar la especialidad porque tiene programaciones médicas activas en las fechas: {dates}."
                }
                
        srv.codigo_ups = codigo_ups
        srv.nombre = nombre
        srv.requiere_referencia = req_ref
        srv.autorizacion_primera_atencion = aut_prim
        srv.sexo_permitido = sexo_permitido
        srv.edad_minima = edad_minima
        srv.edad_maxima = edad_maxima
        srv.activo = activo
        srv.exonerable = exonerable
    else:
        # Modo Creación
        exist = db.query(Service).filter_by(codigo_ups=codigo_ups).first()
        if exist:
            return {"status": "error", "detail": f"El código UPS {codigo_ups} ya está registrado."}
            
        srv = Service(
            codigo_ups=codigo_ups,
            nombre=nombre,
            requiere_referencia=req_ref,
            autorizacion_primera_atencion=aut_prim,
            sexo_permitido=sexo_permitido,
            edad_minima=edad_minima,
            edad_maxima=edad_maxima,
            activo=activo,
            exonerable=exonerable
        )
        db.add(srv)
        
    try:
        db.commit()
        return {"status": "success", "message": "Especialidad guardada con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {str(e)}"}

@router.post("/admin/servicios/{service_id}/delete")
def delete_service_crud(service_id: int, request: Request, db: Session = Depends(get_db)):
    """Elimina físicamente un servicio del catálogo si no tiene dependencias."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión no iniciada."}
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    srv = db.query(Service).filter_by(id=service_id).first()
    if not srv:
        return {"status": "error", "detail": "Servicio no encontrado."}
        
    # Validar dependencias: Programaciones de turno activas futuras
    clash_turnos = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.id_servicio == service_id,
        ProgramacionTurno.estado == "ACTIVO",
        ProgramacionTurno.fecha >= date.today()
    ).all()
    if clash_turnos:
        return {"status": "error", "detail": "No se puede eliminar la especialidad porque tiene programaciones médicas activas vigentes."}
        
    # Validar dependencias: Citas vigentes reservadas o atendidas
    clash_appts = db.query(Appointment).join(ProgramacionTurno).filter(
        ProgramacionTurno.id_servicio == service_id,
        Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
    ).all()
    if clash_appts:
        return {"status": "error", "detail": "No se puede eliminar la especialidad porque tiene citas médicas activas asociadas."}
        
    try:
        # Remover relaciones profesionales-servicio intermedias primero
        srv.profesionales.clear()
        db.delete(srv)
        db.commit()
        return {"status": "success", "message": "Especialidad eliminada con éxito del catálogo."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error al eliminar: {str(e)}"}

@router.post("/admin/asignaciones/save")
async def save_professional_assignments(request: Request, db: Session = Depends(get_db)):
    """Sincroniza la asignación de especialidades de un profesional médico."""
    operator_id = request.session.get("user_id")
    if not operator_id:
        return {"status": "error", "detail": "Sesión expirada."}
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    form_data = await request.form()
    prof_id_str = form_data.get("id_profesional")
    if not prof_id_str:
        return {"status": "error", "detail": "ID de profesional no especificado."}
        
    prof_id = int(prof_id_str)
    prof = db.query(Professional).filter_by(id=prof_id).first()
    if not prof:
        return {"status": "error", "detail": "Profesional no encontrado."}
        
    service_ids = form_data.getlist("service_ids")
    new_ids = []
    for s_id in service_ids:
        if s_id.strip().isdigit():
            new_ids.append(int(s_id.strip()))
            
    current_ids = [s.id for s in prof.servicios]
    removed_ids = set(current_ids) - set(new_ids)
    added_ids = set(new_ids) - set(current_ids)
    
    # VALIDACIÓN: Para cada servicio removido, verificar que el profesional no tenga turnos activos vigentes
    for srv_id in removed_ids:
        clash = db.query(ProgramacionTurno).filter(
            ProgramacionTurno.id_profesional == prof_id,
            ProgramacionTurno.id_servicio == srv_id,
            ProgramacionTurno.estado == "ACTIVO",
            ProgramacionTurno.fecha >= date.today()
        ).all()
        if clash:
            srv_name = db.query(Service).filter_by(id=srv_id).first().nombre
            dates = ", ".join(list(set([t.fecha.strftime("%Y-%m-%d") for t in clash])))
            return {
                "status": "error",
                "detail": f"No se puede remover al profesional del servicio {srv_name} porque cuenta con programaciones médicas activas futuras en las fechas: {dates}."
            }
            
    # Realizar Cambios e Inserciones de Auditoría
    # 1. Procesar desasignaciones
    for srv_id in removed_ids:
        srv = db.query(Service).filter_by(id=srv_id).first()
        if srv in prof.servicios:
            prof.servicios.remove(srv)
            log = ProfessionalAssignmentLog(
                id_profesional=prof_id,
                id_servicio=srv_id,
                accion="DESASIGNAR",
                registrado_por=operator_id,
                observaciones="Desasociación manual desde el panel de asignaciones."
            )
            db.add(log)
            
    # 2. Procesar nuevas asignaciones
    for srv_id in added_ids:
        srv = db.query(Service).filter_by(id=srv_id).first()
        if srv and srv not in prof.servicios:
            prof.servicios.append(srv)
            log = ProfessionalAssignmentLog(
                id_profesional=prof_id,
                id_servicio=srv_id,
                accion="ASIGNAR",
                registrado_por=operator_id,
                observaciones="Asignación manual desde el panel de asignaciones."
            )
            db.add(log)
            
    try:
        db.add(prof)
        db.commit()
        return {"status": "success", "message": f"Asignaciones del profesional {prof.full_name} guardadas y auditadas correctamente."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error al procesar asignaciones: {str(e)}"}

@router.post("/admin/servicios/{service_id}/toggle")
async def toggle_service_status_route(
    service_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """Habilita o deshabilita rápidamente una especialidad del catálogo."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="No autorizado.")
    if "gestionar_usuarios" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    form_data = await request.form()
    activo = form_data.get("activo") == "true"
    
    srv = db.query(Service).filter_by(id=service_id).first()
    if not srv:
        return {"status": "error", "detail": "Especialidad no encontrada."}
        
    # Si se desactiva, verificar que no tenga turnos activos vigentes
    if not activo and srv.activo:
        clash_turnos = db.query(ProgramacionTurno).filter(
            ProgramacionTurno.id_servicio == service_id,
            ProgramacionTurno.estado == "ACTIVO",
            ProgramacionTurno.fecha >= date.today()
        ).all()
        if clash_turnos:
            dates = ", ".join(list(set([t.fecha.strftime("%Y-%m-%d") for t in clash_turnos])))
            return {
                "status": "error", 
                "detail": f"No se puede desactivar la especialidad porque tiene programaciones médicas activas en las fechas: {dates}."
            }
            
    srv.activo = activo
    try:
        db.add(srv)
        db.commit()
        state_str = "habilitada" if activo else "deshabilitada"
        return {"status": "success", "message": f"Especialidad {srv.nombre} {state_str} con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {str(e)}"}

@router.post("/admin/servicios/{service_id}/toggle-field")
async def toggle_service_field(
    service_id: int,
    request: Request,
    field: str = Form(...),
    value: str = Form(...),
    db: Session = Depends(get_db)
):
    """Permite alternar campos lógicos del servicio (requiere_referencia, exonerable) desde la tabla."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="No autorizado.")
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    srv = db.query(Service).filter_by(id=service_id).first()
    if not srv:
        return {"status": "error", "detail": "Especialidad no encontrada."}
        
    if field == "requiere_referencia":
        srv.requiere_referencia = (value == "true")
    elif field == "exonerable":
        srv.exonerable = "SI" if value == "true" else "NO"
    else:
        return {"status": "error", "detail": "Campo no permitido."}
        
    try:
        db.commit()
        field_label = "Requiere Referencia" if field == "requiere_referencia" else "Exonerable"
        val_label = "habilitado" if value == "true" else "deshabilitado"
        return {"status": "success", "message": f"{field_label} de la especialidad {srv.nombre} fue {val_label} con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {str(e)}"}


@router.get("/admin/turnos", response_class=HTMLResponse)
def get_admin_turnos_view(request: Request, db: Session = Depends(get_db)):
    """Muestra el panel de control de programaciones de turnos médicos."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    if "gestionar_agenda_turnos" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_agenda_turnos'.")
        
    start_date_str = request.query_params.get("start_date")
    end_date_str = request.query_params.get("end_date")
    service_id_str = request.query_params.get("service_id")
    prof_id_str = request.query_params.get("prof_id")
    
    # Rango por defecto: mes en curso
    import calendar
    today = date.today()
    first_day = today.replace(day=1)
    last_day_num = calendar.monthrange(today.year, today.month)[1]
    last_day = today.replace(day=last_day_num)
    
    start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date() if start_date_str else first_day
    end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date() if end_date_str else last_day
    
    query = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.fecha >= start_date,
        ProgramacionTurno.fecha <= end_date
    )
    
    user_id = request.session.get("user_id")
    user = db.query(User).filter_by(id=user_id).first()
    is_admin = any(role.name == "ADMIN" for role in user.roles) if user else False
    
    if user and user.servicios and not is_admin:
        allowed_service_ids = [s.id for s in user.servicios if s.activo]
        if service_id_str and service_id_str.isdigit():
            s_id = int(service_id_str)
            if s_id in allowed_service_ids:
                query = query.filter(ProgramacionTurno.id_servicio == s_id)
            else:
                query = query.filter(ProgramacionTurno.id_servicio.in_(allowed_service_ids))
        else:
            query = query.filter(ProgramacionTurno.id_servicio.in_(allowed_service_ids))
        active_services = [s for s in user.servicios if s.activo]
        active_services.sort(key=lambda x: x.nombre)
    else:
        if service_id_str and service_id_str.isdigit():
            query = query.filter(ProgramacionTurno.id_servicio == int(service_id_str))
        active_services = db.query(Service).filter_by(activo=True).order_by(Service.nombre).all()
        
    if prof_id_str and prof_id_str.isdigit():
        query = query.filter(ProgramacionTurno.id_profesional == int(prof_id_str))
        
    turnos = query.order_by(ProgramacionTurno.fecha.desc(), ProgramacionTurno.hora_inicio.asc()).all()
    active_professionals = db.query(Professional).filter_by(activo=True).order_by(Professional.apellido_paterno).all()
    
    return templates.TemplateResponse(
        "admin_turnos.html",
        {
            "request": request,
            "active_menu": "turnos",
            "turnos": turnos,
            "active_services": active_services,
            "active_professionals": active_professionals,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "service_id": service_id_str or "",
            "prof_id": prof_id_str or ""
        }
    )

@router.get("/admin/turnos/prof-by-service/{service_id}")
def get_prof_by_service(service_id: int, request: Request, db: Session = Depends(get_db)):
    """Retorna los médicos habilitados asignados a una especialidad."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="No autorizado.")
        
    srv = db.query(Service).filter_by(id=service_id).first()
    if not srv:
        return []
        
    # Filtrar solo profesionales activos
    profs = [p for p in srv.profesionales if p.activo]
    return [{"id": p.id, "name": p.full_name} for p in profs]

@router.post("/admin/turnos/save")
async def save_turno(request: Request, db: Session = Depends(get_db)):
    """Crea o actualiza una programación de turno médico con validaciones."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión expirada."}
    if "gestionar_agenda_turnos" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    form_data = await request.form()
    prog_id_str = form_data.get("id", "").strip()
    service_id = int(form_data.get("id_servicio"))
    prof_id = int(form_data.get("id_profesional"))
    fecha_str = form_data.get("fecha")
    turno = form_data.get("turno").upper() # MAÑANA, TARDE, NOCHE
    hora_ini_str = form_data.get("hora_inicio")
    hora_fin_str = form_data.get("hora_fin")
    cupos = int(form_data.get("cupos_totales"))
    intervalo = int(form_data.get("intervalo_minutos"))
    
    # 0.5 Validar cupos mínimos del sistema
    from app.models.tracking import SystemConfig
    cfg_min = db.query(SystemConfig).filter_by(clave="MIN_CUPOS_TURNO").first()
    min_cupos = int(cfg_min.valor.strip()) if cfg_min else 16
    if cupos < min_cupos:
        return {"status": "error", "detail": f"El número de cupos totales ({cupos}) no puede ser menor al mínimo configurado en el sistema ({min_cupos} cupos)."}
    
    fecha = datetime.strptime(fecha_str, "%Y-%m-%d").date()
    hora_inicio = datetime.strptime(hora_ini_str, "%H:%M").time()
    hora_fin = datetime.strptime(hora_fin_str, "%H:%M").time()
    
    # 1. Validar que el servicio y profesional estén activos
    srv = db.query(Service).filter_by(id=service_id, activo=True).first()
    if not srv:
        return {"status": "error", "detail": "La especialidad seleccionada no existe o está inactiva."}
        
    prof = db.query(Professional).filter_by(id=prof_id, activo=True).first()
    if not prof:
        return {"status": "error", "detail": "El profesional seleccionado no existe o está de baja."}
        
    # 2. Validar que el profesional esté asignado al servicio
    if srv not in prof.servicios:
        return {"status": "error", "detail": f"El profesional {prof.full_name} no está asignado a la especialidad {srv.nombre}."}
        
    # 3. VALIDACIÓN DE TRASLAPE/SIMULTANEIDAD
    # Un profesional no puede estar programado simultáneamente el mismo día en el mismo turno
    query_clash = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.id_profesional == prof_id,
        ProgramacionTurno.fecha == fecha,
        ProgramacionTurno.turno == turno,
        ProgramacionTurno.estado == "ACTIVO"
    )
    
    if prog_id_str:
        prog_id = int(prog_id_str)
        query_clash = query_clash.filter(ProgramacionTurno.id != prog_id)
        
    clash = query_clash.first()
    if clash:
        return {
            "status": "error",
            "detail": f"El profesional {prof.full_name} ya cuenta con una programación médica activa el día {fecha} en el turno {turno} (Especialidad: {clash.servicio.nombre})."
        }
        
    if prog_id_str:
        # Modo Edición
        prog_id = int(prog_id_str)
        prog = db.query(ProgramacionTurno).filter_by(id=prog_id).first()
        if not prog:
            return {"status": "error", "detail": "Programación de turno no encontrada."}
            
        # Validar cupos mínimos respecto a citas ya agendadas
        booked_count = db.query(Appointment).filter(
            Appointment.id_programacion == prog_id,
            Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
        ).count()
        
        if cupos < booked_count:
            return {
                "status": "error",
                "detail": f"No se puede reducir el cupo por debajo de las citas médicas ya reservadas ({booked_count} citas)."
            }
            
        prog.id_servicio = service_id
        prog.id_profesional = prof_id
        prog.fecha = fecha
        prog.turno = turno
        prog.hora_inicio = hora_inicio
        prog.hora_fin = hora_fin
        prog.cupos_totales = cupos
        prog.cupos_disponibles = cupos - booked_count
        prog.intervalo_minutos = intervalo
        
        try:
            db.add(prog)
            db.commit()
            return {"status": "success", "message": "Programación de turno actualizada correctamente."}
        except Exception as e:
            db.rollback()
            return {"status": "error", "detail": f"Error: {str(e)}"}
    else:
        # Modo Creación
        new_turno = ProgramacionTurno(
            id_profesional=prof_id,
            id_servicio=service_id,
            fecha=fecha,
            hora_inicio=hora_inicio,
            hora_fin=hora_fin,
            cupos_totales=cupos,
            cupos_disponibles=cupos,
            intervalo_minutos=intervalo,
            estado="ACTIVO",
            turno=turno
        )
        try:
            db.add(new_turno)
            db.commit()
            return {"status": "success", "message": "Programación de turno registrada correctamente."}
        except Exception as e:
            db.rollback()
            return {"status": "error", "detail": f"Error: {str(e)}"}

@router.post("/admin/turnos/{turno_id}/toggle")
def toggle_turno(turno_id: int, request: Request, db: Session = Depends(get_db)):
    """Suspende o activa una programación médica de turno."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión expirada."}
    if "gestionar_agenda_turnos" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    prog = db.query(ProgramacionTurno).filter_by(id=turno_id).first()
    if not prog:
        return {"status": "error", "detail": "Turno no encontrado."}
        
    if prog.estado == "ACTIVO":
        prog.estado = "SUSPENDIDO"
    else:
        # Si se va a activar, validar que no cause traslapes de simultaneidad
        clash = db.query(ProgramacionTurno).filter(
            ProgramacionTurno.id_profesional == prog.id_profesional,
            ProgramacionTurno.fecha == prog.fecha,
            ProgramacionTurno.turno == prog.turno,
            ProgramacionTurno.estado == "ACTIVO"
        ).first()
        if clash:
            return {
                "status": "error",
                "detail": f"No se puede activar. El profesional ya tiene un turno activo para este día y horario (Servicio: {clash.servicio.nombre})."
            }
        prog.estado = "ACTIVO"
        
    try:
        db.add(prog)
        db.commit()
        state_str = "activo" if prog.estado == "ACTIVO" else "suspendido"
        return {"status": "success", "message": f"El turno ha sido {state_str} con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {str(e)}"}

@router.post("/admin/turnos/save-batch")
async def save_batch_turnos(request: Request, db: Session = Depends(get_db)):
    """Crea agendas médicas masivas/mensuales para un rango de fechas y días de semana."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión expirada."}
    if "gestionar_agenda_turnos" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    form_data = await request.form()
    service_id = int(form_data.get("id_servicio"))
    prof_id = int(form_data.get("id_profesional"))
    start_date_str = form_data.get("start_date")
    end_date_str = form_data.get("end_date")
    days_str = form_data.get("days_of_week", "") # "0,1,2,3,4"
    turno = form_data.get("turno").upper() # MAÑANA, TARDE, NOCHE
    hora_ini_str = form_data.get("hora_inicio")
    hora_fin_str = form_data.get("hora_fin")
    cupos = int(form_data.get("cupos_totales"))
    intervalo = int(form_data.get("intervalo_minutos"))
    skip_conflicts = form_data.get("skip_conflicts", "true").lower() == "true"
    
    # 0. Validar cupos mínimos
    from app.models.tracking import SystemConfig
    cfg_min = db.query(SystemConfig).filter_by(clave="MIN_CUPOS_TURNO").first()
    min_cupos = int(cfg_min.valor.strip()) if cfg_min else 16
    if cupos < min_cupos:
        return {"status": "error", "detail": f"El número de cupos totales ({cupos}) no puede ser menor al mínimo configurado ({min_cupos})."}
        
    start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    if start_date > end_date:
        return {"status": "error", "detail": "La fecha de inicio debe ser anterior o igual a la fecha fin."}
        
    hora_inicio = datetime.strptime(hora_ini_str, "%H:%M").time()
    hora_fin = datetime.strptime(hora_fin_str, "%H:%M").time()
    
    selected_days = [int(d.strip()) for d in days_str.split(",") if d.strip().isdigit()]
    if not selected_days:
        return {"status": "error", "detail": "Debe seleccionar al menos un día de la semana."}
        
    srv = db.query(Service).filter_by(id=service_id, activo=True).first()
    if not srv:
        return {"status": "error", "detail": "La especialidad seleccionada no existe o está inactiva."}
        
    prof = db.query(Professional).filter_by(id=prof_id, activo=True).first()
    if not prof:
        return {"status": "error", "detail": "El profesional seleccionado no existe o está de baja."}
        
    if srv not in prof.servicios:
        return {"status": "error", "detail": f"El profesional {prof.full_name} no está asignado a la especialidad {srv.nombre}."}
        
    created_turnos = []
    skipped_details = []
    curr_date = start_date
    
    while curr_date <= end_date:
        if curr_date.weekday() in selected_days:
            clash = db.query(ProgramacionTurno).filter(
                ProgramacionTurno.id_profesional == prof_id,
                ProgramacionTurno.fecha == curr_date,
                ProgramacionTurno.turno == turno,
                ProgramacionTurno.estado == "ACTIVO"
            ).first()
            
            if clash:
                reason = f"El día {curr_date.strftime('%Y-%m-%d')} ya tiene turno activo en {clash.servicio.nombre}."
                if skip_conflicts:
                    skipped_details.append(reason)
                else:
                    db.rollback()
                    return {"status": "error", "detail": f"Conflicto detectado: {reason}"}
            else:
                new_turno = ProgramacionTurno(
                    id_profesional=prof_id,
                    id_servicio=service_id,
                    fecha=curr_date,
                    hora_inicio=hora_inicio,
                    hora_fin=hora_fin,
                    cupos_totales=cupos,
                    cupos_disponibles=cupos,
                    intervalo_minutos=intervalo,
                    estado="ACTIVO",
                    turno=turno
                )
                db.add(new_turno)
                created_turnos.append(curr_date.strftime("%Y-%m-%d"))
        curr_date += timedelta(days=1)
        
    if not created_turnos:
        db.rollback()
        return {
            "status": "warning",
            "detail": "No se creó ningún turno. Todas las fechas seleccionadas se omitieron por conflicto de horario.",
            "skipped_details": skipped_details
        }
        
    try:
        db.commit()
        msg = f"Se registraron exitosamente {len(created_turnos)} turnos médicos."
        if skipped_details:
            msg += f" (Se omitieron {len(skipped_details)} fechas por conflicto)."
        return {
            "status": "success",
            "message": msg,
            "created_count": len(created_turnos),
            "skipped_count": len(skipped_details),
            "skipped_details": skipped_details
        }
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error al guardar lote: {str(e)}"}

@router.get("/admin/turnos/{turno_id}/contingency-options")
def get_contingency_options(turno_id: int, request: Request, db: Session = Depends(get_db)):
    """Retorna las opciones de reasignación (cross-especialidad) y médicos/turnos disponibles para gestionar una contingencia."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión expirada."}
    if "gestionar_agenda_turnos" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    prog = db.query(ProgramacionTurno).filter_by(id=turno_id).first()
    if not prog:
        return {"status": "error", "detail": "Programación de turno no encontrada."}
        
    citas_activas = db.query(Appointment).filter(
        Appointment.id_programacion == turno_id,
        Appointment.estado.in_(["RESERVADA", "CONFIRMADA"])
    ).count()
    
    # Médicos activos de toda la institución (con sus especialidades indicadas)
    all_profs = db.query(Professional).filter_by(activo=True).all()
    substitutes = []
    for p in all_profs:
        if p.id == prog.id_profesional:
            continue
        serv_names = ", ".join([s.nombre for s in p.servicios]) if p.servicios else "Sin especialidad"
        substitutes.append({
            "id": p.id,
            "name": f"{p.full_name} ({serv_names})",
            "colegiatura": p.numero_colegiatura,
            "is_same_service": any(s.id == prog.id_servicio for s in p.servicios)
        })
    
    substitutes.sort(key=lambda x: (not x["is_same_service"], x["name"]))
    
    # Turnos activos de cualquier especialidad desde la fecha del turno en adelante
    other_turnos = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.id != prog.id,
        ProgramacionTurno.fecha >= prog.fecha,
        ProgramacionTurno.estado == "ACTIVO"
    ).order_by(ProgramacionTurno.fecha.asc(), ProgramacionTurno.hora_inicio.asc()).all()
    
    target_turnos = []
    for t in other_turnos:
        target_turnos.append({
            "id": t.id,
            "fecha": t.fecha.strftime("%Y-%m-%d"),
            "turno": t.turno,
            "servicio": t.servicio.nombre,
            "profesional": t.profesional.full_name,
            "cupos_disponibles": t.cupos_disponibles,
            "cupos_totales": t.cupos_totales,
            "horario": f"{t.hora_inicio.strftime('%H:%M')} - {t.hora_fin.strftime('%H:%M')}",
            "is_same_service": (t.id_servicio == prog.id_servicio)
        })
        
    return {
        "status": "success",
        "turno": {
            "id": prog.id,
            "fecha": prog.fecha.strftime("%Y-%m-%d"),
            "turno": prog.turno,
            "profesional": prog.profesional.full_name,
            "servicio": prog.servicio.nombre,
            "citas_activas_count": citas_activas
        },
        "profesionales_sustitutos": substitutes,
        "turnos_destino": target_turnos
    }

@router.post("/admin/turnos/{turno_id}/contingency-reassign")
async def process_contingency_reassign(turno_id: int, request: Request, db: Session = Depends(get_db)):
    """Procesa la contingencia de un turno (Sustitución Médica o Reprogramación Masiva con Fraccionamiento Inteligente)."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión expirada."}
    if "gestionar_agenda_turnos" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    prog = db.query(ProgramacionTurno).filter_by(id=turno_id).first()
    if not prog:
        return {"status": "error", "detail": "Programación de turno no encontrada."}
        
    form_data = await request.form()
    action_type = form_data.get("action_type") # "SUSTITUIR_PROFESIONAL" o "REPROGRAMAR_LOTE"
    motivo = form_data.get("motivo", "").strip() or "Ausencia por contingencia"
    
    if action_type == "SUSTITUIR_PROFESIONAL":
        sub_id_str = form_data.get("id_profesional_sustituto")
        if not sub_id_str:
            return {"status": "error", "detail": "Debe seleccionar un profesional sustituto."}
        sub_id = int(sub_id_str)
        
        sub_prof = db.query(Professional).filter_by(id=sub_id, activo=True).first()
        if not sub_prof:
            return {"status": "error", "detail": "El profesional sustituto seleccionado no está activo."}
            
        clash = db.query(ProgramacionTurno).filter(
            ProgramacionTurno.id_profesional == sub_id,
            ProgramacionTurno.fecha == prog.fecha,
            ProgramacionTurno.turno == prog.turno,
            ProgramacionTurno.estado == "ACTIVO",
            ProgramacionTurno.id != prog.id
        ).first()
        if clash:
            return {"status": "error", "detail": f"El profesional sustituto {sub_prof.full_name} ya tiene un turno activo asignado en la misma fecha y horario."}
            
        prog.id_profesional_sustituto = sub_id
        prog.estado = "SUSTITUIDO"
        prog.motivo_contingencia = motivo
        
        try:
            db.commit()
            return {
                "status": "success",
                "message": f"Se asignó a {sub_prof.full_name} como sustituto del turno para el día {prog.fecha.strftime('%Y-%m-%d')}."
            }
        except Exception as e:
            db.rollback()
            return {"status": "error", "detail": f"Error al procesar sustitución: {str(e)}"}
            
    elif action_type == "REPROGRAMAR_LOTE":
        target_turno_id_str = form_data.get("id_turno_destino")
        if not target_turno_id_str:
            return {"status": "error", "detail": "Debe seleccionar un turno de destino principal."}
        target_turno_id = int(target_turno_id_str)
        
        allow_extra = form_data.get("allow_extra_slots", "true").lower() == "true"
        sec_target_id_str = form_data.get("id_turno_destino_secundario")
        
        target_turno = db.query(ProgramacionTurno).filter_by(id=target_turno_id, estado="ACTIVO").first()
        if not target_turno:
            return {"status": "error", "detail": "El turno destino principal no existe o está inactivo."}
            
        citas_activas = db.query(Appointment).filter(
            Appointment.id_programacion == turno_id,
            Appointment.estado.in_(["RESERVADA", "CONFIRMADA"])
        ).all()
        
        total_citas = len(citas_activas)
        available_target = target_turno.cupos_disponibles
        
        sec_target_turno = None
        if sec_target_id_str and sec_target_id_str.strip().isdigit():
            sec_target_id = int(sec_target_id_str)
            sec_target_turno = db.query(ProgramacionTurno).filter_by(id=sec_target_id, estado="ACTIVO").first()
            
        if total_citas > available_target and not allow_extra and not sec_target_turno:
            return {
                "status": "error",
                "detail": f"La agenda destino seleccionada sólo cuenta con {available_target} cupos disponibles para {total_citas} citas. Active 'Permitir cupos adicionales por emergencia' o seleccione una 2da agenda destino para fraccionar."
            }
            
        prog.estado = "CONTINGENCIA"
        prog.motivo_contingencia = motivo
        user_id = request.session.get("user_id")
        
        reprogramed_primary = 0
        reprogramed_extra = 0
        reprogramed_sec = 0
        
        for idx, cita in enumerate(citas_activas):
            if idx < available_target:
                dest_shift = target_turno
                is_extra = False
                reprogramed_primary += 1
            else:
                if allow_extra or not sec_target_turno:
                    dest_shift = target_turno
                    is_extra = True
                    reprogramed_extra += 1
                else:
                    dest_shift = sec_target_turno
                    is_extra = False
                    reprogramed_sec += 1
            
            if not is_extra:
                new_cupo = dest_shift.cupos_totales - dest_shift.cupos_disponibles + 1
                dest_shift.cupos_disponibles = max(0, dest_shift.cupos_disponibles - 1)
            else:
                dest_shift.cupos_totales += 1
                new_cupo = dest_shift.cupos_totales
                
            fecha_hora_destino = datetime.combine(dest_shift.fecha, dest_shift.hora_inicio) + timedelta(minutes=(new_cupo - 1) * dest_shift.intervalo_minutos)
            
            new_cita = Appointment(
                id_paciente=cita.id_paciente,
                id_programacion=dest_shift.id,
                fecha_hora=fecha_hora_destino,
                numero_cupo=new_cupo,
                id_financiador=cita.id_financiador,
                id_referencia=cita.id_referencia,
                id_autorizacion_convenio=cita.id_autorizacion_convenio,
                estado="RESERVADA",
                es_cita_web=cita.es_cita_web,
                es_adicional=is_extra,
                created_by=user_id,
                updated_by=user_id
            )
            db.add(new_cita)
            db.flush()
            
            cita.estado = "REPROGRAMADA"
            cita.id_cita_reprogramada = new_cita.id
            cita.updated_by = user_id
            
        try:
            db.commit()
            msg = f"Turno marcado como CONTINGENCIA. Se trasladaron {total_citas} citas exitosamente."
            if reprogramed_extra > 0:
                msg += f" ({reprogramed_primary} en cupos normales y {reprogramed_extra} en cupos adicionales por contingencia médica)."
            elif reprogramed_sec > 0:
                msg += f" ({reprogramed_primary} en la 1ra agenda destino [{target_turno.servicio.nombre}] y {reprogramed_sec} en la 2da agenda destino [{sec_target_turno.servicio.nombre}])."
            return {
                "status": "success",
                "message": msg
            }
        except Exception as e:
            db.rollback()
            return {"status": "error", "detail": f"Error en reprogramación masiva: {str(e)}"}
    else:
        return {"status": "error", "detail": "Tipo de acción de contingencia inválida."}

@router.get("/admin/turnos/export-pdf")
def export_pdf_calendar(request: Request, db: Session = Depends(get_db)):
    """Genera y descarga el PDF de programación de turnos del mes o semana."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="No autorizado.")
    if "gestionar_programacion_medica" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado.")
        
    start_date_str = request.query_params.get("start_date")
    end_date_str = request.query_params.get("end_date")
    
    if not start_date_str or not end_date_str:
        raise HTTPException(status_code=400, detail="Rango de fechas inválido.")
        
    start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    
    # Consultar los turnos activos en el rango
    shifts = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.fecha >= start_date,
        ProgramacionTurno.fecha <= end_date,
        ProgramacionTurno.estado == "ACTIVO"
    ).order_by(ProgramacionTurno.fecha.asc(), ProgramacionTurno.hora_inicio.asc()).all()
    
    from app.services.pdf_service import PdfService
    from fastapi.responses import Response
    
    pdf_bytes = PdfService.generate_shifts_calendar_pdf(start_date, end_date, shifts)
    
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=Calendario_Turnos_{start_date}_al_{end_date}.pdf"
        }
    )

@router.get("/maintenance")
def get_maintenance_view(request: Request):
    """Muestra la pantalla informativa de mantenimiento."""
    return templates.TemplateResponse("maintenance.html", {"request": request})

@router.get("/admin/parameters")
def get_admin_parameters_view(request: Request, db: Session = Depends(get_db)):
    """Muestra el panel de configuración de parámetros del sistema."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login")
    if "gestionar_configuracion" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_configuracion'.")
        
    from app.models.tracking import SystemConfig
    configs = db.query(SystemConfig).all()
    configs_dict = {c.clave: c for c in configs}
    
    schedules = {}
    if "PRINT_SCHEDULES" in configs_dict:
        try:
            schedules = json.loads(configs_dict["PRINT_SCHEDULES"].valor)
        except Exception:
            pass
            
    adm_hours = {}
    if "HORARIO_ENTREGA_ADMISION" in configs_dict:
        try:
            adm_hours = json.loads(configs_dict["HORARIO_ENTREGA_ADMISION"].valor)
        except Exception:
            pass
    
    return templates.TemplateResponse("admin_parameters.html", {
        "request": request,
        "configs": configs_dict,
        "schedules": schedules,
        "adm_hours": adm_hours,
        "active_menu": "parameters"
    })

@router.post("/admin/parameters/save")
async def save_admin_parameters(request: Request, db: Session = Depends(get_db)):
    """Guarda en lote la configuración de parámetros del sistema."""
    if not request.session.get("user_id"):
        return {"status": "error", "detail": "Sesión expirada."}
    if "gestionar_configuracion" not in request.session.get("permissions", []):
        return {"status": "error", "detail": "Permisos insuficientes."}
        
    form_data = await request.form()
    from app.models.tracking import SystemConfig
    
    # Procesar campos del formulario
    fields = [
        "RENAES_LOCAL", "NOMBRE_ESTABLECIMIENTO", "MIN_CUPOS_TURNO",
        "ENABLE_TICKET_PRINTING", "MAX_TICKETS_BATCH", "MAINTENANCE_MODE",
        "SEND_SMS", "SMS_USER", "SMS_PASS", "SMS_GATEWAY_URL", "PRINTER_IP", "PRINTER_PORT"
    ]
    
    try:
        for f in fields:
            val = form_data.get(f)
            # Manejar checkboxes de habilitación (si no se envían, es "false")
            if f in ["ENABLE_TICKET_PRINTING", "MAINTENANCE_MODE", "SEND_SMS"]:
                val = "true" if val == "on" or val == "true" else "false"
                
            if val is not None:
                cfg = db.query(SystemConfig).filter_by(clave=f).first()
                if cfg:
                    cfg.valor = str(val).strip()
                    db.add(cfg)
                    
        # Horarios especiales de impresión (PRINT_SCHEDULES)
        # Parsear hoy_inicio, hoy_fin, etc. y guardar como JSON
        today_start = form_data.get("sch_today_start", "06:00:00")
        today_end = form_data.get("sch_today_end", "15:00:00")
        tomorrow_start = form_data.get("sch_tomorrow_start", "12:00:00")
        saturday_start = form_data.get("sch_saturday_start", "06:00:00")
        saturday_end = form_data.get("sch_saturday_end", "09:00:00")
        
        sch_json = json.dumps({
            "today_start": today_start,
            "today_end": today_end,
            "tomorrow_start": tomorrow_start,
            "saturday_start": saturday_start,
            "saturday_end": saturday_end
        })
        
        cfg_sch = db.query(SystemConfig).filter_by(clave="PRINT_SCHEDULES").first()
        if cfg_sch:
            cfg_sch.valor = sch_json
            db.add(cfg_sch)
            
        # Horarios de Admisión (HORARIO_ENTREGA_ADMISION)
        adm_start = form_data.get("adm_start", "00:00:00")
        adm_end = form_data.get("adm_end", "23:59:59")
        adm_json = json.dumps({
            "start": adm_start,
            "end": adm_end
        })
        cfg_adm = db.query(SystemConfig).filter_by(clave="HORARIO_ENTREGA_ADMISION").first()
        if cfg_adm:
            cfg_adm.valor = adm_json
            db.add(cfg_adm)

        db.commit()
        return {"status": "success", "message": "Parámetros del sistema actualizados con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {str(e)}"}


@router.get("/admin/profesionales", response_class=HTMLResponse)
def get_admin_profesionales_view(request: Request, db: Session = Depends(get_db)):
    """Muestra el panel de administración de profesionales."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    
    # Validar permisos
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_personal_servicios'.")
    
    from app.models.patient import TipoDocumento
    from app.models.professional import Profesion
    
    profesionales = db.query(Professional).options(joinedload(Professional.profesion), joinedload(Professional.servicios)).order_by(Professional.apellido_paterno, Professional.apellido_materno).all()
    tipos_doc = db.query(TipoDocumento).order_by(TipoDocumento.id).all()
    profesiones = db.query(Profesion).order_by(Profesion.descripcion_profesion).all()
    servicios = db.query(Service).filter_by(activo=True).order_by(Service.nombre).all()
    
    return templates.TemplateResponse(
        "admin_profesionales.html",
        {
            "request": request,
            "active_menu": "profesionales",
            "profesionales": profesionales,
            "tipos_doc": tipos_doc,
            "profesiones": profesiones,
            "servicios": servicios
        }
    )


@router.post("/admin/profesionales/create")
def create_professional(
    request: Request,
    nombres: str = Form(...),
    apellido_paterno: str = Form(...),
    apellido_materno: str = Form(...),
    id_tipo_documento: int = Form(...),
    numero_documento: str = Form(...),
    id_profesion: str = Form(...),
    numero_colegiatura: str = Form(None),
    db: Session = Depends(get_db)
):
    """Crea un nuevo profesional en el sistema."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
        
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_personal_servicios'.")
        
    # Validar si ya existe profesional con ese documento
    existing = db.query(Professional).filter_by(numero_documento=numero_documento.strip()).first()
    if existing:
        return {"status": "error", "detail": f"Ya existe un profesional con el documento número {numero_documento}."}
        
    prof = Professional(
        nombres=nombres.strip().upper(),
        apellido_paterno=apellido_paterno.strip().upper(),
        apellido_materno=apellido_materno.strip().upper(),
        id_tipo_documento=id_tipo_documento,
        numero_documento=numero_documento.strip(),
        id_profesion=id_profesion,
        numero_colegiatura=numero_colegiatura.strip().upper() if numero_colegiatura else None,
        activo=True
    )
    db.add(prof)
            
    try:
        db.commit()
        return {"status": "success", "message": f"Profesional {prof.full_name} creado con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}


@router.post("/admin/profesionales/{prof_id}/update")
def update_professional(
    prof_id: int,
    request: Request,
    nombres: str = Form(...),
    apellido_paterno: str = Form(...),
    apellido_materno: str = Form(...),
    id_tipo_documento: int = Form(...),
    numero_documento: str = Form(...),
    id_profesion: str = Form(...),
    numero_colegiatura: str = Form(None),
    active: str = Form("true"),
    db: Session = Depends(get_db)
):
    """Actualiza los datos de un profesional existente."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="Sesión no iniciada.")
        
    if "gestionar_personal_servicios" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'gestionar_personal_servicios'.")
        
    prof = db.query(Professional).filter_by(id=prof_id).first()
    if not prof:
        return {"status": "error", "detail": "Profesional no encontrado."}
        
    # Validar documento duplicado en otro profesional
    doc_clean = numero_documento.strip()
    existing = db.query(Professional).filter(
        Professional.numero_documento == doc_clean,
        Professional.id != prof_id
    ).first()
    if existing:
        return {"status": "error", "detail": f"Ya existe otro profesional con el documento número {doc_clean}."}
        
    prof.nombres = nombres.strip().upper()
    prof.apellido_paterno = apellido_paterno.strip().upper()
    prof.apellido_materno = apellido_materno.strip().upper()
    prof.id_tipo_documento = id_tipo_documento
    prof.numero_documento = doc_clean
    prof.id_profesion = id_profesion
    prof.numero_colegiatura = numero_colegiatura.strip().upper() if numero_colegiatura else None
    prof.activo = True if active == "true" or active == "on" else False
            
    try:
        db.commit()
        return {"status": "success", "message": f"Profesional {prof.full_name} actualizado con éxito."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "detail": f"Error: {e}"}

@router.get("/admin/citas/agendas-dia")
def get_agendas_dia(fecha: str = None, db: Session = Depends(get_db)):
    """Retorna las agendas programadas de un día específico con su conteo de citas activas."""
    from datetime import date
    if not fecha:
        fecha_date = date.today()
    else:
        try:
            fecha_date = datetime.strptime(fecha, "%Y-%m-%d").date()
        except ValueError:
            fecha_date = date.today()
            
    # Consultar turnos activos en esta fecha
    shifts = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.fecha == fecha_date,
        ProgramacionTurno.estado == "ACTIVO"
    ).all()
    
    # Contar citas por cada turno
    shift_ids = [s.id for s in shifts]
    counts = {}
    if shift_ids:
        from sqlalchemy import func
        appt_counts = db.query(
            Appointment.id_programacion,
            func.count(Appointment.id)
        ).filter(
            Appointment.id_programacion.in_(shift_ids),
            Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
        ).group_by(Appointment.id_programacion).all()
        counts = {row[0]: row[1] for row in appt_counts}
        
    return [
        {
            "id": s.id,
            "servicio": s.servicio.nombre,
            "codigo_ups": s.servicio.codigo_ups,
            "medico": s.profesional.full_name if s.profesional else "Médico de Guardia",
            "turno": s.turno,
            "hora_inicio": s.hora_inicio.strftime("%H:%M"),
            "hora_fin": s.hora_fin.strftime("%H:%M"),
            "citas_activas": counts.get(s.id, 0)
        }
        for s in shifts
    ]

@router.get("/admin/citas/agendas-filtradas")
def get_agendas_filtradas(
    fecha: str = Query(...),
    turno: str = Query(...),
    servicio_id: int = Query(None),
    profesional_id: int = Query(None),
    db: Session = Depends(get_db)
):
    """
    Retorna información filtrada de las agendas del día:
    1. Si no hay servicio_id: retorna lista de servicios con turnos en ese día/turno.
    2. Si hay servicio_id pero no profesional_id: retorna lista de profesionales en ese día/turno/servicio.
    3. Si hay ambos: retorna los detalles del turno (incluyendo la lista de citas activas).
    """
    try:
        fecha_date = datetime.strptime(fecha, "%Y-%m-%d").date()
    except ValueError:
        return {"status": "error", "message": "Fecha inválida"}

    # Turno mapping (Yii2 has 0=MAÑANA, 1=TARDE, but our DB stores string "MAÑANA"/"TARDE")
    # Let's clean turno to match string format
    turno_clean = turno.strip().upper()

    # Base query for active turnos
    query = db.query(ProgramacionTurno).filter(
        ProgramacionTurno.fecha == fecha_date,
        ProgramacionTurno.turno == turno_clean,
        ProgramacionTurno.estado == "ACTIVO"
    )

    if servicio_id:
        query = query.filter(ProgramacionTurno.id_servicio == servicio_id)
    if profesional_id:
        query = query.filter(ProgramacionTurno.id_profesional == profesional_id)

    shifts = query.all()

    if not servicio_id:
        # Retornar especialidades únicas
        services_map = {}
        for s in shifts:
            services_map[s.servicio.id] = {
                "id": s.servicio.id,
                "nombre": s.servicio.nombre,
                "codigo_ups": s.servicio.codigo_ups
            }
        return {"type": "services", "data": sorted(list(services_map.values()), key=lambda x: x["nombre"])}

    elif not profesional_id:
        # Retornar profesionales únicos
        profs_map = {}
        for s in shifts:
            prof = s.profesional
            if prof:
                profs_map[prof.id] = {
                    "id": prof.id,
                    "nombre": prof.full_name,
                    "colegiatura": prof.numero_colegiatura
                }
        return {"type": "professionals", "data": sorted(list(profs_map.values()), key=lambda x: x["nombre"])}

    else:
        # Ambos especificados, retornar la programación y sus citas
        if not shifts:
            return {"type": "appointments", "programacion_id": None, "citas": []}
            
        shift = shifts[0]
        # Consultar citas activas para esta programación
        appts = db.query(Appointment).filter(
            Appointment.id_programacion == shift.id,
            Appointment.estado.in_(["RESERVADA", "ATENDIDA"])
        ).order_by(Appointment.numero_cupo).all()
        
        citas_list = [
            {
                "id": a.id,
                "numero_cupo": a.numero_cupo,
                "hora": a.fecha_hora.strftime("%H:%M"),
                "hcl": a.paciente.nro_historia_clinica,
                "patient_name": a.paciente.full_name,
                "dni": a.paciente.numero_documento,
                "gender": a.paciente.sexo,
                "age": a.paciente.fecha_nacimiento.strftime("%Y-%m-%d") # date of birth
            }
            for a in appts
        ]
        
        return {
            "type": "appointments",
            "programacion_id": shift.id,
            "citas": citas_list
        }

@router.get("/admin/citas", response_class=HTMLResponse)
def get_admin_citas_view(
    request: Request,
    search: str = None,
    fecha: str = None,
    service_id: str = None,
    estado: str = None,
    history_status: str = "TODOS",
    db: Session = Depends(get_db)
):
    """Muestra la bandeja de citas programadas con filtros avanzados y KPIs."""
    if not request.session.get("user_id"):
        return RedirectResponse(url="/web/login", status_code=303)
    if "ver_citas" not in request.session.get("permissions", []):
        raise HTTPException(status_code=403, detail="Acceso denegado. Se requiere el permiso 'ver_citas'.")
        
    # Convertir service_id a int de forma segura
    service_id_int = None
    if service_id and service_id.strip():
        try:
            service_id_int = int(service_id)
        except ValueError:
            pass
            
    # Obtener especialidades según permisos del usuario
    user_id = request.session.get("user_id")
    user = db.query(User).filter_by(id=user_id).first()
    is_admin = any(role.name == "ADMIN" for role in user.roles) if user else False
    
    if user and user.servicios and not is_admin:
        services = [s for s in user.servicios if s.activo]
        services.sort(key=lambda x: x.nombre)
        allowed_service_ids = [s.id for s in services]
    else:
        services = db.query(Service).filter_by(activo=True).order_by(Service.nombre).all()
        allowed_service_ids = None

    # Obtener financiadores para los modales
    financiadores = db.query(Financiador).all()
    
    # Construir consulta base
    from app.models.tracking import CitaCambioEstado
    query = db.query(Appointment).options(
        joinedload(Appointment.paciente),
        joinedload(Appointment.programacion).joinedload(ProgramacionTurno.servicio),
        joinedload(Appointment.programacion).joinedload(ProgramacionTurno.profesional),
        joinedload(Appointment.financiador),
        joinedload(Appointment.referencia)
    )
    
    # Determinar la fecha (por defecto hoy)
    if not fecha:
        fecha_date = date.today()
        fecha_str = fecha_date.strftime("%Y-%m-%d")
    else:
        try:
            fecha_date = datetime.strptime(fecha, "%Y-%m-%d").date()
            fecha_str = fecha
        except ValueError:
            fecha_date = date.today()
            fecha_str = fecha_date.strftime("%Y-%m-%d")
            
    query = query.join(ProgramacionTurno).filter(ProgramacionTurno.fecha == fecha_date)
    
    if allowed_service_ids is not None:
        if service_id_int:
            if service_id_int in allowed_service_ids:
                query = query.filter(ProgramacionTurno.id_servicio == service_id_int)
            else:
                query = query.filter(ProgramacionTurno.id_servicio.in_(allowed_service_ids))
        else:
            query = query.filter(ProgramacionTurno.id_servicio.in_(allowed_service_ids))
    else:
        if service_id_int:
            query = query.filter(ProgramacionTurno.id_servicio == service_id_int)
    if estado:
        query = query.filter(Appointment.estado == estado)
        
    appointments = query.order_by(Appointment.fecha_hora).all()
    
    # Obtener movimientos de historia física activos (fecha_retorno es nulo)
    active_movements = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.fecha_retorno.is_(None)
    ).all()
    active_movements_map = {m.id_paciente: m for m in active_movements}
    
    # Obtener todos los movimientos asociados a las citas cargadas
    appt_ids = [appt.id for appt in appointments]
    appt_movements = db.query(MovimientoHistoria).filter(
        MovimientoHistoria.id_cita.in_(appt_ids)
    ).all() if appt_ids else []
    appt_movements_map = {m.id_cita: m for m in appt_movements}
    
    # Obtener cola de impresión para ver el estado del FUA
    cola_imp = db.query(ColaImpresion).all()
    cola_imp_map = {c.id_cita: c for c in cola_imp}

    # Cargar nombres de EESS desde el JSON
    eess_names = {}
    import json
    import os
    filepath = "referencias_enriquecidas.json"
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                for item in data.get("items", []):
                    code = str(item.get("codunico")).strip()
                    name = item.get("nombestorigen", "").strip()
                    if code and name:
                        eess_names[code] = name
                        try:
                            eess_names[str(int(code))] = name
                        except ValueError:
                            pass
        except Exception:
            pass

    # Enriquecer citas y calcular métricas del día (KPIs)
    enriched_appointments = []
    
    # Contadores para KPIs
    total_citas = 0
    pendientes_entrega = 0
    entregadas = 0
    
    for appt in appointments:
        # Calcular edad
        from app.services.rules_engine import calculate_age_at_date
        age = calculate_age_at_date(appt.paciente.fecha_nacimiento, fecha_date)
        
        # Obtener datos de referencia y EESS
        referencia_num = ""
        ipress_origen_code = ""
        ipress_origen_name = ""
        if appt.referencia:
            referencia_num = appt.referencia.numero_referencia
            ipress_origen_code = appt.referencia.codigo_ipress_origen
            code_str = str(ipress_origen_code).strip()
            ipress_origen_name = eess_names.get(code_str, "")
            if not ipress_origen_name:
                try:
                    ipress_origen_name = eess_names.get(str(int(code_str)), "")
                except ValueError:
                    pass
            if not ipress_origen_name:
                ipress_origen_name = "Código: " + ipress_origen_code
        
        # Determinar estado de la historia clínica física
        m_appt = appt_movements_map.get(appt.id)
        if m_appt:
            if m_appt.fecha_retorno is None:
                hcl_status_text = f"En {m_appt.destino} ({m_appt.detalle_destino or ''})"
                hcl_status_key = "CONSULTORIO"
                hcl_movement_id = m_appt.id
            else:
                hcl_status_text = "En Archivo (Ciclo Completo)"
                hcl_status_key = "DEVUELTO"
                hcl_movement_id = None
        else:
            # Si no hay movimiento para esta cita, verificar si está fuera por otra cita del mismo paciente
            move = active_movements_map.get(appt.id_paciente)
            if move:
                hcl_status_text = f"En {move.destino} (Otra Cita)"
                hcl_status_key = "CONSULTORIO_OTRO"
                hcl_movement_id = None
            else:
                hcl_status_text = "En Archivo"
                hcl_status_key = "ARCHIVO"
                hcl_movement_id = None
            
        # Verificar estado del FUA
        c_imp = cola_imp_map.get(appt.id)
        fua_printed = False
        fua_print_date = None
        if c_imp and c_imp.estado_impresion_PN == 'Y':
            fua_printed = True
            fua_print_date = c_imp.fecha_impresion.strftime("%Y-%m-%d %H:%M") if c_imp.fecha_impresion else ""
            
        # Métricas (sólo para citas activas: RESERVADA o ATENDIDA)
        if appt.estado in ["RESERVADA", "ATENDIDA"]:
            total_citas += 1
            if hcl_status_key == "ARCHIVO":
                pendientes_entrega += 1
            else:
                entregadas += 1
                
        # Filtros en memoria
        if history_status and history_status != "TODOS" and hcl_status_key != history_status:
            continue
            
        if search:
            search_clean = search.strip().lower()
            px = appt.paciente
            fullname = px.full_name.lower()
            dni = px.numero_documento.lower()
            hcl = px.nro_historia_clinica.lower()
            if search_clean not in fullname and search_clean not in dni and search_clean not in hcl:
                continue
                
        # Cambios de estado (logs)
        logs = db.query(CitaCambioEstado).filter_by(id_cita=appt.id).order_by(CitaCambioEstado.fecha_cambio.desc()).all()
        logs_list = [
            {
                "fecha": l.fecha_cambio.strftime("%Y-%m-%d %H:%M"),
                "anterior": l.estado_anterior,
                "nuevo": l.estado_nuevo,
                "usuario": l.usuario.username if l.usuario else "N/A",
                "motivo": l.motivo
            }
            for l in logs
        ]
        
        # Historial de movimientos de HCL específicos del paciente de esta cita
        hcl_moves = db.query(MovimientoHistoria).filter(
            MovimientoHistoria.id_paciente == appt.id_paciente
        ).order_by(MovimientoHistoria.fecha_salida.desc()).all()
        hcl_moves_list = [
            {
                "id": hm.id,
                "destino": hm.destino,
                "detalle": hm.detalle_destino,
                "salida": hm.fecha_salida.strftime("%Y-%m-%d %H:%M"),
                "retorno": hm.fecha_retorno.strftime("%Y-%m-%d %H:%M") if hm.fecha_retorno else None,
                "receptor": hm.responsable_recepcion,
                "entregado_por": hm.entregador.username if hm.entregador else "N/A",
                "retornado_por": hm.recibidor_retorno.username if hm.recibidor_retorno else None
            }
            for hm in hcl_moves
        ]
        
        enriched_appointments.append({
            "id": appt.id,
            "patient_id": appt.id_paciente,
            "patient_name": appt.paciente.full_name,
            "dni": appt.paciente.numero_documento,
            "hcl": appt.paciente.nro_historia_clinica,
            "gender": appt.paciente.sexo,
            "age": age,
            "fecha_hora": appt.fecha_hora.strftime("%Y-%m-%d %H:%M"),
            "numero_cupo": appt.numero_cupo,
            "financiador_id": appt.id_financiador,
            "financiador_name": appt.financiador.descripcion if appt.financiador else "Particular",
            "comprobante": appt.numero_comprobante or "",
            "referencia": referencia_num,
            "ipress_origen_code": ipress_origen_code,
            "ipress_origen_name": ipress_origen_name,
            "service_id": appt.programacion.id_servicio,
            "service_name": appt.programacion.servicio.nombre,
            "professional_name": appt.programacion.profesional.full_name if appt.programacion.profesional else "N/A",
            "estado": appt.estado,
            "hcl_status_text": hcl_status_text,
            "hcl_status_key": hcl_status_key,
            "hcl_movement_id": hcl_movement_id,
            "fua_printed": fua_printed,
            "fua_print_date": fua_print_date,
            "logs": logs_list,
            "hcl_moves": hcl_moves_list
        })
        
    return templates.TemplateResponse(
        "admin_citas.html",
        {
            "request": request,
            "active_menu": "citas",
            "appointments": enriched_appointments,
            "services": services,
            "financiadores": financiadores,
            "kpis": {
                "total": total_citas,
                "pendientes": pendientes_entrega,
                "entregadas": entregadas
            },
            "filters": {
                "search": search or "",
                "fecha": fecha_str,
                "service_id": service_id or "",
                "estado": estado or "",
                "history_status": history_status
            }
        }
    )

@router.get("/admin/citas/paciente/{patient_id}/historial")
def get_patient_citas_history(
    patient_id: int,
    db: Session = Depends(get_db)
):
    """Retorna el historial completo de citas pasadas y futuras de un paciente."""
    citas = db.query(Appointment).filter(
        Appointment.id_paciente == patient_id
    ).options(
        joinedload(Appointment.programacion).joinedload(ProgramacionTurno.servicio),
        joinedload(Appointment.programacion).joinedload(ProgramacionTurno.profesional),
        joinedload(Appointment.financiador)
    ).order_by(Appointment.fecha_hora.desc()).all()
    
    return [
        {
            "id": c.id,
            "fecha_hora": c.fecha_hora.strftime("%Y-%m-%d %H:%M"),
            "servicio": c.programacion.servicio.nombre,
            "medico": c.programacion.profesional.full_name if c.programacion.profesional else "N/A",
            "financiador": c.financiador.descripcion if c.financiador else "Particular",
            "estado": c.estado
        }
        for c in citas
    ]
