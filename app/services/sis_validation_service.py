import httpx
from datetime import datetime

class SisValidationService:
    RENIPRESS_HOSPITAL_QUILLABAMBA = "00002421"

    @classmethod
    async def validate_sis_status(cls, document: str, db=None) -> dict:
        """
        Consulta en tiempo real el webservice del SIS para validar el estado del seguro
        y su adscripción al Hospital Quillabamba.
        Diferencia de forma automática entre DNI regular y contratos temporales (E-XXXXXX).
        """
        doc_clean = document.strip()
        if not doc_clean:
            return {"valid": False, "reason": "Número de documento vacío."}

        # Obtener RENAES local desde SystemConfig o usar fallback
        renaes_local = cls.RENIPRESS_HOSPITAL_QUILLABAMBA
        if db:
            from app.models.tracking import SystemConfig
            try:
                cfg = db.query(SystemConfig).filter_by(clave="RENAES_LOCAL").first()
                if cfg:
                    renaes_local = cfg.valor.strip()
            except Exception:
                pass

        # Determinar si es un caso especial de contrato temporal (comienza con 'E' o similar)
        is_temporal = doc_clean.upper().startswith("E") or (doc_clean.isdigit() and len(doc_clean) > 8)

        if is_temporal:
            # Quitar prefijo 'E-' si lo tiene
            contrato = doc_clean.replace("E-", "").replace("E", "")
            url = f"http://paciente.ue410.pe/index.php?r=sure/search-e&tipoC=E&contrato={contrato}"
        else:
            url = f"http://paciente.ue410.pe/index.php?r=site/info-sis-raw&documento={doc_clean}&type_doc=1"

        print(f"SIS: Consultando URL web: {url}")
        
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                response = await client.get(url)
                if response.status_code != 200:
                    return {"valid": False, "reason": f"Webservice SIS fuera de línea (Status {response.status_code})."}
                
                try:
                    data = response.json()
                except Exception:
                    # Si no es JSON válido (ej. html con error)
                    return {"valid": False, "reason": "El Webservice del SIS retornó un formato no decodificable."}

                # Si es contrato temporal (search-e), a veces la estructura del JSON varía o devuelve directamente los campos
                # Normalizar estructura de respuesta
                detail = data
                if "sis" in data and isinstance(data["sis"], dict) and "detaill" in data["sis"]:
                    detail = data["sis"]["detaill"]

                # Si retorna falso o vacío
                if not detail or detail is False or (isinstance(detail, dict) and "error" in detail):
                    return {"valid": False, "reason": "El documento no figura en el padrón activo del SIS."}

                # Validar campos requeridos
                # Los campos suelen ser: "estado" (ACTIVO/INACTIVO), "renaes" (código IPRESS)
                estado = str(detail.get("estado", "")).strip().upper()
                renaes = str(detail.get("renaes", "")).strip()
                full_name = str(detail.get("full_name", detail.get("nombres", ""))).strip().upper()

                if estado != "ACTIVO":
                    return {"valid": False, "reason": f"El seguro SIS figura como {estado} (No Activo)."}

                if renaes != renaes_local:
                    return {
                        "valid": False, 
                        "reason": f"El paciente tiene SIS ACTIVO, pero está adscrito a otra IPRESS (Código RENAES: {renaes}). Adscripción requerida: {renaes_local}.",
                        "requires_referral": True,
                        "renaes_origen": renaes
                    }

                # Extraer fecha de nacimiento para sincronizar
                fec_nac_str = detail.get("fec_nac") or detail.get("fecha_nacimiento")
                fec_nac = None
                if fec_nac_str:
                    try:
                        # Intentar parsear formatos comunes
                        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                            try:
                                fec_nac = datetime.strptime(fec_nac_str, fmt).date()
                                break
                            except ValueError:
                                continue
                    except Exception:
                        pass

                sexo_str = detail.get("sexo") or detail.get("genero") or detail.get("sex")
                sexo = "F"
                if sexo_str:
                    sexo_str = str(sexo_str).strip().upper()
                    if sexo_str in ("M", "F"):
                        sexo = sexo_str
                    elif sexo_str.startswith("M") or "MAS" in sexo_str:
                        sexo = "M"
                    elif sexo_str.startswith("F") or "FEM" in sexo_str:
                        sexo = "F"

                return {
                    "valid": True,
                    "full_name": full_name,
                    "document": doc_clean,
                    "fec_nac": fec_nac,
                    "sex": sexo,
                    "renaes": renaes,
                    "reason": "SIS ACTIVO y adscrito al establecimiento local."
                }

        except Exception as e:
            print(f"SIS: Excepción de conexión: {e}")
            return {"valid": False, "reason": f"Error de conexión con el Webservice del SIS: {e}"}
