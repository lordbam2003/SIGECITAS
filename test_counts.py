from sqlalchemy import create_engine, text
from app.config import settings

def test_counts():
    engine = create_engine(settings.mssql_url)
    with engine.connect() as conn:
        # 1. Buscar DNI 44335195
        query_dni = text("""
            SELECT mp.Numero_Documento_Paciente, mp.Id_Tipo_Documento_Paciente, COUNT(t.Fecha_Atencion) 
            FROM MAESTRO_PACIENTE mp 
            INNER JOIN NOMINAL_TRAMA t ON mp.Id_Paciente = t.Id_Paciente 
            WHERE mp.Numero_Documento_Paciente = '44335195' 
              AND t.Fecha_Atencion >= '2020-01-01' 
            GROUP BY mp.Numero_Documento_Paciente, mp.Id_Tipo_Documento_Paciente
        """)
        res_dni = conn.execute(query_dni).fetchall()
        print("Busqueda DNI 44335195 en SQL Server:")
        for r in res_dni:
            print(f"  DNI: {r[0]}, Tipo Doc: {r[1]}, Cantidad Atenciones (>=2020): {r[2]}")

        # 2. Contar Total Calificados en SQL Server
        query_total = text("""
            SELECT COUNT(DISTINCT mp.Id_Paciente) 
            FROM MAESTRO_PACIENTE mp 
            INNER JOIN NOMINAL_TRAMA t ON mp.Id_Paciente = t.Id_Paciente 
            WHERE t.Fecha_Atencion >= '2020-01-01' 
              AND mp.Id_Tipo_Documento_Paciente <> 5 
              AND mp.Numero_Documento_Paciente NOT LIKE '%[a-zA-Z]%' 
              AND mp.Numero_Documento_Paciente IS NOT NULL 
              AND LEN(TRIM(mp.Numero_Documento_Paciente)) >= 7
        """)
        total_sql = conn.execute(query_total).fetchone()[0]
        print(f"\nTotal Pacientes Calificados en SQL Server (HISMINSA): {total_sql}")
        
    # 3. Contar total migrado en MySQL
    mysql_engine = create_engine(settings.mysql_url)
    with mysql_engine.connect() as m_conn:
        query_mysql = text("SELECT COUNT(*) FROM pacientes")
        total_mysql = m_conn.execute(query_mysql).fetchone()[0]
        print(f"Total Pacientes Migrados en MySQL: {total_mysql}")

        # Buscar el paciente con DNI 44335195 en MySQL
        query_px_mysql = text("SELECT numero_documento, nombres, apellido_paterno FROM pacientes WHERE numero_documento = '44335195'")
        px_mysql = m_conn.execute(query_px_mysql).fetchall()
        print("Busqueda DNI 44335195 en MySQL:")
        for px in px_mysql:
            print(f"  DNI: {px[0]}, Nombres: {px[1]} {px[2]}")

if __name__ == "__main__":
    test_counts()
