import os
import csv
import re
import datetime
from sqlalchemy import text
from app.database import SessionLocal, MssqlSessionLocal
from app.models.patient import Patient, TipoDocumento, Financiador
from app.models.professional import Professional, Profesion, ColegioProfesional, ProfessionalService
from app.models.appointment import Service
from app.models.user import User, Role
from app.models.tracking import SystemConfig
from app.services.etl_service import EtlService

def hash_password(password: str) -> str:
    import hashlib
    return hashlib.sha256(password.encode()).hexdigest()

def query_and_export_hisminsa() -> bool:
    print("\n=== FASE 1: EXTRACCIÓN Y EXPORTACIÓN DESDE HISMINSA ===")
    os.makedirs("app/data", exist_ok=True)
    
    try:
        mssql_db = MssqlSessionLocal()
        # Test connection
        mssql_db.execute(text("SELECT 1"))
        print("Conexión con SQL Server (HISMINSA) establecida con éxito.")
    except Exception as e:
        print("\n" + "!"*80)
        print("AVISO: No se pudo conectar a la base de datos SQL Server (HISMINSA).")
        print(f"Error de conexión: {e}")
        print("Se usará el modo FALLBACK: se utilizarán los archivos CSV existentes en 'app/data/'.")
        print("!"*80 + "\n")
        return False

    try:
        # 1. Servicios
        print("Exportando Servicios desde 2026-01-01...")
        query_serv = """
            SELECT DISTINCT u.Id_Ups, u.Descripcion_Ups
            FROM [dbo].[UPS] u
            INNER JOIN [dbo].[NOMINAL_TRAMA] t ON u.Id_Ups = t.Id_Ups
            WHERE t.Fecha_Atencion >= '2026-01-01' AND u.Id_Ups IS NOT NULL
        """
        rows_serv = mssql_db.execute(text(query_serv)).fetchall()
        print(f"Servicios encontrados: {len(rows_serv)}")
        
        seen_ups = set()
        with open("app/data/servicios.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "codigo_ups", "nombre", "requiere_referencia", "autorizacion_primera_atencion", "sexo_permitido", "edad_minima", "edad_maxima", "activo"])
            
            service_id = 2000
            for code_ups, name_ups in rows_serv:
                if not code_ups or not name_ups:
                    continue
                code_ups = code_ups.strip()
                if code_ups in seen_ups:
                    continue
                seen_ups.add(code_ups)
                
                name_ups = name_ups.strip().upper()
                service_id += 1
                
                # Reglas biológicas
                sexo_permitido = ""
                edad_minima = ""
                edad_maxima = ""
                if "GINECO" in name_ups or "OBSTETRI" in name_ups:
                    sexo_permitido = "F"
                    edad_minima = "11"
                elif "PEDIAT" in name_ups or "CRECIMIENTO" in name_ups or "VACUNA" in name_ups:
                    edad_maxima = "10"
                    edad_minima = "0"
                
                writer.writerow([service_id, code_ups, name_ups, "1", "0", sexo_permitido, edad_minima, edad_maxima, "1"])
                
        # 2. Profesionales
        print("Exportando Profesionales desde 2026-01-01...")
        query_prof = """
            SELECT DISTINCT p.Id_Personal, p.Id_Tipo_Documento_Personal, p.Numero_Documento_Personal,
                   p.Apellido_Paterno_Personal, p.Apellido_Materno_Personal, p.Nombres_Personal,
                   p.Fecha_Nacimiento_Personal, p.Id_Profesion, p.Id_Colegio, p.Numero_Colegiatura
            FROM [dbo].[MAESTRO_PERSONAL] p
            INNER JOIN [dbo].[NOMINAL_TRAMA] t ON p.Id_Personal = t.Id_Personal
            WHERE t.Fecha_Atencion >= '2026-01-01' 
              AND p.Numero_Documento_Personal IS NOT NULL 
              AND LEN(TRIM(p.Numero_Documento_Personal)) >= 8
        """
        rows_prof = mssql_db.execute(text(query_prof)).fetchall()
        print(f"Profesionales encontrados: {len(rows_prof)}")
        
        seen_prof_dnis = set()
        with open("app/data/profesionales.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "nombres", "apellido_paterno", "apellido_materno", "id_tipo_documento", "numero_documento", "id_profesion", "numero_colegiatura", "activo"])
            
            prof_id = 100
            for id_pers, t_doc, nr_doc, ap_pat, ap_mat, names, dob, id_prof, id_col, col_num in rows_prof:
                nr_doc = nr_doc.strip()
                if nr_doc in seen_prof_dnis:
                    continue
                seen_prof_dnis.add(nr_doc)
                
                prof_id += 1
                doc_type = int(t_doc) if t_doc and int(t_doc) in [1, 2, 3, 4, 5, 6] else 1
                prof_id_str = id_prof.strip() if id_prof else "01"
                col_num_str = col_num.strip() if col_num else ""
                
                writer.writerow([
                    prof_id,
                    names.strip().upper() if names else "N/A",
                    ap_pat.strip().upper() if ap_pat else "N/A",
                    ap_mat.strip().upper() if ap_mat else "N/A",
                    doc_type,
                    nr_doc,
                    prof_id_str,
                    col_num_str,
                    "1"
                ])

        # 3. Relaciones Profesional-Servicio
        print("Exportando Relaciones desde 2026-01-01...")
        query_rel = """
            SELECT DISTINCT p.Numero_Documento_Personal, t.Id_Ups
            FROM [dbo].[NOMINAL_TRAMA] t
            INNER JOIN [dbo].[MAESTRO_PERSONAL] p ON t.Id_Personal = p.Id_Personal
            WHERE t.Fecha_Atencion >= '2026-01-01' 
              AND p.Numero_Documento_Personal IS NOT NULL 
              AND t.Id_Ups IS NOT NULL
        """
        rows_rel = mssql_db.execute(text(query_rel)).fetchall()
        print(f"Relaciones encontradas: {len(rows_rel)}")
        
        with open("app/data/relaciones_ultimo_ano.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["numero_documento_profesional", "codigo_ups_servicio"])
            for nr_doc_prof, code_ups in rows_rel:
                writer.writerow([nr_doc_prof.strip(), code_ups.strip()])

        # 4. Pacientes (> 5 atenciones desde 2020-01-01)
        print("Exportando Pacientes calificados (>5 atenciones desde 2020-01-01)...")
        query_pat = """
            SELECT DISTINCT
                   mp.Id_Paciente, 
                   mp.Id_Tipo_Documento_Paciente, 
                   mp.Numero_Documento_Paciente,
                   mp.Apellido_Paterno_Paciente, 
                   mp.Apellido_Materno_Paciente, 
                   mp.Nombres_Paciente,
                   mp.Fecha_Nacimiento_Paciente, 
                   mp.Genero, 
                   mp.Historia_Clinica,
                   mp.Domicilio_Reniec, 
                   mp.Domicilio_Declarado
            FROM [dbo].[MAESTRO_PACIENTE] mp
            INNER JOIN (
                SELECT Id_Paciente
                FROM [dbo].[NOMINAL_TRAMA]
                WHERE Fecha_Atencion >= '2020-01-01'
                GROUP BY Id_Paciente
                HAVING COUNT(*) > 5
            ) t ON mp.Id_Paciente = t.Id_Paciente
            WHERE mp.Id_Tipo_Documento_Paciente <> 5
              AND mp.Numero_Documento_Paciente NOT LIKE '%[a-zA-Z]%'
              AND mp.Numero_Documento_Paciente IS NOT NULL
              AND LEN(TRIM(mp.Numero_Documento_Paciente)) >= 7
        """
        rows_pat = mssql_db.execute(text(query_pat)).fetchall()
        print(f"Pacientes calificados encontrados: {len(rows_pat)}")
        
        seen_dnis = set()
        seen_hcls = set()
        
        with open("app/data/pacientes.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "id", "nro_historia_clinica", "id_tipo_documento", "numero_documento",
                "nombres", "apellido_paterno", "apellido_materno", "fecha_nacimiento",
                "sexo", "grupo_sanguineo", "factor_rh", "domicilio_actual", "domicilio_procedencia",
                "telefono", "numero_seguro", "id_financiador", "estado_civil", "grado_instruccion",
                "ocupacion", "religion", "acompanante_nombre", "acompanante_dni", "id_ipress", "categoria_ipress"
            ])
            
            pat_id = 3000
            for r in rows_pat:
                id_legacy = r[0]
                t_doc = r[1]
                nr_doc = r[2].strip()
                
                # Control de DNI únicos
                if nr_doc in seen_dnis:
                    continue
                seen_dnis.add(nr_doc)
                
                ap_pat = r[3].strip().upper() if r[3] else ""
                ap_mat = r[4].strip().upper() if r[4] else ""
                names = r[5].strip().upper() if r[5] else ""
                dob = r[6]
                gender = r[7].strip().upper() if r[7] else "I"
                hcl = r[8].strip() if r[8] else ""
                dom_reniec = r[9].strip() if r[9] else ""
                dom_decl = r[10].strip() if r[10] else ""
                
                # Control de Historias Clínicas únicas y válidas
                hcl_lower = hcl.lower()
                is_hcl_invalid = (
                    not hcl or 
                    len(hcl) < 3 or 
                    hcl_lower in ["q", "s/n", "sn", "-", "?", ".", "0", "s_n", "sin"]
                )
                if is_hcl_invalid:
                    hcl = f"H-{nr_doc}"
                
                # Prevenir colisiones secundarias en HCL
                if hcl in seen_hcls:
                    hcl = f"H-{nr_doc}"
                    if hcl in seen_hcls:
                        continue # Si aún existe colisión, saltar
                seen_hcls.add(hcl)
                
                pat_id += 1
                doc_type = int(t_doc) if t_doc and int(t_doc) in [1, 2, 3, 4, 6] else 1
                sex = 'M' if gender in ['M', '1'] else 'F'
                
                dob_str = dob.strftime("%Y-%m-%d") if isinstance(dob, (datetime.date, datetime.datetime)) else ""
                
                writer.writerow([
                    pat_id, hcl, doc_type, nr_doc,
                    names, ap_pat, ap_mat, dob_str,
                    sex, "", "", dom_decl or dom_reniec, dom_reniec,
                    "", f"SIS-{nr_doc}", "2", "", "",
                    "", "", "", "", "", ""
                ])

        mssql_db.close()
        print("Exportación de archivos CSV locales completada con éxito.")
        return True
    except Exception as e:
        print(f"Error durante la fase de exportación de SQL Server: {e}")
        print("Se usará el modo FALLBACK: se utilizarán los archivos CSV existentes en 'app/data/'.")
        return False

def clear_local_database(db):
    print("\n=== FASE 2: LIMPIE LA BASE DE DATOS LOCAL ===")
    try:
        db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        tables = [
            "citas_cambios_estado", "cola_impresion", "citas", "programacion_turnos",
            "referencias", "profesional_servicios", "profesionales", "servicios",
            "pacientes", "user_roles", "users", "roles", "tipos_documento",
            "financiadores", "colegios_profesionales", "profesiones",
            "autorizacion_servicios", "autorizaciones_convenio", "configuraciones_sistema"
        ]
        for t in tables:
            print(f"Borrando tabla: {t}")
            db.execute(text(f"TRUNCATE TABLE {t}"))
        try:
            db.execute(text("ALTER TABLE pacientes MODIFY COLUMN fecha_nacimiento DATE NULL"))
        except Exception:
            pass
        db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        db.commit()
        print("Base de datos local MySQL limpiada exitosamente.")
    except Exception as e:
        db.rollback()
        print(f"Error al limpiar la base de datos: {e}")
        raise e

def seed_basic_catalogs(db):
    print("\n=== FASE 3: SEMBRADO DE CATÁLOGOS BASE ===")
    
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
        db.add(TipoDocumento(id=id_doc, abrev_tipo_doc=abrev, descripcion_tipo_documento=desc))
    db.commit()

    # 2. Financiadores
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
        db.add(Financiador(id=id_fin, descripcion=desc, tipo=tipo))
    db.commit()

    # 3. Colegios Profesionales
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
        db.add(ColegioProfesional(id_colegio=id_col, descripcion_colegio=desc))
    db.commit()

    # 4. Profesiones de Salud
    print("Registrando Profesiones...")
    profesiones_path = "../MAESTROS_HIS_SQL/MAESTRO_HIS_PROFESION.sql"
    if os.path.exists(profesiones_path):
        with open(profesiones_path, "r", encoding="utf-8") as f:
            content = f.read()
        pattern = re.compile(r"VALUES\s*\(\s*'(\d+)'\s*,\s*'([^']+)'\s*,\s*'(\d+)'\s*\)", re.IGNORECASE)
        matches = pattern.findall(content)
        for id_prof, desc_prof, id_col in matches:
            col_exist = db.query(ColegioProfesional).filter_by(id_colegio=id_col).first()
            col_id = id_col if col_exist else '00'
            db.add(Profesion(id_profesion=id_prof, descripcion_profesion=desc_prof, id_colegio=col_id))
        db.commit()
        print(f"Se procesaron e importaron {len(matches)} profesiones desde el archivo SQL.")
    else:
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

def seed_security_and_config(db):
    print("\n=== FASE 5: SEMBRADO DE SEGURIDAD Y CONFIGURACIONES ===")
    
    # 1. Roles y Permisos (Matriz de Seguridad Diseñada)
    print("Definiendo Roles y Permisos (RBAC)...")
    roles_data = [
        ("ADMIN", "Administrador del Sistema", "ver_citas,imprimir_fua,registrar_citas,aprobar_referencias,gestionar_archivo_prestamos,gestionar_agenda_turnos,gestionar_personal_servicios,gestionar_usuarios_sistema,gestionar_configuracion,registrar_citas_adicionales,exonerar_cita"),
        ("JEFE_ADMISION", "Jefe de Admisión de Citas", "ver_citas,imprimir_fua,registrar_citas,exonerar_cita,registrar_citas_adicionales"),
        ("REFERENCIAS", "Encargado de Referencias", "ver_citas,registrar_citas,aprobar_referencias"),
        ("ADMISION", "Personal de Admisión de Citas", "ver_citas,imprimir_fua,registrar_citas"),
        ("SEGUROS", "Oficina de Seguros y Convenios", "registrar_citas"),
        ("ARCHIVO", "Personal del Área de Archivo Clínico", "ver_citas,gestionar_archivo_prestamos"),
        ("PLANIFICADOR", "Coordinador de Agendas y Turnos", "ver_citas,gestionar_agenda_turnos"),
        ("RRHH", "Administrador de Personal y Servicios", "gestionar_personal_servicios"),
        ("MEDICO", "Profesionales Médicos", "ver_agenda"),
        ("TECNOLOGO_RX", "Tecnólogo de Rayos X", "registrar_solicitud_rx,tomar_placa_rx"),
        ("RADIOLOGO", "Médico Radiólogo", "registrar_solicitud_rx,ver_resultados_rx,subir_informe_rx"),
        ("OBSTETRA", "Personal de Obstetricia (Partos/RN)", "registrar_nacimiento_rn,generar_certificado_cnv"),
        ("CIRUJANO", "Personal Médico Quirúrgico", "programar_sala_operaciones,registrar_fua_quirurgico")
    ]
    
    roles_dict = {}
    for rname, desc, perms in roles_data:
        role = Role(name=rname, description=desc, permissions=perms)
        db.add(role)
        db.commit()
        roles_dict[rname] = role

    # 2. Configurar Parámetros del Sistema por Defecto
    print("Registrando configuraciones básicas del sistema...")
    import json
    default_configs = [
        ("HORARIO_ENTREGA_ADMISION", '{"start": "00:00:00", "end": "23:59:59"}', "Horario de entrega de citas."),
        ("RENAES_LOCAL", "00002421", "Código RENAES del Hospital local."),
        ("NOMBRE_ESTABLECIMIENTO", "HOSPITAL DE APOYO DE QUILLABAMBA", "Nombre oficial del establecimiento de salud."),
        ("MIN_CUPOS_TURNO", "16", "Número mínimo de cupos permitidos al registrar un turno médico."),
        ("ENABLE_TICKET_PRINTING", "true", "Indica si la impresión física de tickets térmicos está habilitada."),
        ("MAX_TICKETS_BATCH", "15", "Número máximo de tickets a procesar e imprimir en un solo lote."),
        ("MAINTENANCE_MODE", "false", "Activa el modo mantenimiento global."),
        ("SEND_SMS", "true", "Activa el envío automatizado de notificaciones SMS."),
        ("PRINT_SCHEDULES", json.dumps({
            "today_start": "06:00:00",
            "today_end": "15:00:00",
            "tomorrow_start": "12:00:00",
            "saturday_start": "06:00:00",
            "saturday_end": "09:00:00"
        }), "JSON con la programación de ventanas de tiempo."),
        ("SMS_USER", "JZOX1F", "Usuario del Gateway SMS API."),
        ("SMS_PASS", "dhtrfn3os6xvv5", "Password/Key del Gateway SMS API."),
        ("SMS_GATEWAY_URL", "https://api.sms-gate.app/3rdparty/v1/message", "Dirección del endpoint del Gateway de envío de SMS."),
        ("PRINTER_IP", "172.30.2.123", "IP de red de la ticketera térmica."),
        ("PRINTER_PORT", "9100", "Puerto TCP de red de la ticketera térmica.")
    ]
    for clave, valor, desc in default_configs:
        db.add(SystemConfig(clave=clave, valor=valor, descripcion=desc))
    db.commit()

    # 3. Crear el Usuario Administrador por Defecto
    print("Creando usuario Administrador (admin / admin123)...")
    admin_user = User(
        username="admin",
        password_hash=hash_password("admin123"),
        email="admin@hospitalquillabamba.gob.pe",
        active=True
    )
    admin_user.roles.append(roles_dict["ADMIN"])
    db.add(admin_user)
    db.commit()
    print("Usuario admin registrado correctamente.")

def main():
    print("======================================================================")
    print("  SCRIPT DE INICIALIZACIÓN DE BASE DE DATOS (HISMINSA / CE)")
    print("======================================================================")
    
    # 1. Exportar desde HISMINSA (si hay conexión)
    query_and_export_hisminsa()
    
    # 2. Limpiar Base de Datos Local
    mysql_db = SessionLocal()
    try:
        clear_local_database(mysql_db)
        
        # 3. Sembrado de catálogos base (debe ir ANTES del ETL para claves foráneas de profesiones)
        seed_basic_catalogs(mysql_db)
        
        # 4. Importación desde CSV a MySQL
        print("\n=== FASE 4: IMPORTACIÓN DE ARCHIVOS CSV A MYSQL LOCAL ===")
        EtlService.sync_services()
        EtlService.sync_professionals()
        EtlService.sync_patients()
        EtlService.sync_professional_services()
        
        # 5. Sembrado de seguridad y usuarios
        seed_security_and_config(mysql_db)
        
        print("\n======================================================================")
        print("  ¡PROCESO DE INICIALIZACIÓN COMPLETADO CON ÉXITO!")
        print("======================================================================")
    except Exception as e:
        print(f"\nPROCESO FALLIDO: {e}")
    finally:
        mysql_db.close()

if __name__ == "__main__":
    main()
