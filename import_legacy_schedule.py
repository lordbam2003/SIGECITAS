import datetime
import re
import unicodedata
import pymysql
from sqlalchemy import text
from app.database import SessionLocal
from app.models.professional import Professional, ProfessionalService
from app.models.appointment import Service, ProgramacionTurno

# Mapeo manual de equivalencias de servicios legacy
LEGACY_SERVICE_MAPPING = {
    "OBS. MATERNO PRENATAL": "OBSTETRICIA",
    "MATERNO PRENATAL": "OBSTETRICIA",
    "OBS. PLANIFICACION FAMILIAR": "PLANIFICACION FAMILIAR",
    "ODONTOLOGIA": "ODONTOLOGIA GENERAL",
    "ODONTOPEDIATRIA": "ODONTOLOGIA PEDIATRICA",
    "CIRUGIA GENERAL": "CIRUGIA",
    "TRAUMATOLOGIA Y ORTOPEDIA": "TRAUMATOLOGIA",
    "METAXENICAS (BARTONELA,LEISHMANIA,DENGUE..)": "ENFERMEDADES METAXENICAS Y OTRAS TRANSMITIDAS POR VECTORES",
    "TAMIZAJE NEONATAL": "TAMIZAJE",
    "TAMIZAJE": "TAMIZAJE",
    "ECOGRAFIA": "ULTRASONOGRAFÍA",
    "OBS. PROCETS": "OBSTETRICIA",
    "CANCER GINECOLOGICO": "GINECOLOGIA",
    "CERTIFICACION DE DISCAPACIDAD": "CERTIFICADO DE DISCAPACIDAD",
    "CERTIFICADO DE DISCAPACIDAD": "CERTIFICADO DE DISCAPACIDAD",
    "ECOGRAFIA GINECO-OBSTETRICA": "ECOGRAFIA OBSTETRICA",
    "ECOGRAFIA OBSTETRICA": "ECOGRAFIA OBSTETRICA"
}

def normalize_words(name: str) -> set:
    if not name:
        return set()
    # Normalize unicode to strip accents/special characters
    name = unicodedata.normalize('NFKD', name).encode('ASCII', 'ignore').decode('utf-8')
    return set(w for w in re.findall(r'\w+', name.upper()) if len(w) > 2)

def find_local_service(legacy_name: str, local_services) -> Service:
    cleaned = legacy_name.upper().replace("CONSULTA EXTERNA -", "").strip()
    
    # 1. Aplicar mapeo de equivalencias
    mapped_name = LEGACY_SERVICE_MAPPING.get(cleaned)
    if mapped_name:
        cleaned = mapped_name.upper()
        
    # 2. Match exacto del nombre limpio
    for s in local_services:
        if s.nombre.upper() == cleaned:
            return s
            
    # 3. Match exacto por conjunto de palabras
    legacy_words = normalize_words(cleaned)
    for s in local_services:
        local_words = normalize_words(s.nombre)
        if legacy_words == local_words:
            return s
            
    # 4. Match por solapamiento parcial (>= 2 palabras en común)
    for s in local_services:
        local_words = normalize_words(s.nombre)
        common = legacy_words.intersection(local_words)
        if len(common) >= 2:
            return s
            
    return None

def find_local_professional(legacy_name: str, codpsal: str, local_professionals) -> Professional:
    # 1. Match por DNI exacto
    if codpsal and len(codpsal) >= 8 and codpsal.isdigit():
        for p in local_professionals:
            if p.numero_documento == codpsal:
                return p
                
    # 2. Match por conjunto de palabras exacto en el nombre
    legacy_words = normalize_words(legacy_name)
    for p in local_professionals:
        local_full_name = f"{p.nombres} {p.apellido_paterno} {p.apellido_materno}"
        local_words = normalize_words(local_full_name)
        if legacy_words == local_words:
            return p
            
    # 3. Match por solapamiento parcial (>= 3 palabras en común)
    for p in local_professionals:
        local_full_name = f"{p.nombres} {p.apellido_paterno} {p.apellido_materno}"
        local_words = normalize_words(local_full_name)
        common = legacy_words.intersection(local_words)
        if len(common) >= 3:
            return p
            
    return None

