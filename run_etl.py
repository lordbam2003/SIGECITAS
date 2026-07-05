from app.services.etl_service import EtlService

def main():
    print("=== INICIANDO ETL COMPLETO DESDE HISMINSA ===")
    
    # 1. Sincronizar Servicios/Especialidades
    EtlService.sync_services()
    
    # 2. Sincronizar Profesionales
    EtlService.sync_professionals()
    
    # 3. Sincronizar Relaciones Profesional-Servicio
    EtlService.sync_professional_services()
    
    # 4. Sincronizar Pacientes (muestra de prueba de 200 registros)
    EtlService.sync_patients(limit=200)
    
    print("=== ETL FINALIZADO ===")

if __name__ == "__main__":
    main()
