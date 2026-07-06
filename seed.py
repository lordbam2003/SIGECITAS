import re
import os
from sqlalchemy import text
from app.database import SessionLocal
from app.models.user import User, Role
from app.models.patient import TipoDocumento, Financiador
from app.models.professional import ColegioProfesional, Profesion, Professional
from app.models.appointment import Service, ProgramacionTurno, Referencia, Appointment

# Hasheador simple para desarrollo
def hash_password(password: str) -> str:
    # Para desarrollo, usaremos una firma simple de texto o md5 si no queremos meter dependencias pesadas.
    # Usemos un hash de SHA-256 simple.
    import hashlib
    return hashlib.sha256(password.encode()).hexdigest()

def seed_all():
    db = SessionLocal()
    try:
        print("Iniciando sembrado de datos (Seeders)...")

        # 1. Tipos de Documento
        print("Registrando Tipos de Documento...")
        docs = [
            (1, 'DNI', 'Documento Nacional de Identidad'),
            (2, 'CE', 'Carnet de Extranjería'),
            (3, 'PASS', 'Pasaporte'),
            (4, 'DIE', 'Documento de Identidad Extranjero'),
            (5, 'S/ DOCUMENTO', 'Sin Documento'),
            (6, 'CNV', 'Certificado de Nacido Vivo')
        ]
        for id_doc, abrev, desc in docs:
            exist = db.query(TipoDocumento).filter_by(id=id_doc).first()
            if not exist:
                db.add(TipoDocumento(id=id_doc, abrev_tipo_doc=abrev, descripcion_tipo_documento=desc))
        db.commit()

        # 2. Financiadores (Seguros / Convenios)
        print("Registrando Financiadores...")
        finans = [
            (1, 'USUARIO', 'PRIVADO'),
            (2, 'S.I.S', 'PUBLICO'),
            (3, 'ESSALUD', 'PUBLICO'),
            (4, 'S.O.A.T', 'CONVENIO'),
            (5, 'SANIDAD F.A.P', 'CONVENIO'),
            (6, 'SANIDAD NAVAL', 'CONVENIO'),
            (7, 'SANIDAD EP', 'CONVENIO'),
            (8, 'SANIDAD PNP', 'CONVENIO'),
            (9, 'PRIVADOS', 'PRIVADO'),
            (10, 'OTROS', 'PRIVADO'),
            (11, 'EXONERADO', 'PRIVADO')
        ]
        for id_fin, desc, tipo in finans:
            exist = db.query(Financiador).filter_by(id=id_fin).first()
            if not exist:
                db.add(Financiador(id=id_fin, descripcion=desc, tipo=tipo))
        db.commit()

        # 3. Colegios Profesionales (de MAESTRO_HIS_COLEGIO.sql)
        print("Registrando Colegios Profesionales...")
        colegios = [
            ('00', 'PERSONAL DE SALUD SIN COLEGIATURA'),
            ('01', 'COLEGIO MEDICO DE PERU'),
            ('02', 'COLEGIO QUIMICO FARMACEUTICO DEL PERU'),
            ('03', 'COLEGIO ODONTOLOGICO DEL PERU'),
            ('04', 'COLEGIO DE BIOLOGOS DEL PERU'),
            ('05', 'COLEGIO DE OBSTETRAS DEL PERU'),
            ('06', 'COLEGIO DE ENFERMEROS DEL PERU'),
            ('07', 'COLEGIO DE TRABAJADORES SOCIALES DEL PERU'),
            ('08', 'COLEGIO DE PSICOLOGOS DEL PERU'),
            ('09', 'COLEGIO TECNOLOGO MEDICO DEL PERU'),
            ('10', 'COLEGIO DE NUTRICIONISTAS DEL PERU'),
            ('11', 'COLEGIO MEDICO VETERINARIO DEL PERU'),
            ('12', 'COLEGIO DE INGENIEROS DEL PERU')
        ]
        for id_col, desc in colegios:
            exist = db.query(ColegioProfesional).filter_by(id_colegio=id_col).first()
            if not exist:
                db.add(ColegioProfesional(id_colegio=id_col, descripcion_colegio=desc))
        db.commit()

        # 4. Profesiones de Salud (de MAESTRO_HIS_PROFESION.sql)
        print("Registrando Profesiones...")
        profesiones_path = "../MAESTROS_HIS_SQL/MAESTRO_HIS_PROFESION.sql"
        if os.path.exists(profesiones_path):
            with open(profesiones_path, "r", encoding="utf-8") as f:
                content = f.read()
            # Buscar inserciones: VALUES ('01','MEDICO GENERAL','01')
            pattern = re.compile(r"VALUES\s*\(\s*'(\d+)'\s*,\s*'([^']+)'\s*,\s*'(\d+)'\s*\)", re.IGNORECASE)
            matches = pattern.findall(content)
            for id_prof, desc_prof, id_col in matches:
                exist = db.query(Profesion).filter_by(id_profesion=id_prof).first()
                if not exist:
                    # Validar si el colegio existe en la BD
                    col_exist = db.query(ColegioProfesional).filter_by(id_colegio=id_col).first()
                    col_id = id_col if col_exist else '00'
                    db.add(Profesion(id_profesion=id_prof, descripcion_profesion=desc_prof, id_colegio=col_id))
            db.commit()
            print(f"Se procesaron e importaron {len(matches)} profesiones desde el archivo SQL.")
        else:
            # Fallback estático básico por si acaso
            print("Archivo de profesiones no encontrado. Cargando fallback básico...")
            fallback_prof = [
                ('01', 'MEDICO GENERAL', '01'),
                ('23', 'OBSTETRA', '05'),
                ('24', 'NUTRICIONISTA', '10'),
                ('28', 'PSICOLOGO', '08'),
                ('29', 'ENFERMERA (O)', '06')
            ]
            for id_prof, desc, col in fallback_prof:
                exist = db.query(Profesion).filter_by(id_profesion=id_prof).first()
                if not exist:
                    db.add(Profesion(id_profesion=id_prof, descripcion_profesion=desc, id_colegio=col))
            db.commit()

        # 5. Roles y Usuarios (RBAC)
        print("Registrando Roles y Permisos...")
        roles_data = [
            ("ADMIN", "Administrador del Sistema", "gestionar_usuarios,gestionar_convenios,gestionar_archivo,aprobar_primera_atencion,registrar_citas_adicionales,gestionar_historias,gestionar_programacion_medica,entregar_citas_exoneradas"),
            ("ADMISION", "Personal de Admisión de Citas", "aprobar_primera_atencion,gestionar_historias"),
            ("SEGUROS", "Oficina de Seguros y Convenios", "gestionar_convenios"),
            ("ARCHIVO", "Personal del Área de Archivo Clínico", "gestionar_archivo,gestionar_historias"),
            ("MEDICO", "Profesionales Médicos", "ver_agenda")
        ]
        
        roles_dict = {}
        for rname, desc, perms in roles_data:
            role = db.query(Role).filter_by(name=rname).first()
            if not role:
                role = Role(name=rname, description=desc, permissions=perms)
                db.add(role)
            else:
                role.permissions = perms
                db.add(role)
            db.commit()
            roles_dict[rname] = role

        # Crear Usuario Administrador por defecto
        admin_user = db.query(User).filter_by(username="admin").first()
        if not admin_user:
            admin_user = User(
                username="admin",
                password_hash=hash_password("admin123"),
                email="admin@hospitalquillabamba.gob.pe",
                active=True
            )
            admin_user.roles.append(roles_dict["ADMIN"])
            db.add(admin_user)
            
        # Crear usuarios demo para cada rol
        users_demo = [
            ("admision_user", "admision123", "ADMISION", "admision@hospitalquillabamba.gob.pe"),
            ("seguros_user", "seguros123", "SEGUROS", "seguros@hospitalquillabamba.gob.pe"),
            ("archivo_user", "archivo123", "ARCHIVO", "archivo@hospitalquillabamba.gob.pe")
        ]
        
        for username, password, rolename, email in users_demo:
            user = db.query(User).filter_by(username=username).first()
            if not user:
                user = User(
                    username=username,
                    password_hash=hash_password(password),
                    email=email,
                    active=True
                )
                user.roles.append(roles_dict[rolename])
                db.add(user)

        # 5.5 Sembrar Configuraciones del Sistema (SystemConfig)
        print("Registrando Configuraciones del Sistema...")
        from app.models.tracking import SystemConfig
        import json
        
        default_configs = [
            ("HORARIO_ENTREGA_ADMISION", '{"start": "00:00:00", "end": "23:59:59"}', "Horario permitido para la entrega de citas por el personal de Admisión (Ajustado para desarrollo)."),
            ("RENAES_LOCAL", "00002421", "Código RENAES del Hospital local."),
            ("NOMBRE_ESTABLECIMIENTO", "HOSPITAL DE APOYO DE QUILLABAMBA", "Nombre oficial del establecimiento de salud."),
            ("MIN_CUPOS_TURNO", "16", "Número mínimo de cupos permitidos al registrar un turno médico."),
            ("ENABLE_TICKET_PRINTING", "true", "Indica si la impresión física de tickets térmicos está habilitada."),
            ("MAX_TICKETS_BATCH", "15", "Número máximo de tickets a procesar e imprimir en un solo lote en segundo plano."),
            ("MAINTENANCE_MODE", "false", "Activa el modo mantenimiento global, restringiendo acceso a no-administradores."),
            ("SEND_SMS", "true", "Activa el envío automatizado de notificaciones SMS a pacientes."),
            ("PRINT_SCHEDULES", json.dumps({
                "today_start": "06:00:00",
                "today_end": "15:00:00",
                "tomorrow_start": "12:00:00",
                "saturday_start": "06:00:00",
                "saturday_end": "09:00:00"
            }), "JSON con la programación permitida de impresión por ventanas de tiempo."),
            ("SMS_USER", "JZOX1F", "Usuario del Gateway SMS API."),
            ("SMS_PASS", "dhtrfn3os6xvv5", "Password/Key del Gateway SMS API."),
            ("SMS_GATEWAY_URL", "https://api.sms-gate.app/3rdparty/v1/message", "Dirección del endpoint del Gateway de envío de SMS."),
            ("PRINTER_IP", "172.30.2.123", "IP de red de la ticketera térmica."),
            ("PRINTER_PORT", "9100", "Puerto TCP de red de la ticketera térmica.")
        ]
        
        for clave, valor, desc in default_configs:
            exist = db.query(SystemConfig).filter_by(clave=clave).first()
            if not exist:
                db.add(SystemConfig(clave=clave, valor=valor, descripcion=desc))
        db.commit()

        # 6. Mapear e importar médicos y especialidades según ups_profesional.csv
        seed_professional_service_mapping(db)

        db.commit()
        print("¡Sembrado de datos finalizado con éxito!")

    except Exception as e:
        db.rollback()
        print(f"Error durante el sembrado de datos: {e}")
    finally:
        db.close()