def ensure_custom_services(db):
    print("Verificando existencia de servicios especiales en MySQL...")
    custom_services = [
        {"nombre": "TAMIZAJE", "codigo": "UPS-5", "sexo": None, "edad_min": None, "edad_max": None},
        {"nombre": "CERTIFICADO DE DISCAPACIDAD", "codigo": "302201-D", "sexo": None, "edad_min": None, "edad_max": None},
        {"nombre": "ECOGRAFIA OBSTETRICA", "codigo": "410108-OB", "sexo": "F", "edad_min": 11, "edad_max": None}
    ]
    for s_info in custom_services:
        exist = db.query(Service).filter_by(nombre=s_info["nombre"]).first()
        if not exist:
            # Asegurar que el código no colisione con otro idéntico
            code_exist = db.query(Service).filter_by(codigo_ups=s_info["codigo"]).first()
            if code_exist:
                print(f"Advertencia: El código '{s_info['codigo']}' ya está en uso por '{code_exist.nombre}'.")
                continue
                
            new_srv = Service(
                codigo_ups=s_info["codigo"],
                nombre=s_info["nombre"],
                requiere_referencia=True,
                autorizacion_primera_atencion=False,
                sexo_permitido=s_info["sexo"],
                edad_minima=s_info["edad_min"],
                edad_maxima=s_info["edad_max"],
                activo=True
            )
            db.add(new_srv)
            db.commit()
            print(f"Servicio especial CREADO: '{s_info['nombre']}' con código '{s_info['codigo']}'")

