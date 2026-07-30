import os
import csv
from datetime import datetime
from sqlalchemy import text
from app.database import SessionLocal
from app.models.patient import Patient
from app.models.professional import Professional, ProfessionalService
from app.models.appointment import Service

def _get_csv_path(filename: str) -> str:
    # 1. Probar ruta relativa al workspace
    path = os.path.join("app", "data", filename)
    if os.path.exists(path):
        return path
    # 2. Probar ruta absoluta específica de Lordbam/Ederwaldo
    path = os.path.join("D:/tmp/test_cita/sis_citas/app/data", filename)
    if os.path.exists(path):
        return path
    # 3. Fallback a directorio de pruebas
    path = os.path.join("D:/tmp/test_cita/app/data", filename)
    if os.path.exists(path):
        return path
    raise FileNotFoundError(f"CSV file not found: {filename}")

class EtlService:
    @classmethod
    def sync_services(cls):
        """Sincroniza especialidades/servicios a partir del archivo CSV local."""
        mysql_db = SessionLocal()
        try:
            print("ETL: Iniciando sincronización y depuración de Servicios (CSV)...")
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM servicios"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            csv_path = _get_csv_path("servicios.csv")
            count = 0
            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader)
                for row in reader:
                    if not row:
                        continue
                    srv = Service(
                        id=int(row[0]),
                        codigo_ups=row[1],
                        nombre=row[2],
                        requiere_referencia=bool(int(row[3])) if row[3] else False,
                        autorizacion_primera_atencion=bool(int(row[4])) if row[4] else False,
                        sexo_permitido=row[5] if row[5] else None,
                        edad_minima=int(row[6]) if row[6] else None,
                        edad_maxima=int(row[7]) if row[7] else None,
                        activo=bool(int(row[8])) if row[8] else True
                    )
                    mysql_db.add(srv)
                    count += 1
            mysql_db.commit()
            print(f"ETL: Se cargaron y habilitaron {count} servicios locales basados en el archivo CSV.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar servicios: {e}")
            raise e
        finally:
            mysql_db.close()

    @classmethod
    def sync_professionals(cls):
        """Sincroniza profesionales/médicos a partir del archivo CSV local."""
        mysql_db = SessionLocal()
        try:
            print("ETL: Iniciando sincronización y depuración de Profesionales (CSV)...")
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM profesionales"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            # Cargar profesiones existentes para prevenir fallos de Clave Foránea (FK 1452)
            from app.models.professional import Profesion
            existing_profesiones = {p.id_profesion for p in mysql_db.query(Profesion.id_profesion).all()}

            csv_path = _get_csv_path("profesionales.csv")
            count = 0
            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader)
                for row in reader:
                    if not row:
                        continue
                    prof_code = row[6].strip() if row[6] else "01"
                    if prof_code not in existing_profesiones:
                        # Crear automáticamente la profesión faltante para mantener integridad FK
                        new_prof = Profesion(
                            id_profesion=prof_code,
                            descripcion_profesion=f"PROFESIONAL SALUD ({prof_code})",
                            id_colegio="00"
                        )
                        mysql_db.add(new_prof)
                        mysql_db.commit()
                        existing_profesiones.add(prof_code)

                    p = Professional(
                        id=int(row[0]),
                        nombres=row[1],
                        apellido_paterno=row[2],
                        apellido_materno=row[3],
                        id_tipo_documento=int(row[4]),
                        numero_documento=row[5],
                        id_profesion=prof_code,
                        numero_colegiatura=row[7] if row[7] else None,
                        activo=bool(int(row[8])) if row[8] else True
                    )
                    mysql_db.add(p)
                    count += 1
            mysql_db.commit()
            print(f"ETL: Se cargaron y habilitaron {count} profesionales basados en el archivo CSV.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar profesionales: {e}")
            raise e
        finally:
            mysql_db.close()

    @classmethod
    def sync_patients(cls, limit: int = 1000):
        """Sincroniza pacientes a partir del archivo CSV local."""
        mysql_db = SessionLocal()
        try:
            print("ETL: Sincronizando y depurando Pacientes (CSV)...")
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM pacientes"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            csv_path = _get_csv_path("pacientes.csv")
            count = 0
            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader)
                for row in reader:
                    if not row:
                        continue
                    dob = datetime(1990, 1, 1).date()
                    if row[7] and row[7].strip():
                        try:
                            dob = datetime.strptime(row[7].strip(), "%Y-%m-%d").date()
                        except ValueError:
                            dob = datetime(1990, 1, 1).date()

                    pat = Patient(
                        id=int(row[0]),
                        nro_historia_clinica=row[1] if row[1] else f"H-{row[3]}",
                        id_tipo_documento=int(row[2]) if row[2] else 1,
                        numero_documento=row[3],
                        nombres=row[4] if row[4] else "S/N",
                        apellido_paterno=row[5] if row[5] else "S/A",
                        apellido_materno=row[6] if row[6] else "",
                        fecha_nacimiento=dob,
                        sexo=row[8] if row[8] else "M",
                        grupo_sanguineo=row[9] if row[9] else None,
                        factor_rh=row[10] if row[10] else None,
                        domicilio_actual=row[11] if row[11] else None,
                        domicilio_procedencia=row[12] if row[12] else None,
                        telefono=row[13] if row[13] else None,
                        numero_seguro=row[14] if row[14] else None,
                        id_financiador=int(row[15]),
                        estado_civil=row[16] if row[16] else None,
                        grado_instruccion=row[17] if row[17] else None,
                        ocupacion=row[18] if row[18] else None,
                        religion=row[19] if row[19] else None,
                        acompanante_nombre=row[20] if row[20] else None,
                        acompanante_dni=row[21] if row[21] else None,
                        id_ipress=row[22] if row[22] else None,
                        categoria_ipress=row[23] if row[23] else None
                    )
                    mysql_db.add(pat)
                    count += 1
            mysql_db.commit()
            print(f"ETL: Se agregaron {count} nuevos pacientes al catálogo local.")
        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar pacientes: {e}")
            raise e
        finally:
            mysql_db.close()

    @classmethod
    def sync_professional_services(cls):
        """Pobla la relación profesional_servicios basándose en relaciones_ultimo_ano.csv y desactiva los que no tienen relación."""
        mysql_db = SessionLocal()
        try:
            print("ETL: Sincronizando relaciones Profesional-Servicio basadas en mapeo CSV...")
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            mysql_db.execute(text("DELETE FROM profesional_servicios"))
            mysql_db.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            mysql_db.commit()

            csv_path = _get_csv_path("relaciones_ultimo_ano.csv")
            
            # Cargar locales en memoria para mapear rápidamente
            local_profs = {p.numero_documento: p.id for p in mysql_db.query(Professional).all()}
            local_services = {s.codigo_ups: s.id for s in mysql_db.query(Service).all()}

            count = 0
            added_pairs = set()

            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader)
                for row in reader:
                    if not row or len(row) < 2:
                        continue
                    dni_prof = row[0].strip()
                    code_ups = row[1].strip()

                    prof_id = local_profs.get(dni_prof)
                    srv_id = local_services.get(code_ups)

                    if prof_id and srv_id:
                        pair = (prof_id, srv_id)
                        if pair not in added_pairs:
                            db_rel = ProfessionalService(id_profesional=prof_id, id_servicio=srv_id)
                            mysql_db.add(db_rel)
                            added_pairs.add(pair)
                            count += 1
                    else:
                        print(f"ETL: Advertencia - No se pudo relacionar profesional '{dni_prof}' con servicio '{code_ups}'")

            mysql_db.commit()
            print(f"ETL: Se establecieron {count} relaciones profesionales-servicios basadas en el archivo.")

            # Desactivar profesionales sin relación
            print("ETL: Desactivando profesionales sin relación...")
            active_prof_ids = {p[0] for p in mysql_db.query(ProfessionalService.id_profesional).all()}
            for p in mysql_db.query(Professional).all():
                should_be_active = p.id in active_prof_ids
                if p.activo != should_be_active:
                    p.activo = should_be_active
                    mysql_db.add(p)

            # Desactivar servicios sin relación
            print("ETL: Desactivando servicios sin relación...")
            active_serv_ids = {s[0] for s in mysql_db.query(ProfessionalService.id_servicio).all()}
            for s in mysql_db.query(Service).all():
                should_be_active = s.id in active_serv_ids
                if s.activo != should_be_active:
                    s.activo = should_be_active
                    mysql_db.add(s)

            mysql_db.commit()
            print("ETL: Desactivación de huérfanos completada.")

        except Exception as e:
            mysql_db.rollback()
            print(f"ETL: Error al sincronizar relaciones profesional-servicio: {e}")
            raise e
        finally:
            mysql_db.close()