def seed_professional_service_mapping(db):
    import csv
    import unicodedata
    from datetime import date, time, timedelta

    print("\n[Mapeo] Iniciando importación de mapeo desde ups_profesional.csv...")

    # 1. Limpiar citas, referencias, programaciones y relaciones intermedias
    print("[Mapeo] Limpiando tablas dependientes de turnos y mapeos antiguos...")
    db.query(Appointment).delete()
    db.query(Referencia).delete()
    db.query(ProgramacionTurno).delete()
    db.execute(text("DELETE FROM profesional_servicios"))
    db.commit()

    # 2. Desactivar todos los profesionales y servicios de la DB por defecto
    print("[Mapeo] Desactivando temporalmente todo el catálogo de médicos y servicios...")
    db.query(Professional).update({Professional.activo: False})
    db.query(Service).update({Service.activo: False})
    db.commit()

    # 3. Cargar y normalizar todos los profesionales en memoria
    print("[Mapeo] Precargando profesionales de la DB para emparejamiento por aproximación...")
    db_profs = []
    
    def normalize(text):
        if not text:
            return ""
        text = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('utf-8')
        return " ".join(text.upper().replace(",", " ").replace("-", " ").replace('"', '').split())

    for p in db.query(Professional).all():
        full_p = f"{p.apellido_paterno} {p.apellido_materno} {p.nombres}"
        full_n = f"{p.nombres} {p.apellido_paterno} {p.apellido_materno}"
        db_profs.append({
            "id": p.id,
            "model": p,
            "combos": [normalize(full_p), normalize(full_n)],
            "words": set(normalize(full_p).split())
        })


    # 4. Leer archivo de mapeo y resolver dinámicamente
    file_path = "D:/tmp/test_cita/sis_citas/ups_profesional.csv"
    if not os.path.exists(file_path):
        file_path = "D:/tmp/test_cita/ups_profesional.csv"
        if not os.path.exists(file_path):
            print(f"[ERROR] Archivo de mapeo no encontrado.")
            return

    def match_service_name(legacy_name_raw: str, target_name_raw: str) -> bool:
        legacy_norm = normalize(legacy_name_raw)
        target_norm = normalize(target_name_raw)
        
        for prefix in ["CONSULTA EXTERNA", "TELEMEDICINA"]:
            if target_norm.startswith(prefix):
                target_norm = target_norm.replace(prefix, "").strip()
                
        if target_norm.startswith("-") or target_norm.startswith(" "):
            target_norm = target_norm.lstrip("-").strip()
            
        if not target_norm or not legacy_norm:
            return False
            
        if legacy_norm == target_norm or legacy_norm in target_norm or target_norm in legacy_norm:
            return True
            
        legacy_words = [w for w in legacy_norm.split() if w not in ["Y", "O", "DE", "CON", "EL", "LA", "EN"]]
        target_words = [w for w in target_norm.split() if w not in ["Y", "O", "DE", "CON", "EL", "LA", "EN"]]
        
        common = set(legacy_words).intersection(set(target_words))
        return len(common) >= 1

    tomorrow = date.today() + timedelta(days=1)
    mapped_count = 0
    ignored_count = 0
    seeded_keys = set()

    with open(file_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f, delimiter=";")
        header = next(reader)
        
        # Encontrar índices de columnas
        idx_srv = header.index('"servicio"') if '"servicio"' in header else header.index('servicio')
        idx_prof_name = header.index('"profecional"') if '"profecional"' in header else header.index('profecional')
        idx_cod = header.index('codpsal')
        
        for row in reader:
            if not row or len(row) < max(idx_srv, idx_prof_name, idx_cod) + 1:
                continue
            file_srv = row[idx_srv].replace('"', '').strip()
            file_prof = row[idx_prof_name].replace('"', '').strip()
            file_cod = row[idx_cod].replace('"', '').strip()

            # A. Obtener el servicio real de forma dinámica
            srv = db.query(Service).filter(Service.nombre == file_srv.strip().upper()).first()
            if not srv:
                cleaned_srv = file_srv.strip().upper()
                if cleaned_srv.startswith("CONSULTA EXTERNA -"):
                    cleaned_srv = cleaned_srv.replace("CONSULTA EXTERNA -", "").strip()
                srv = db.query(Service).filter(Service.nombre == cleaned_srv).first()
                
            if not srv:
                for s in db.query(Service).all():
                    if match_service_name(s.nombre, file_srv):
                        srv = s
                        break
            
            if not srv:
                print(f"[Ignorado] Servicio no encontrado en BD: '{file_srv}'")
                ignored_count += 1
                continue
            srv_id = srv.id

            # B. Buscar profesional por DNI o DNI temporal primero
            matched_p = None
            if file_cod.isdigit() and len(file_cod) >= 8:
                matched_p = db.query(Professional).filter_by(numero_documento=file_cod).first()
            elif db.query(Professional).filter_by(numero_documento=f"TEMP-{file_cod}").first():
                matched_p = db.query(Professional).filter_by(numero_documento=f"TEMP-{file_cod}").first()

            if not matched_p:
                # Buscar por coincidencia aproximada
                norm_file = normalize(file_prof)
                file_words = set(norm_file.split())
                
                # Match exacto de combos
                for db_p in db_profs:
                    if any(norm_file == combo for combo in db_p["combos"]):
                        matched_p = db_p["model"]
                        break
            
            # Match por intersección (umbral >= 60%)
            if not matched_p:
                best_ratio = 0
                for db_p in db_profs:
                    intersection = file_words.intersection(db_p["words"])
                    union = file_words.union(db_p["words"])
                    ratio = len(intersection) / len(union) if union else 0
                    if ratio >= 0.60 and ratio > best_ratio:
                        best_ratio = ratio
                        matched_p = db_p["model"]

            if not matched_p:
                print(f"[Ignorado] Médico no encontrado: '{file_prof}'")
                ignored_count += 1
                continue

            # C. Habilitar servicio y profesional
            srv.activo = True
            db.add(srv)

            matched_p.activo = True
            db.add(matched_p)

            # D. Asociar relación en profesional_servicios
            if srv and srv not in matched_p.servicios:
                matched_p.servicios.append(srv)
                db.add(matched_p)

            # E. Sembrar agenda activa por defecto para mañana
            # Asegurar que no creemos duplicados simultáneos en el mismo día/turno
            key = (matched_p.id, tomorrow, "MAÑANA")
            if key not in seeded_keys:
                existing_prog = db.query(ProgramacionTurno).filter_by(
                    id_profesional=matched_p.id,
                    fecha=tomorrow,
                    turno="MAÑANA",
                    estado="ACTIVO"
                ).first()

                if not existing_prog:
                    prog = ProgramacionTurno(
                        id_profesional=matched_p.id,
                        id_servicio=srv_id,
                        fecha=tomorrow,
                        hora_inicio=time(8, 0),
                        hora_fin=time(13, 0),
                        cupos_totales=20,
                        cupos_disponibles=20,
                        intervalo_minutos=15,
                        estado="ACTIVO",
                        turno="MAÑANA"
                    )
                    db.add(prog)
                seeded_keys.add(key)

            mapped_count += 1

    db.commit()
    print(f"[Mapeo] Finalizado. Relaciones mapeadas y activadas con éxito: {mapped_count}. Registros ignorados: {ignored_count}")

if __name__ == "__main__":
    seed_all()