def main():
    print("======================================================================")
    print("  IMPORTADOR DE PROGRAMACIÓN DE TURNOS DESDE YII2 A CE")
    print("======================================================================")

    # 1. Conexión a la base de datos Yii2
    try:
        yii_conn = pymysql.connect(
            host="172.30.4.21",
            port=3306,
            user="ce",
            password="$erverHQ2021",
            database="ce",
            connect_timeout=10
        )
        print("Conexión con base de datos Yii2 establecida con éxito.")
    except Exception as e:
        print(f"ERROR: No se pudo conectar a la base de datos de Yii2: {e}")
        return

    local_db = SessionLocal()
    try:
        # Asegurar servicios especiales antes de mapear
        ensure_custom_services(local_db)
        
        # Obtener catálogos locales en memoria
        local_services = local_db.query(Service).all()
        local_professionals = local_db.query(Professional).all()
        print(f"Cargados en memoria: {len(local_services)} servicios y {len(local_professionals)} profesionales locales.")
        
        # Obtener relaciones existentes para evitar duplicaciones
        existing_relations = set(
            (r.id_profesional, r.id_servicio) 
            for r in local_db.query(ProfessionalService).all()
        )
        
        # 2. Extraer turnos futuros desde Yii2
        print("\nConsultando turnos futuros en Yii2...")
        query = """
            SELECT t.id_ser, t.id_prf, t.servicio, t.profecional, t.turno, t.max AS cupos_totales, t.total AS cupos_reservados, t.f AS fecha, p.codpsal AS dni_profesional
            FROM turnos_next_day_t t
            INNER JOIN personal p ON t.id_prf = p.id
            WHERE t.f > CURDATE()
        """
        
        yii_records = []
        with yii_conn.cursor() as cursor:
            cursor.execute(query)
            cols = [desc[0] for desc in cursor.description]
            for row in cursor.fetchall():
                yii_records.append(dict(zip(cols, row)))
        
        print(f"Se encontraron {len(yii_records)} programaciones futuras en Yii2.")
        
        # 3. Limpiar tabla de programación de turnos y citas dependientes localmente
        print("\nLimpiando tablas de programación de turnos y citas locales...")
        local_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        local_db.execute(text("DELETE FROM citas"))
        local_db.execute(text("DELETE FROM programacion_turnos"))
        local_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        local_db.commit()
        print("Tablas de programación y citas limpiadas exitosamente.")

        # 4. Mapear e importar
        success_count = 0
        warning_count = 0
        relation_created_count = 0
        
        for idx, rec in enumerate(yii_records):
            legacy_srv_name = rec["servicio"]
            legacy_prof_name = rec["profecional"]
            codpsal = rec["dni_profesional"]
            fecha = rec["fecha"]
            turno_name = rec["turno"].strip().upper()
            cupos_totales = int(rec["cupos_totales"]) if rec["cupos_totales"] else 16
            cupos_reservados = int(rec["cupos_reservados"]) if rec["cupos_reservados"] else 0
            
            # Buscar mapeo
            local_srv = find_local_service(legacy_srv_name, local_services)
            local_prof = find_local_professional(legacy_prof_name, codpsal, local_professionals)
            
            if not local_srv:
                print(f"ADVERTENCIA [{idx+1}]: No se pudo mapear el servicio '{legacy_srv_name}'")
                warning_count += 1
                continue
                
            if not local_prof:
                print(f"ADVERTENCIA [{idx+1}]: No se pudo mapear el profesional '{legacy_prof_name}' (DNI: {codpsal})")
                warning_count += 1
                continue
                
            # Validar y crear la relación en profesional_servicios si no existe
            rel_key = (local_prof.id, local_srv.id)
            if rel_key not in existing_relations:
                db_rel = ProfessionalService(id_profesional=local_prof.id, id_servicio=local_srv.id)
                local_db.add(db_rel)
                local_db.commit()
                existing_relations.add(rel_key)
                relation_created_count += 1
                print(f"Relación CREADA dinámicamente: {local_prof.nombres} {local_prof.apellido_paterno} -> {local_srv.nombre}")
            
            # Formatear el turno y sus horas
            if "TAR" in turno_name:
                h_ini = datetime.time(13, 0, 0)
                h_fin = datetime.time(18, 0, 0)
                turno_code = "TARDE"
            else:
                h_ini = datetime.time(8, 0, 0)
                h_fin = datetime.time(13, 0, 0)
                turno_code = "MAÑANA"
                
            # Calcular intervalo de minutos dinámico
            if cupos_totales > 0:
                intervalo = max(5, min(30, int(300 / cupos_totales)))
            else:
                intervalo = 15
                
            cupos_disponibles = max(0, cupos_totales - cupos_reservados)
            
            # Crear y agregar la programación
            prog = ProgramacionTurno(
                id_profesional=local_prof.id,
                id_servicio=local_srv.id,
                fecha=fecha,
                hora_inicio=h_ini,
                hora_fin=h_fin,
                cupos_totales=cupos_totales,
                cupos_disponibles=cupos_disponibles,
                intervalo_minutos=intervalo,
                estado="ACTIVO",
                turno=turno_code
            )
            local_db.add(prog)
            success_count += 1
            
            if success_count % 100 == 0:
                local_db.commit()
                print(f"Importados {success_count} turnos...")
                
        local_db.commit()
        
        print("\n======================================================================")
        print("  PROCESO DE IMPORTACIÓN DE PROGRAMACIÓN FINALIZADO")
        print("======================================================================")
        print(f"  Total registros procesados desde Yii2: {len(yii_records)}")
        print(f"  Programaciones cargadas exitosamente:  {success_count}")
        print(f"  Registros no mapeados (omitidos):     {warning_count}")
        print(f"  Relaciones médico-servicio creadas:   {relation_created_count}")
        print("======================================================================")

    except Exception as e:
        local_db.rollback()
        print(f"\nPROCESO FALLIDO POR ERROR: {e}")
    finally:
        local_db.close()
        yii_conn.close()

if __name__ == "__main__":
    main()
