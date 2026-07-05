from fastapi import Request, HTTPException

def check_session_api(request: Request):
    """Verifica si hay una sesión activa para los endpoints de la API."""
    if not request.session.get("user_id"):
        raise HTTPException(status_code=401, detail="No autorizado: Inicie sesión primero.")
