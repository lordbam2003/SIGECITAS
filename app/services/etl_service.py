from sqlalchemy import text
from app.database import SessionLocal, MssqlSessionLocal
from app.models.patient import Patient, TipoDocumento, Financiador
from app.models.professional import Professional, Profesion, ColegioProfesional, ProfessionalService
from app.models.appointment import Service

class EtlService:
    @staticmethod
    def sync_services():
        """Sincroniza especialidades/servicios desde la BD de HISMINSA (NOMINAL_TRAMA y MAESTRO_HIS_UPS)"""
        mysql_db = SessionLocal()
        mssql_db = MssqlSessionLocal()
        try:
            print("ETL: Iniciando sincronización de Servicios...")
            # Query legacy SQL Server para servicios con atenciones >= 2025
            query = """
                SELECT DISTINCT u.Id_Ups, u.Descripcion_Ups
                FROM [dbo].[UPS] u
                INNER JOIN [dbo].[NOMINAL_TRAMA] t ON u.Id_Ups = t.Id_Ups
                WHERE t.Fecha_Atencion >= '2025-01-01' AND u.Id_Ups IS NOT NULL
            """
            rows = mssql_db.execute(text(query)).fetchall()
            print(f"ETL: Se encontraron {len(rows)} servicios operativos en HISMINSA desde 2025.")

            count = 0
            for code_ups, name_ups in rows:
                if not code_ups or not name_ups:
                    continue
                code_ups = code_ups.strip()
                name_ups = name_ups.strip().upper()

                # Verificar si ya existe en MySQL
                service = mysql_db.query(Service).filter_by(codigo_ups=code_ups).first()
                if not service:
                    service = Service(
                        codigo_ups=code_ups,
                        nombre=name_ups,
                        requiere_referencia=True,
                        autorizacion_primera_atencion=False
                    )
                    
                    # Aplicar reglas biológicas/edad por defecto basadas en el nombre del servicio
                    if "GINECO" in name_ups or "OBSTETRI" in name_ups:
                        service.sexo_permitido = 'F'
                        service.edad_minima = 11
                    elif "PEDIAT" in name_ups or "CRECIMIENTO" in name_ups or "VACUNA" in name_ups:
                        service.edad_maxima = 10
                        service.edad_minima = 0
                        service.sexo_permitido = None
                    else:
                        service.sexo_permitido = None
                        service.edad_minima = None
                        service.edad_maxima = None
                        
                    mysql_db.add(service)
                    count += 1
            mysql_db.commit()
            print(f"ETL: Se agregaron {count} nuevos servicios a la base de datos local.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar servicios: {e}")
        finally:
            mysql_db.close()
            mssql_db.close()

    @staticmethod
    def sync_professionals():
        """Sincroniza profesionales de la salud desde la BD de HISMINSA (MAESTRO_PERSONAL)"""
        mysql_db = SessionLocal()
        mssql_db = MssqlSessionLocal()
        try:
            print("ETL: Iniciando sincronización de Profesionales...")
            # Query legacy SQL Server para profesionales con atenciones >= 2025
            query = """
                SELECT DISTINCT p.Id_Personal, p.Id_Tipo_Documento_Personal, p.Numero_Documento_Personal,
                       p.Apellido_Paterno_Personal, p.Apellido_Materno_Personal, p.Nombres_Personal,
                       p.Fecha_Nacimiento_Personal, p.Id_Profesion, p.Id_Colegio, p.Numero_Colegiatura
                FROM [dbo].[MAESTRO_PERSONAL] p
                INNER JOIN [dbo].[NOMINAL_TRAMA] t ON p.Id_Personal = t.Id_Personal
                WHERE t.Fecha_Atencion >= '2025-01-01' 
                  AND p.Numero_Documento_Personal IS NOT NULL 
                  AND LEN(TRIM(p.Numero_Documento_Personal)) >= 8
            """
            rows = mssql_db.execute(text(query)).fetchall()
            print(f"ETL: Se encontraron {len(rows)} profesionales operativos en HISMINSA desde 2025.")

            count = 0
            for id_pers, t_doc, nr_doc, ap_pat, ap_mat, names, dob, id_prof, id_col, col_num in rows:
                nr_doc = nr_doc.strip()
                # Buscar si ya existe por número de documento en MySQL
                prof = mysql_db.query(Professional).filter_by(numero_documento=nr_doc).first()
                if not prof:
                    # Validaciones básicas de tipo doc y profesión
                    doc_type = int(t_doc) if t_doc and int(t_doc) in [1, 2, 3, 4, 5, 6] else 1
                    prof_id = id_prof.strip() if id_prof else '01'
                    
                    # Validar existencia de profesion en base
                    prof_exist = mysql_db.query(Profesion).filter_by(id_profesion=prof_id).first()
                    if not prof_exist:
                        prof_id = '01' # Fallback a Medico General

                    prof = Professional(
                        nombres=names.strip().upper() if names else "N/A",
                        apellido_paterno=ap_pat.strip().upper() if ap_pat else "N/A",
                        apellido_materno=ap_mat.strip().upper() if ap_mat else "N/A",
                        id_tipo_documento=doc_type,
                        numero_documento=nr_doc,
                        id_profesion=prof_id,
                        numero_colegiatura=col_num.strip() if col_num else None,
                        activo=True
                    )
                    mysql_db.add(prof)
                    count += 1
            mysql_db.commit()
            print(f"ETL: Se agregaron {count} nuevos profesionales a la base de datos local.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar profesionales: {e}")
        finally:
            mysql_db.close()
            mssql_db.close()

    @staticmethod
    def sync_professional_services():
        """Pobla la relación intermedia profesional_servicios basado en el último año de atenciones en NOMINAL_TRAMA"""
        mysql_db = SessionLocal()
        mssql_db = MssqlSessionLocal()
        try:
            print("ETL: Iniciando sincronización de relaciones Profesional-Servicio...")
            # Query para extraer las combinaciones reales operativas desde 2025
            query = """
                SELECT DISTINCT p.Numero_Documento_Personal, t.Id_Ups
                FROM [dbo].[NOMINAL_TRAMA] t
                INNER JOIN [dbo].[MAESTRO_PERSONAL] p ON t.Id_Personal = p.Id_Personal
                WHERE t.Fecha_Atencion >= '2025-01-01' 
                  AND p.Numero_Documento_Personal IS NOT NULL 
                  AND t.Id_Ups IS NOT NULL
            """
            rows = mssql_db.execute(text(query)).fetchall()
            print(f"ETL: Se encontraron {len(rows)} cruces de atención Profesional-Servicio desde 2025.")

            count = 0
            for nr_doc_prof, code_ups in rows:
                nr_doc_prof = nr_doc_prof.strip()
                code_ups = code_ups.strip()

                # Buscar profesional y servicio en base de datos local MySQL
                prof = mysql_db.query(Professional).filter_by(numero_documento=nr_doc_prof).first()
                srv = mysql_db.query(Service).filter_by(codigo_ups=code_ups).first()

                if prof and srv:
                    # Verificar si la relación ya está registrada
                    rel_exist = mysql_db.query(ProfessionalService).filter_by(
                        id_profesional=prof.id,
                        id_servicio=srv.id
                    ).first()
                    if not rel_exist:
                        db_rel = ProfessionalService(id_profesional=prof.id, id_servicio=srv.id)
                        mysql_db.add(db_rel)
                        count += 1
            mysql_db.commit()
            print(f"ETL: Se vincularon {count} relaciones profesionales-servicios.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar relaciones profesional-servicio: {e}")
        finally:
            mysql_db.close()
            mssql_db.close()

    @staticmethod
    def sync_patients(limit: int = 1000):
        """Sincroniza pacientes desde la BD de HISMINSA (MAESTRO_PACIENTE) que tengan atenciones >= 2020"""
        mysql_db = SessionLocal()
        mssql_db = MssqlSessionLocal()
        try:
            print("ETL: Iniciando sincronización de Pacientes...")
            # Query legacy SQL Server con filtros de exclusión (tipo 5 excluido, sin letras en número documento, con atenciones >= 2020)
            query = f"""
                SELECT DISTINCT TOP {limit}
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
                       mp.Domicilio_Declarado,
                       mp.Id_Pais, 
                       mp.Id_Establecimiento, 
                       mp.Fecha_Alta, 
                       mp.Fecha_Modificacion
                FROM [dbo].[MAESTRO_PACIENTE] mp
                INNER JOIN [dbo].[NOMINAL_TRAMA] t ON mp.Id_Paciente = t.Id_Paciente
                WHERE t.Fecha_Atencion >= '2020-01-01'
                  AND mp.Id_Tipo_Documento_Paciente <> 5
                  AND mp.Numero_Documento_Paciente NOT LIKE '%[a-zA-Z]%'
                  AND mp.Numero_Documento_Paciente IS NOT NULL
                  AND LEN(TRIM(mp.Numero_Documento_Paciente)) >= 7
            """
            rows = mssql_db.execute(text(query)).fetchall()
            print(f"ETL: Se encontraron {len(rows)} pacientes calificados para migración en HISMINSA.")

            count = 0
            for r in rows:
                id_legacy = r[0]
                t_doc = r[1]
                nr_doc = r[2].strip()
                ap_pat = r[3].strip().upper() if r[3] else ""
                ap_mat = r[4].strip().upper() if r[4] else ""
                names = r[5].strip().upper() if r[5] else ""
                dob = r[6]
                gender = r[7].strip().upper() if r[7] else "I"
                hcl = r[8].strip() if r[8] else None
                dom_reniec = r[9].strip() if r[9] else None
                dom_decl = r[10].strip() if r[10] else None
                
                # Validar tipo de documento
                doc_type = int(t_doc) if t_doc and int(t_doc) in [1, 2, 3, 4, 6] else 1
                
                # Formatear el sexo/género
                sex = 'M' if gender == 'M' or gender == '1' else ('F' if gender == 'F' or gender == '2' else 'F')

                # Si no tiene historia clínica, generamos una usando su número de documento
                if not hcl:
                    hcl = f"H-{nr_doc}"

                # Verificar si ya existe en MySQL
                pat = mysql_db.query(Patient).filter_by(numero_documento=nr_doc).first()
                if not pat:
                    pat = Patient(
                        nro_historia_clinica=hcl,
                        id_tipo_documento=doc_type,
                        numero_documento=nr_doc,
                        nombres=names,
                        apellido_paterno=ap_pat,
                        apellido_materno=ap_mat,
                        fecha_nacimiento=dob,
                        sexo=sex,
                        domicilio_actual=dom_decl or dom_reniec,
                        domicilio_procedencia=dom_reniec,
                        id_financiador=2 # Por defecto Particular (puede cambiar al asignarle cita SIS)
                    )
                    mysql_db.add(pat)
                    count += 1
            mysql_db.commit()
            print(f"ETL: Se agregaron {count} nuevos pacientes a la base de datos local.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar pacientes: {e}")
        finally:
            mysql_db.close()
            mssql_db.close()
