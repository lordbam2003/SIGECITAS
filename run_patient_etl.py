import sys
import time
from sqlalchemy import create_engine, text
from app.config import settings

def print_progress_bar(iteration, total, prefix='', suffix='', decimals=1, length=40, fill='#'):
    """Dibuja una barra de progreso de texto simple y limpia en la consola."""
    percent = ("{0:." + str(decimals) + "f}").format(100 * (iteration / float(total)))
    filled_length = int(length * iteration // total)
    bar = fill * filled_length + '-' * (length - filled_length)
    sys.stdout.write(f'\r{prefix} |{bar}| {percent}% {suffix}')
    sys.stdout.flush()
    if iteration == total:
        print()

def run_etl():
    print("=== INICIANDO ETL DE PACIENTES POR BLOQUES ===")
    
    mssql_engine = create_engine(settings.mssql_url)
    mysql_engine = create_engine(settings.mysql_url)

    # 1. Contar el total de pacientes calificados en SQL Server
    print("Contando total de pacientes calificados en SQL Server...")
    count_query = text("""
        SELECT COUNT(mp.Id_Paciente)
        FROM [dbo].[MAESTRO_PACIENTE] mp
        WHERE EXISTS (
            SELECT 1 FROM [dbo].[NOMINAL_TRAMA] t 
            WHERE t.Id_Paciente = mp.Id_Paciente AND t.Fecha_Atencion >= '2020-01-01'
        )
          AND mp.Id_Tipo_Documento_Paciente <> 5
          AND mp.Numero_Documento_Paciente NOT LIKE '%[a-zA-Z]%'
          AND mp.Numero_Documento_Paciente IS NOT NULL
          AND LEN(TRIM(mp.Numero_Documento_Paciente)) >= 7
    """)
    
    with mssql_engine.connect() as conn:
        total_patients = conn.execute(count_query).fetchone()[0]
    
    print(f"Total de pacientes calificados para migrar: {total_patients}")
    if total_patients == 0:
        print("No hay pacientes calificados para migrar.")
        return

    # Lotes de lectura y escritura
    chunk_size = 2000
    inserted = 0
    skipped = 0
    start_time = time.time()

    # Query principal paginada compatible con SQL Server 2005 (usando ROW_NUMBER)
    paged_query = text("""
        WITH PagedPatients AS (
            SELECT 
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
                ROW_NUMBER() OVER (ORDER BY mp.Id_Paciente) AS RowNum
            FROM [dbo].[MAESTRO_PACIENTE] mp
            WHERE EXISTS (
                SELECT 1 FROM [dbo].[NOMINAL_TRAMA] t 
                WHERE t.Id_Paciente = mp.Id_Paciente AND t.Fecha_Atencion >= '2020-01-01'
            )
              AND mp.Id_Tipo_Documento_Paciente <> 5
              AND mp.Numero_Documento_Paciente NOT LIKE '%[a-zA-Z]%'
              AND mp.Numero_Documento_Paciente IS NOT NULL
              AND LEN(TRIM(mp.Numero_Documento_Paciente)) >= 7
        )
        SELECT * FROM PagedPatients WHERE RowNum BETWEEN :start AND :end
    """)

    # Query para inserción masiva en MySQL
    insert_query = text("""
        INSERT IGNORE INTO pacientes (
            nro_historia_clinica, id_tipo_documento, numero_documento,
            nombres, apellido_paterno, apellido_materno,
            fecha_nacimiento, sexo, domicilio_actual,
            domicilio_procedencia, id_financiador, created_at, updated_at
        ) VALUES (
            :nro_historia_clinica, :id_tipo_documento, :numero_documento,
            :nombres, :apellido_paterno, :apellido_materno,
            :fecha_nacimiento, :sexo, :domicilio_actual,
            :domicilio_procedencia, :id_financiador, NOW(), NOW()
        )
    """)

    # Inicializar la barra de progreso
    print_progress_bar(0, total_patients, prefix='Progreso:', suffix='Completado', length=40)

    # 2. Ciclo de procesamiento en bloques
    for offset in range(1, total_patients + 1, chunk_size):
        start_row = offset
        end_row = min(offset + chunk_size - 1, total_patients)
        
        # Cargar bloque desde SQL Server
        with mssql_engine.connect() as conn:
            rows = conn.execute(paged_query, {"start": start_row, "end": end_row}).fetchall()
        
        if not rows:
            break

        # Obtener los DNI del bloque actual para validar duplicados
        dnis_in_chunk = [r[1].strip() for r in rows if r[1]]
        
        if dnis_in_chunk:
            # Buscar cuáles ya existen en MySQL
            placeholders = ",".join([f"'{d}'" for d in dnis_in_chunk])
            with mysql_engine.connect() as mysql_conn:
                existing_dnis = set(
                    row[0] for row in mysql_conn.execute(text(f"SELECT numero_documento FROM pacientes WHERE numero_documento IN ({placeholders})")).fetchall()
                )
        else:
            existing_dnis = set()

        batch = []
        for r in rows:
            t_doc, nr_doc, ap_pat, ap_mat, names, dob, gender, hcl, dom_reniec, dom_decl, _ = r
            nr_doc = nr_doc.strip()

            if nr_doc in existing_dnis:
                skipped += 1
                continue

            # Agregar DNI al set temporal por si viene duplicado en el mismo bloque
            existing_dnis.add(nr_doc)

            # Transformación básica
            doc_type = int(t_doc) if t_doc and int(t_doc) in [1, 2, 3, 4, 6] else 1
            sex = 'M' if gender in ['M', '1'] else 'F'
            if not hcl:
                hcl = f"H-{nr_doc}"

            # Asegurar fecha de nacimiento no nula para registros legacy sin fecha
            dob_val = dob if (dob and str(dob).strip()) else datetime.date(1990, 1, 1)

            # Asegurar longitud de campos
            batch.append({
                "nro_historia_clinica": hcl[:50],
                "id_tipo_documento": doc_type,
                "numero_documento": nr_doc[:30],
                "nombres": (names.strip().upper() if names else "N/A")[:100],
                "apellido_paterno": (ap_pat.strip().upper() if ap_pat else "")[:100],
                "apellido_materno": (ap_mat.strip().upper() if ap_mat else "")[:100],
                "fecha_nacimiento": dob_val,
                "sexo": sex,
                "domicilio_actual": (dom_decl or dom_reniec or "")[:255],
                "domicilio_procedencia": (dom_reniec or "")[:255],
                "id_financiador": 2
            })

        # Insertar lote actual en MySQL
        if batch:
            with mysql_engine.connect() as mysql_conn:
                with mysql_conn.begin() as transaction:
                    try:
                        mysql_conn.execute(insert_query, batch)
                        inserted += len(batch)
                    except Exception as e:
                        transaction.rollback()
                        print(f"\nError al insertar lote en MySQL: {e}")
                        raise e

        # Actualizar la barra de progreso
        processed_count = min(offset + chunk_size - 1, total_patients)
        print_progress_bar(processed_count, total_patients, prefix='Progreso:', suffix=f'Completado ({processed_count}/{total_patients})', length=40)

    # Limpieza final
    elapsed_time = time.time() - start_time
    print(f"\n[OK] ETL finalizado en {elapsed_time:.2f} segundos.")
    print(f"  - Nuevos insertados: {inserted}")
    print(f"  - Omitidos (duplicados): {skipped}")

if __name__ == "__main__":
    run_etl()
