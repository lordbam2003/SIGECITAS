import socket
from app.config import settings

class PrinterService:
    # Comandos ESC/POS básicos
    INIT = b'\x1b@'
    ALIGN_LEFT = b'\x1ba\x00'
    ALIGN_CENTER = b'\x1ba\x01'
    ALIGN_RIGHT = b'\x1ba\x02'
    EMPHASIS_ON = b'\x1bE\x01'
    EMPHASIS_OFF = b'\x1bE\x00'
    DOUBLE_SIZE = b'\x1d!\x11' # Ancho y alto doble (2,2)
    REGULAR_SIZE = b'\x1d!\x00' # Tamaño regular (1,1)
    FEED_AND_CUT = b'\n\n\n\n\x1dV\x42\x00' # Alimentar y cortar

    @staticmethod
    def send_to_printer(raw_bytes: bytes) -> bool:
        """Envía bytes directos de impresión ESC/POS a la ticketera de red."""
        from app.database import SessionLocal
        from app.models.tracking import SystemConfig
        
        enabled = True
        ip = settings.PRINTER_IP
        port = settings.PRINTER_PORT
        
        try:
            db = SessionLocal()
            try:
                cfg_enable = db.query(SystemConfig).filter_by(clave="ENABLE_TICKET_PRINTING").first()
                if cfg_enable:
                    enabled = cfg_enable.valor.strip().lower() in ("true", "1", "yes")
                
                if not enabled:
                    print("Impresión: Omitida (Deshabilitada en configuraciones del sistema).")
                    return True
                    
                cfg_ip = db.query(SystemConfig).filter_by(clave="PRINTER_IP").first()
                if cfg_ip:
                    ip = cfg_ip.valor.strip()
                    
                cfg_port = db.query(SystemConfig).filter_by(clave="PRINTER_PORT").first()
                if cfg_port:
                    port = int(cfg_port.valor.strip())
            finally:
                db.close()
        except Exception as e:
            print(f"Impresión: Error al resolver configuraciones dinámicas desde BD, usando defaults: {e}")
        
        try:
            # Crear socket TCP
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(5.0) # Timeout de 5 segundos
                sock.connect((ip, port))
                sock.sendall(raw_bytes)
                print(f"Impresión: Enviados {len(raw_bytes)} bytes a la ticketera en {ip}:{port}.")
                return True
        except Exception as e:
            print(f"Impresión: Error al conectar o enviar a la ticketera en {ip}:{port} - {e}")
            return False

    @classmethod
    def print_archive_ticket(cls, ticket_data: dict) -> bool:
        """
        Formatea e imprime un ticket de extracción física para Archivo.
        Estructura basada en la lógica heredada de HelloController.php.
        """
        # Abreviar el servicio (ej. "CONSULTA EXTERNA - PEDIATRIA" -> "PEDIATRIA")
        ups_atc = ticket_data.get("ups_atc", "")
        short_service = ups_atc
        if len(ups_atc) > 18:
            short_service = ups_atc[18:] # substr($row['ups_atc'], 18)

        # Iniciar buffer de impresión
        buf = bytearray()
        buf.extend(cls.INIT)
        buf.extend(cls.ALIGN_CENTER)
        
        # HCL en tamaño doble y negrita
        buf.extend(cls.DOUBLE_SIZE)
        buf.extend(cls.EMPHASIS_ON)
        buf.extend(f"HCL: {ticket_data.get('hcl', 'N/A')}\n".encode('latin-1', 'ignore'))
        
        # Fecha de atención
        buf.extend(f"FECHA ATC: {ticket_data.get('fecha_atencion', 'N/A')}\n".encode('latin-1', 'ignore'))
        
        # Turno si aplica
        turno = ticket_data.get("turno", "")
        if turno:
            buf.extend(f"TURNO: {turno}\n".encode('latin-1', 'ignore'))
            
        # Servicio
        buf.extend(f"SERV: {short_service}\n".encode('latin-1', 'ignore'))
        
        # Médico y Paciente en tamaño regular
        buf.extend(cls.REGULAR_SIZE)
        buf.extend(f"MED: {ticket_data.get('prof_name', 'N/A')}\n".encode('latin-1', 'ignore'))
        buf.extend(cls.EMPHASIS_OFF)
        buf.extend(f"PX: {ticket_data.get('full_name', 'N/A')}\n".encode('latin-1', 'ignore'))
        
        # Número de Orden
        orden = ticket_data.get("orden", 0)
        if orden and int(orden) > 0:
            buf.extend(cls.EMPHASIS_ON)
            buf.extend(f"NRO. ORDEN: {orden}\n".encode('latin-1', 'ignore'))
            buf.extend(cls.EMPHASIS_OFF)

        # Última atención e información histórica de retornos
        last_atc_ups = ticket_data.get("last_atc_ups")
        last_atc_date = ticket_data.get("last_atc_date")
        date_return = ticket_data.get("date_return")
        
        if last_atc_ups and last_atc_date:
            buf.extend(cls.EMPHASIS_ON)
            buf.extend(b"ULTIMA ATC. CE: \n")
            buf.extend(cls.EMPHASIS_OFF)
            buf.extend(f"{last_atc_ups} - {last_atc_date}\n".encode('latin-1', 'ignore'))
            
        if date_return:
            buf.extend(cls.EMPHASIS_ON)
            buf.extend(f"FECHA RETORNO: {date_return}\n".encode('latin-1', 'ignore'))
            buf.extend(cls.EMPHASIS_OFF)
            
        # Alertas de alta / Hospitalizaciones
        ups_egreso = ticket_data.get("ups_egreso")
        date_egreso = ticket_data.get("date_egreso")
        if ups_egreso:
            buf.extend(cls.EMPHASIS_ON)
            buf.extend(b"HOSPITALIZADO:\n")
            buf.extend(cls.EMPHASIS_OFF)
            short_egreso = ups_egreso[15:] if len(ups_egreso) > 15 else ups_egreso
            buf.extend(f"{short_egreso} - {date_egreso or ''}\n".encode('latin-1', 'ignore'))

        # Indicador de paciente nuevo o actualizado hoy
        if ticket_data.get("is_new") == 'Y':
            buf.extend(cls.EMPHASIS_ON)
            buf.extend(b"CREADO HOY\n")
            buf.extend(cls.EMPHASIS_OFF)
        elif ticket_data.get("is_updated") == 'Y':
            buf.extend(cls.EMPHASIS_ON)
            buf.extend(b"ACTUALIZADO HOY\n")
            buf.extend(cls.EMPHASIS_OFF)

        # Pie de página y corte
        buf.extend(b" -- REINGENIERIA HIS 2026 -- \n")
        buf.extend(cls.FEED_AND_CUT)
        
        return cls.send_to_printer(bytes(buf))
