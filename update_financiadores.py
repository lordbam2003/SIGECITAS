import sys
from sqlalchemy import create_engine, text
from app.config import settings

def migrate_financiadores():
    print("Conectando a la base de datos MySQL...")
    engine = create_engine(settings.mysql_url)
    
    with engine.begin() as conn:
        print("Deshabilitando temporalmente el chequeo de llaves foráneas...")
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
        
        # 1. Mover id_financiador viejo a un rango temporal (+100) en las tablas relacionales
        # para evitar colisiones durante la reasignación.
        # Tablas: pacientes, citas, autorizacion_convenios
        print("Desplazando IDs de financiadores en pacientes, citas y convenios...")
        conn.execute(text("UPDATE pacientes SET id_financiador = id_financiador + 100;"))
        conn.execute(text("UPDATE citas SET id_financiador = id_financiador + 100;"))
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = id_financiador + 100;"))
        
        # 2. Limpiar la tabla de financiadores
        print("Limpiando la tabla de financiadores...")
        conn.execute(text("DELETE FROM financiadores;"))
        
        # 3. Insertar los nuevos financiadores según MAESTRO_HIS_FINANCIADOR.sql
        # (ID, Descripcion, Tipo)
        print("Insertando nuevos maestros de financiadores...")
        nuevos_financiadores = [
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
        
        for fid, desc, tipo in nuevos_financiadores:
            conn.execute(
                text("INSERT INTO financiadores (id, descripcion, tipo) VALUES (:id, :desc, :tipo)"),
                {"id": fid, "desc": desc, "tipo": tipo}
            )
            
        # 4. Re-mapear los IDs de los financiadores temporales (+100) en las tablas relacionales
        # al nuevo esquema de IDs oficiales:
        # - Old 1 (SIS) -> New 2 (S.I.S)
        # - Old 2 (Particular) -> New 1 (USUARIO)
        # - Old 3 (SALUDPOL) -> New 8 (SANIDAD PNP)
        # - Old 4 (SOAT) -> New 4 (S.O.A.T)
        # - Old 5 (SANIDAD FAP) -> New 5 (SANIDAD F.A.P)
        # - Old 6 (SANIDAD NAVAL) -> New 6 (SANIDAD NAVAL)
        # - Cualquier otro valor temporal, default a 1 (USUARIO)
        print("Re-mapeando IDs a los nuevos códigos oficiales...")
        
        # Mapeo:
        conn.execute(text("UPDATE pacientes SET id_financiador = 2 WHERE id_financiador = 101;"))
        conn.execute(text("UPDATE pacientes SET id_financiador = 1 WHERE id_financiador = 102;"))
        conn.execute(text("UPDATE pacientes SET id_financiador = 8 WHERE id_financiador = 103;"))
        conn.execute(text("UPDATE pacientes SET id_financiador = 4 WHERE id_financiador = 104;"))
        conn.execute(text("UPDATE pacientes SET id_financiador = 5 WHERE id_financiador = 105;"))
        conn.execute(text("UPDATE pacientes SET id_financiador = 6 WHERE id_financiador = 106;"))
        conn.execute(text("UPDATE pacientes SET id_financiador = 1 WHERE id_financiador > 100;")) # Fallback
        
        conn.execute(text("UPDATE citas SET id_financiador = 2 WHERE id_financiador = 101;"))
        conn.execute(text("UPDATE citas SET id_financiador = 1 WHERE id_financiador = 102;"))
        conn.execute(text("UPDATE citas SET id_financiador = 8 WHERE id_financiador = 103;"))
        conn.execute(text("UPDATE citas SET id_financiador = 4 WHERE id_financiador = 104;"))
        conn.execute(text("UPDATE citas SET id_financiador = 5 WHERE id_financiador = 105;"))
        conn.execute(text("UPDATE citas SET id_financiador = 6 WHERE id_financiador = 106;"))
        conn.execute(text("UPDATE citas SET id_financiador = 1 WHERE id_financiador > 100;")) # Fallback
        
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = 2 WHERE id_financiador = 101;"))
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = 1 WHERE id_financiador = 102;"))
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = 8 WHERE id_financiador = 103;"))
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = 4 WHERE id_financiador = 104;"))
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = 5 WHERE id_financiador = 105;"))
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = 6 WHERE id_financiador = 106;"))
        conn.execute(text("UPDATE autorizaciones_convenio SET id_financiador = 1 WHERE id_financiador > 100;")) # Fallback
        
        print("Habilitando nuevamente el chequeo de llaves foráneas...")
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
        
    print("¡Migración y actualización de financiadores completada con éxito!")

if __name__ == "__main__":
    migrate_financiadores()
