import httpx
from app.config import settings

class SmsService:
    @staticmethod
    async def send_confirmation_sms(phone: str, appointment_date: str, shift: str, service_name: str) -> bool:
        """Envía un SMS de confirmación de cita a través de sms-gate.app de forma asíncrona."""
        if not settings.SEND_SMS:
            print("Notificación SMS deshabilitada en variables de entorno.")
            return False

        if not phone or len(phone) < 9:
            print(f"Teléfono inválido para envío SMS: {phone}")
            return False

        # Formatear número (ej: 999888777 -> +51999888777)
        clean_phone = phone.strip()
        if not clean_phone.startswith("+51"):
            # Si tiene 9 dígitos, se le agrega +51
            if len(clean_phone) == 9:
                clean_phone = "+51" + clean_phone
            else:
                print(f"Teléfono no cumple formato nacional: {clean_phone}")
                return False

        # Quitar el prefijo del nombre del servicio para el SMS (ej. "CONSULTA EXTERNA - PEDIATRIA" -> "PEDIATRIA")
        short_service = service_name
        if " - " in service_name:
            short_service = service_name.split(" - ", 1)[1]

        message_text = (
            f"Estimado usuario, el Hospital Quillabamba le recuerda su FECHA DE ATENCION:[{appointment_date}] "
            f"TURNO: {shift} en el SERVICIO {short_service}. Por favor, acudir con anticipacion. "
            f"El paciente debe portar siempre su DNI Y/O Referencia."
        )

        url = "https://api.sms-gate.app/3rdparty/v1/message"
        payload = {
            "message": message_text,
            "phoneNumbers": [clean_phone]
        }
        
        auth = (settings.SMS_USER, settings.SMS_PASS)
        headers = {"Content-Type": "application/json"}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, json=payload, auth=auth, headers=headers)
                if response.status_code == 200 or response.status_code == 201:
                    result_data = response.json()
                    if result_data.get("state") == "Pending":
                        print(f"SMS enviado con éxito a {clean_phone}.")
                        return True
                print(f"Fallo envío SMS. Gateway retorno status {response.status_code}: {response.text}")
                return False
        except Exception as e:
            print(f"Excepción al conectar con el Gateway de SMS: {e}")
            return False
