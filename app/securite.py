import os
import secrets

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

API_TOKEN_ADMIN = os.environ["API_TOKEN_ADMIN"]
API_TOKEN_READER = os.environ["API_TOKEN_READER"]
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]  

bearer = HTTPBearer(auto_error=False)   


def role_de(token: HTTPAuthorizationCredentials | None) -> str:
    if token is not None:
        recu = token.credentials.encode()
        if secrets.compare_digest(recu, API_TOKEN_ADMIN.encode()):
            return "admin"
        if secrets.compare_digest(recu, API_TOKEN_READER.encode()):
            return "lecteur"
    raise HTTPException(status_code=401, detail="Token absent ou inconnu",
                        headers={"WWW-Authenticate": "Bearer"})


def exiger_lecture(token=Depends(bearer)) -> str:
    return role_de(token)            


def exiger_admin(token=Depends(bearer)) -> str:
    role = role_de(token)            
    if role != "admin":
        raise HTTPException(status_code=403, detail="Action réservée au rôle admin")
    return role

# --- Webhook : protégé par son propre secret, pas par les tokens de l'API ---
import hmac
import os

from fastapi import Header, HTTPException

WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]  # pas de valeur par défaut


def exiger_secret_webhook(x_webhook_secret: str | None = Header(default=None)):
    """401 si le header X-Webhook-Secret est absent ou différent du secret attendu."""
    if x_webhook_secret is None or not hmac.compare_digest(
        x_webhook_secret.encode(), WEBHOOK_SECRET.encode()
    ):
        raise HTTPException(401, "Secret de webhook absent ou faux")
