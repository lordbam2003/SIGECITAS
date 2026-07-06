from app.services.etl_service import EtlService
from seed import seed_all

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
    
    # 5. Sembrar roles, usuarios y configuraciones básicas
    print("=== INICIANDO SEMBRADO DE BASE DE DATOS ===")
    seed_all()
    
    print("=== ETL Y SEMBRADO FINALIZADOS ===")

if __name__ == "__main__":
    main()
