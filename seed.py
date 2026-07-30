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
                ('02', 'QUIMICO FARMACEUTICO', '02'),
                ('03', 'CIRUJANO DENTISTA / ODONTOLOGO', '03'),
                ('04', 'BIOLOGO', '04'),
                ('05', 'OBSTETRA', '05'),
                ('06', 'ENFERMERA (O)', '06'),
                ('07', 'TRABAJADOR SOCIAL', '07'),
                ('08', 'PSICOLOGO', '08'),
                ('09', 'TECNOLOGO MEDICO', '09'),
                ('10', 'NUTRICIONISTA', '10'),
                ('11', 'MEDICO VETERINARIO', '11'),
                ('12', 'INGENIERO', '12'),
                ('13', 'TECNICO EN ENFERMERIA', '00'),
                ('14', 'TECNICO EN LABORATORIO', '00'),
                ('15', 'TECNICO EN FARMACIA', '00'),
                ('16', 'TECNICO EN RADIOLOGIA', '00'),
                ('17', 'AUXILIAR DE ENFERMERIA', '00'),
                ('18', 'ASISTENTE SOCIAL', '07'),
                ('19', 'CIRUJANO DENTISTA', '03'),
                ('20', 'SANITARIO', '00'),
                ('21', 'INSPECTOR SANITARIO', '00'),
                ('22', 'QUIMICO', '02'),
                ('23', 'OBSTETRIZ', '05'),
                ('24', 'NUTRICIONISTA', '10'),
                ('25', 'ESTADISTICO', '00'),
                ('26', 'EDUCADOR', '00'),
                ('27', 'ADMINISTRADOR', '00'),
                ('28', 'PSICOLOGO', '08'),
                ('29', 'ENFERMERA (O)', '06'),
                ('30', 'PROMOTOR DE SALUD', '00'),
                ('42', 'OTROS SERVICIOS DE SALUD', '00'),
                ('99', 'PERSONAL ADMINISTRATIVO / OTROS', '00')
            ]
            for id_prof, desc, col in fallback_prof:
                exist = db.query(Profesion).filter_by(id_profesion=id_prof).first()
                if not exist:
                    db.add(Profesion(id_profesion=id_prof, descripcion_profesion=desc, id_colegio=col))
            db.commit()

        # 5. Roles y Usuarios (RBAC)
        print("Registrando Roles y Permisos...")
        roles_data = [
            ("ADMIN", "Administrador del Sistema", "ver_citas,imprimir_fua,registrar_citas,aprobar_referencias,gestionar_archivo_prestamos,gestionar_agenda_turnos,gestionar_personal_servicios,gestionar_usuarios_sistema,gestionar_configuracion,registrar_citas_adicionales"),
            ("REFERENCIAS", "Encargado de Referencias", "ver_citas,registrar_citas,aprobar_referencias"),
            ("ADMISION", "Personal de Admisión de Citas", "ver_citas,imprimir_fua,registrar_citas"),
            ("SEGUROS", "Oficina de Seguros y Convenios", "registrar_citas"),
            ("ARCHIVO", "Personal del Área de Archivo Clínico", "ver_citas,gestionar_archivo_prestamos"),
            ("PLANIFICADOR", "Coordinador de Agendas y Turnos", "ver_citas,gestionar_agenda_turnos"),
            ("RRHH", "Administrador de Personal y Servicios", "gestionar_personal_servicios"),
            ("MEDICO", "Profesionales Médicos", "ver_agenda"),
            # Roles modulares desacoplados
            ("TECNOLOGO_RX", "Tecnólogo de Rayos X", "registrar_solicitud_rx,tomar_placa_rx"),
            ("RADIOLOGO", "Médico Radiólogo", "registrar_solicitud_rx,ver_resultados_rx,subir_informe_rx"),
            ("OBSTETRA", "Personal de Obstetricia (Partos/RN)", "registrar_nacimiento_rn,generar_certificado_cnv"),
            ("CIRUJANO", "Personal Médico Quirúrgico", "programar_sala_operaciones,registrar_fua_quirurgico")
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
            ("archivo_user", "archivo123", "ARCHIVO", "archivo@hospitalquillabamba.gob.pe"),
            ("referencias_user", "referencias123", "REFERENCIAS", "referencias@hospitalquillabamba.gob.pe"),
            ("planificador_user", "planificador123", "PLANIFICADOR", "planificador@hospitalquillabamba.gob.pe"),
            ("rrhh_user", "rrhh123", "RRHH", "rrhh@hospitalquillabamba.gob.pe"),
            ("tecnologo_user", "tecnologo123", "TECNOLOGO_RX", "tecnologorx@hospitalquillabamba.gob.pe"),
            ("radiologo_user", "radiologo123", "RADIOLOGO", "radiologo@hospitalquillabamba.gob.pe"),
            ("obstetra_user", "obstetra123", "OBSTETRA", "obstetra@hospitalquillabamba.gob.pe"),
            ("cirujano_user", "cirujano123", "CIRUJANO", "cirujano@hospitalquillabamba.gob.pe")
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
    from app.services.etl_service import EtlService
    from app.models.professional import ProfessionalService
    from datetime import date, time, timedelta

    print("\n[Mapeo] Iniciando importación de mapeo desde CSV...")
    
    # 1. Limpiar citas, referencias, programaciones y relaciones intermedias
    print("[Mapeo] Limpiando tablas dependientes de turnos y mapeos antiguos...")
    db.query(Appointment).delete()
    db.query(Referencia).delete()
    db.query(ProgramacionTurno).delete()
    db.execute(text("DELETE FROM profesional_servicios"))
    db.commit()

    # 2. Ejecutar el nuevo ETL simplificado
    EtlService.sync_services()
    EtlService.sync_professionals()
    EtlService.sync_professional_services()
    EtlService.sync_patients()

    # 3. Sembrar agenda activa por defecto para mañana
    print("[Mapeo] Sembrando agendas activas para mañana...")
    tomorrow = date.today() + timedelta(days=1)
    seeded_keys = set()
    mapped_count = 0

    rels = db.query(ProfessionalService).all()
    for r in rels:
        key = (r.id_profesional, tomorrow, "MAÑANA")
        if key not in seeded_keys:
            prog = ProgramacionTurno(
                id_profesional=r.id_profesional,
                id_servicio=r.id_servicio,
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
    print(f"[Mapeo] Finalizado. Agendas activas creadas para mañana: {mapped_count}")

if __name__ == "__main__":
    seed_all()
