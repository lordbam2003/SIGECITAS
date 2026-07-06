import os
import json
import unicodedata
from datetime import datetime, date, time, timedelta
from sqlalchemy import text
from app.database import SessionLocal, MssqlSessionLocal
from app.models.patient import Patient, TipoDocumento, Financiador
from app.models.professional import Professional, Profesion, ColegioProfesional, ProfessionalService
from app.models.appointment import Service

def normalize_string(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('utf-8')
    return " ".join(text.upper().replace(",", " ").replace("-", " ").replace('"', '').split())

def match_service_name(legacy_name_raw: str, target_name_raw: str) -> bool:
    legacy_norm = normalize_string(legacy_name_raw)
    target_norm = normalize_string(target_name_raw)
    
    # Remover prefijos comunes de target
    for prefix in ["CONSULTA EXTERNA", "TELEMEDICINA"]:
        if target_norm.startswith(prefix):
            target_norm = target_norm.replace(prefix, "").strip()
            
    if target_norm.startswith("-") or target_norm.startswith(" "):
        target_norm = target_norm.lstrip("-").strip()
        
    if not target_norm or not legacy_norm:
        return False
        
    # Comparación exacta del núcleo
    if legacy_norm == target_norm:
        return True
        
    # Evitar emparejamientos cruzados entre especialidades distintas usando calificadores clave
    qualifiers = ["GENERAL", "INTERNA", "ONCOLOGICA", "OBSTETRICA", "PEDIATRIA", "NEONATAL", "INFANTIL", "ODONTOPEDIATRIA"]
    for q in qualifiers:
        if (q in legacy_norm) != (q in target_norm):
            return False
            
    # Validar por coincidencia de palabras completas (evita que "UROLOGIA" coincida con "NEUROLOGIA")
    legacy_words = set(legacy_norm.split())
    target_words = set(target_norm.split())
    if target_words.issubset(legacy_words) or legacy_words.issubset(target_words):
        return True
        
    return False

def match_professional(legacy_prof: dict, target_codpsal: str, target_name: str) -> float:
    # legacy_prof: { "doc": "...", "names": "...", "paterno": "...", "materno": "..." }
    if target_codpsal.isdigit() and len(target_codpsal) >= 8:
        if legacy_prof["doc"].strip() == target_codpsal.strip():
            return 1.0
        return 0.0
        
    legacy_full = normalize_string(f"{legacy_prof['paterno']} {legacy_prof['materno']} {legacy_prof['names']}")
    target_full = normalize_string(target_name)
    
    legacy_words = [w for w in legacy_full.split() if len(w) > 2]
    target_words = [w for w in target_full.split() if len(w) > 2]
    
    if not target_words:
        return 0.0
        
    common = set(legacy_words).intersection(set(target_words))
    return len(common) / len(target_words)

class EtlService:
    @classmethod
    def _load_mapping_file(cls) -> list:
        filepath = "D:/tmp/test_cita/sis_citas/ups_profesional.csv"
        if not os.path.exists(filepath):
            filepath = "D:/tmp/test_cita/ups_profesional.csv"
            if not os.path.exists(filepath):
                raise FileNotFoundError(f"Archivo de mapeo no encontrado en {filepath}")
            
        import csv
        # Intentar leer con UTF-8 y fallback a latin-1 para robustez de codificación
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
        except UnicodeDecodeError:
            with open(filepath, "r", encoding="latin-1") as f:
                content = f.read()
                
        rows = []
        reader = csv.reader(content.splitlines(), delimiter=";")
        header = next(reader)
        # header: ['ups', 'servicio', 'codpsal', 'profecional']
        idx_ups = header.index("ups")
        idx_srv = header.index("servicio")
        idx_cod = header.index("codpsal")
        idx_prof = header.index("profecional")
        
        for row in reader:
            if not row or len(row) < 4:
                continue
            rows.append({
                "ups": row[idx_ups].strip(),
                "servicio": row[idx_srv].strip(),
                "codpsal": row[idx_cod].strip(),
                "profecional": row[idx_prof].strip()
            })
        return rows

    @classmethod
    def sync_services(cls):
        """Sincroniza especialidades/servicios depurando según ups_profesional.csv"""
        mysql_db = SessionLocal()
        mssql_db = MssqlSessionLocal()
        try:
            print("ETL: Iniciando sincronización y depuración de Servicios...")
            # 1. Truncar servicios locales con control de claves foráneas desactivado
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM servicios"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            # 2. Cargar mapeos desde archivo
            mappings = cls._load_mapping_file()
            target_services = list(set(m["servicio"] for m in mappings))

            # 3. Consultar servicios operativos de HISMINSA
            query = """
                SELECT DISTINCT u.Id_Ups, u.Descripcion_Ups
                FROM [dbo].[UPS] u
                INNER JOIN [dbo].[NOMINAL_TRAMA] t ON u.Id_Ups = t.Id_Ups
                WHERE t.Fecha_Atencion >= '2025-01-01' AND u.Id_Ups IS NOT NULL
            """
            legacy_rows = mssql_db.execute(text(query)).fetchall()
            
            # Map de códigos UPS del CSV
            csv_ups_map = {}
            for m in mappings:
                srv_name = m["servicio"].strip().upper()
                ups_code = m["ups"].strip()
                if ups_code and ups_code != "0":
                    csv_ups_map[srv_name] = ups_code

            # 4. Emparejar e insertar
            added_codes = set()
            resolved_physical_codes = {}
            count = 0
            
            physical_services = [s for s in target_services if not s.strip().upper().startswith("TELEMEDICINA")]
            telemedicine_services = [s for s in target_services if s.strip().upper().startswith("TELEMEDICINA")]
            
            # Primero emparejar y guardar servicios físicos
            for target_serv in physical_services:
                srv_name_upper = target_serv.strip().upper()
                code_ups = csv_ups_map.get(srv_name_upper)
                
                if not code_ups or code_ups == "0":
                    matched_legacy = None
                    for leg_code, leg_name in legacy_rows:
                        if leg_code and leg_name and match_service_name(leg_name, target_serv):
                            matched_legacy = leg_code.strip()
                            break
                    if matched_legacy:
                        code_ups = matched_legacy
                
                if not code_ups or code_ups == "0":
                    code_ups = f"UPS-{len(added_codes) + 1}"
                    
                # Evitar colisión de código UPS duplicado
                orig_code_ups = code_ups
                idx = 1
                while code_ups in added_codes:
                    suffix = f"-{idx}"
                    code_ups = orig_code_ups[:10 - len(suffix)] + suffix
                    idx += 1
                    
                added_codes.add(code_ups)
                
                clean_name = srv_name_upper
                if clean_name.startswith("CONSULTA EXTERNA -"):
                    clean_name = clean_name.replace("CONSULTA EXTERNA -", "").strip()
                resolved_physical_codes[clean_name] = code_ups
                
                # Crear servicio
                service = Service(
                    codigo_ups=code_ups,
                    nombre=clean_name,
                    requiere_referencia=True,
                    autorizacion_primera_atencion=False
                )
                
                # Reglas de edad/sexo basadas en nombre
                if "GINECO" in clean_name or "OBSTETRI" in clean_name:
                    service.sexo_permitido = 'F'
                    service.edad_minima = 11
                elif "PEDIAT" in clean_name or "CRECIMIENTO" in clean_name or "VACUNA" in clean_name:
                    service.edad_maxima = 10
                    service.edad_minima = 0
                    
                mysql_db.add(service)
                count += 1
                
            # Procesar y guardar servicios de telemedicina
            for target_serv in telemedicine_services:
                srv_name_upper = target_serv.strip().upper()
                base_name = srv_name_upper.replace("TELEMEDICINA -", "").strip()
                
                base_code = resolved_physical_codes.get(base_name)
                if not base_code:
                    matched_legacy = None
                    for leg_code, leg_name in legacy_rows:
                        if leg_code and leg_name and match_service_name(leg_name, target_serv):
                            matched_legacy = leg_code.strip()
                            break
                    if matched_legacy:
                        base_code = matched_legacy
                
                if not base_code:
                    base_code = f"GEN{len(added_codes) + 1}"
                    
                code_ups = f"T-{base_code}"
                if len(code_ups) > 10:
                    code_ups = code_ups[:10]
                    
                # Evitar colisiones
                orig_code_ups = code_ups
                idx = 1
                while code_ups in added_codes:
                    suffix = f"-{idx}"
                    code_ups = orig_code_ups[:10 - len(suffix)] + suffix
                    idx += 1
                    
                added_codes.add(code_ups)
                
                service = Service(
                    codigo_ups=code_ups,
                    nombre=srv_name_upper,
                    requiere_referencia=True,
                    autorizacion_primera_atencion=False
                )
                
                if "GINECO" in srv_name_upper or "OBSTETRI" in srv_name_upper:
                    service.sexo_permitido = 'F'
                elif "PEDIAT" in srv_name_upper or "CRECIMIENTO" in srv_name_upper or "VACUNA" in srv_name_upper:
                    service.edad_maxima = 10
                    service.edad_minima = 0
                    
                mysql_db.add(service)
                count += 1
                
            mysql_db.commit()
            print(f"ETL: Se cargaron y habilitaron {count} servicios locales basados en el archivo de mapeo.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar servicios: {e}")
        finally:
            mysql_db.close()
            mssql_db.close()

    @classmethod
    def sync_professionals(cls):
        """Sincroniza y depura profesionales según mapeo_profesional_servicio.txt"""
        mysql_db = SessionLocal()
        mssql_db = MssqlSessionLocal()
        try:
            print("ETL: Iniciando sincronización y depuración de Profesionales...")
            # 1. Truncar profesionales locales
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM profesionales"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            # 2. Cargar mapeos
            mappings = cls._load_mapping_file()
            # Agrupar profesionales únicos por (codpsal, profecional)
            unique_profs = {}
            for m in mappings:
                key = (m["codpsal"], m["profecional"])
                unique_profs[key] = m

            # 3. Cargar todos los profesionales legados de HISMINSA
            query = """
                SELECT DISTINCT p.Id_Personal, p.Id_Tipo_Documento_Personal, p.Numero_Documento_Personal,
                       p.Apellido_Paterno_Personal, p.Apellido_Materno_Personal, p.Nombres_Personal,
                       p.Fecha_Nacimiento_Personal, p.Id_Profesion, p.Id_Colegio, p.Numero_Colegiatura
                FROM [dbo].[MAESTRO_PERSONAL] p
                INNER JOIN [dbo].[NOMINAL_TRAMA] t ON p.Id_Personal = t.Id_Personal
                WHERE t.Fecha_Atencion >= '2025-01-01' 
                  AND p.Numero_Documento_Personal IS NOT NULL
            """
            legacy_rows = mssql_db.execute(text(query)).fetchall()
            
            # Mapear a diccionarios para facilitar comparación
            legacy_list = []
            for r in legacy_rows:
                legacy_list.append({
                    "id_personal": r[0],
                    "type_doc": r[1],
                    "doc": r[2].strip() if r[2] else "",
                    "paterno": r[3].strip() if r[3] else "",
                    "materno": r[4].strip() if r[4] else "",
                    "names": r[5].strip() if r[5] else "",
                    "dob": r[6],
                    "id_profesion": r[7],
                    "id_colegio": r[8],
                    "col_num": r[9]
                })

            count = 0
            added_docs = set()
            
            for (codpsal, prof_name), m_row in unique_profs.items():
                best_match = None
                best_score = 0.0
                
                # Buscar en la lista de profesionales legados
                for lp in legacy_list:
                    score = match_professional(lp, codpsal, prof_name)
                    if score > best_score:
                        best_score = score
                        best_match = lp
                
                if best_score >= 0.5 and best_match:
                    # Encontrado por DNI o tokens de nombre
                    nr_doc = best_match["doc"]
                    t_doc = best_match["type_doc"]
                    ap_pat = best_match["paterno"]
                    ap_mat = best_match["materno"]
                    names = best_match["names"]
                    col_num = best_match["col_num"]
                    id_prof = best_match["id_profesion"]
                else:
                    # No encontrado, crear localmente con DNI temporal
                    nr_doc = codpsal if (codpsal.isdigit() and len(codpsal) >= 8) else f"TEMP-{codpsal}"
                    t_doc = 1
                    # Dividir el nombre completo en partes estimadas
                    name_parts = prof_name.strip().split()
                    if len(name_parts) >= 3:
                        ap_pat = name_parts[0]
                        ap_mat = name_parts[1]
                        names = " ".join(name_parts[2:])
                    elif len(name_parts) == 2:
                        ap_pat = name_parts[0]
                        ap_mat = ""
                        names = name_parts[1]
                    else:
                        ap_pat = prof_name
                        ap_mat = ""
                        names = "N/A"
                    col_num = None
                    id_prof = "01"
                
                if nr_doc not in added_docs:
                    doc_type = int(t_doc) if t_doc and int(t_doc) in [1, 2, 3, 4, 5, 6] else 1
                    prof_id = id_prof.strip() if id_prof else '01'
                    
                    # Validar profesion en BD
                    prof_exist = mysql_db.query(Profesion).filter_by(id_profesion=prof_id).first()
                    if not prof_exist:
                        prof_id = '01'
                        
                    prof = Professional(
                        nombres=names.upper(),
                        apellido_paterno=ap_pat.upper(),
                        apellido_materno=ap_mat.upper(),
                        id_tipo_documento=doc_type,
                        numero_documento=nr_doc,
                        id_profesion=prof_id,
                        numero_colegiatura=col_num.strip() if col_num else None,
                        activo=True
                    )
                    mysql_db.add(prof)
                    added_docs.add(nr_doc)
                    count += 1
            
            mysql_db.commit()
            print(f"ETL: Se cargaron y habilitaron {count} profesionales basados en el archivo de mapeo.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar profesionales: {e}")
        finally:
            mysql_db.close()
            mssql_db.close()

    @classmethod
    def sync_professional_services(cls):
        """Pobla la relación profesional_servicios basándose exactamente en mapeo_profesional_servicio.txt"""
        mysql_db = SessionLocal()
        try:
            print("ETL: Sincronizando relaciones Profesional-Servicio basadas en mapeo...")
            # 1. Truncar relaciones
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM profesional_servicios"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            # 2. Cargar mapeos
            mappings = cls._load_mapping_file()
            
            # Cargar locales en memoria para buscar rápido
            local_profs = mysql_db.query(Professional).all()
            local_services = mysql_db.query(Service).all()
            
            count = 0
            added_pairs = set()
            for m in mappings:
                # Encontrar servicio
                target_serv = m["servicio"]
                cleaned_target_serv = target_serv.strip().upper()
                if cleaned_target_serv.startswith("CONSULTA EXTERNA -"):
                    cleaned_target_serv = cleaned_target_serv.replace("CONSULTA EXTERNA -", "").strip()
                
                srv = None
                # Paso 1: Búsqueda exacta
                for ls in local_services:
                    if ls.nombre == cleaned_target_serv:
                        srv = ls
                        break
                # Paso 2: Búsqueda aproximada si no hay exacta
                if not srv:
                    for ls in local_services:
                        if match_service_name(ls.nombre, target_serv):
                            srv = ls
                            break
                
                # Encontrar profesional
                target_cod = m["codpsal"]
                target_name = m["profecional"]
                prof = None
                for lp in local_profs:
                    # Coincidencia por DNI
                    if target_cod.isdigit() and len(target_cod) >= 8:
                        if lp.numero_documento == target_cod:
                            prof = lp
                            break
                    # O por DNI temporal
                    elif lp.numero_documento == f"TEMP-{target_cod}":
                        prof = lp
                        break
                    # O por similitud de nombre
                    else:
                        full_lp = normalize_string(f"{lp.apellido_paterno} {lp.apellido_materno} {lp.nombres}")
                        full_t = normalize_string(target_name)
                        if full_lp == full_t or full_t in full_lp or full_lp in full_t:
                            prof = lp
                            break
                
                if prof and srv:
                    pair = (prof.id, srv.id)
                    if pair not in added_pairs:
                        db_rel = ProfessionalService(id_profesional=prof.id, id_servicio=srv.id)
                        mysql_db.add(db_rel)
                        added_pairs.add(pair)
                        count += 1
                else:
                    print(f"ETL: Advertencia - No se pudo relacionar profesional '{target_name}' con servicio '{target_serv}'")

            mysql_db.commit()
            print(f"ETL: Se establecieron {count} relaciones profesionales-servicios basadas en el archivo.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar relaciones profesional-servicio: {e}")
        finally:
            mysql_db.close()

    @classmethod
    def sync_patients(cls, limit: int = 1000):
        """Sincroniza y filtra pacientes que registran atenciones con los médicos y servicios autorizados."""
        mysql_db = SessionLocal()
        mssql_db = MssqlSessionLocal()
        try:
            print("ETL: Sincronizando y depurando Pacientes...")
            # 1. Truncar pacientes locales
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM pacientes"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            # 2. Obtener códigos UPS y DNI de profesionales cargados localmente (excluyendo temporales/autogenerados)
            local_ups = []
            for s in mysql_db.query(Service).all():
                if s.codigo_ups and not s.codigo_ups.startswith("UPS-"):
                    code = s.codigo_ups
                    if code.startswith("T-"):
                        code = code[2:]
                    local_ups.append(code)
            local_ups = list(set(local_ups))
            local_dnis = [p.numero_documento for p in mysql_db.query(Professional).all() if p.numero_documento and not p.numero_documento.startswith("TEMP-")]

            if not local_ups or not local_dnis:
                print("ETL: No hay servicios o profesionales locales válidos para filtrar pacientes. Omitiendo.")
                return

            ups_list_str = ", ".join(f"'{u}'" for u in local_ups)
            dnis_list_str = ", ".join(f"'{d}'" for d in local_dnis)

            # 3. Consultar pacientes legados con atenciones asociadas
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
                INNER JOIN [dbo].[MAESTRO_PERSONAL] pers ON t.Id_Personal = pers.Id_Personal
                WHERE t.Id_Ups IN ({ups_list_str})
                  AND pers.Numero_Documento_Personal IN ({dnis_list_str})
                  AND t.Fecha_Atencion >= '2020-01-01'
                  AND mp.Id_Tipo_Documento_Paciente <> 5
                  AND mp.Numero_Documento_Paciente NOT LIKE '%[a-zA-Z]%'
                  AND mp.Numero_Documento_Paciente IS NOT NULL
                  AND LEN(TRIM(mp.Numero_Documento_Paciente)) >= 7
            """
            rows = mssql_db.execute(text(query)).fetchall()
            print(f"ETL: Se encontraron {len(rows)} pacientes con atenciones para los médicos y especialidades cargados.")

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
                        id_financiador=2 # Por defecto Particular
                    )
                    mysql_db.add(pat)
                    count += 1
            mysql_db.commit()
            print(f"ETL: Se agregaron {count} nuevos pacientes al catálogo local.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar pacientes: {e}")
        finally:
            mysql_db.close()
            mssql_db.close()
