from typing import Literal

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field

from app import docker_client as docker


class ConteneurACreer(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{1,30}$", examples=["web1"])
    image: Literal["nginx:alpine", "redis:alpine", "httpd:alpine"]


@app.post("/containers", status_code=201, tags=["conteneurs"],
          summary="Crée et démarre un conteneur",
          responses={409: {"description": "Conflit avec l'état actuel"}})
def creer(corps: ConteneurACreer):
    try:
        return docker.creer(corps.name, corps.image)
    except docker.Conflit:
        raise HTTPException(409, "Ce nom est déjà pris")


@app.post("/containers/{identifiant}/stop", tags=["conteneurs"],
          responses={404: {"description": "Conteneur inconnu ou non géré par l'API"},
                     409: {"description": "Conflit avec l'état actuel"}})
def arreter(identifiant: str):
    try:
        return docker.arreter(identifiant)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")
    except docker.Conflit:
        raise HTTPException(409, "Déjà arrêté")


@app.post("/containers/{identifiant}/start", tags=["conteneurs"],
          responses={404: {"description": "Conteneur inconnu ou non géré par l'API"},
                     409: {"description": "Conflit avec l'état actuel"}})
def demarrer(identifiant: str):
    try:
        return docker.demarrer(identifiant)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")
    except docker.Conflit:
        raise HTTPException(409, "Déjà démarré")


@app.delete("/containers/{identifiant}", status_code=204, tags=["conteneurs"],
            responses={404: {"description": "Conteneur inconnu ou non géré par l'API"}})
def supprimer(identifiant: str):
    try:
        docker.supprimer(identifiant)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")
    return Response(status_code=204)