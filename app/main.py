import logging
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from app import docker_client as docker
from app import netbox_client as netbox
from app.securite import exiger_admin, exiger_lecture, exiger_secret_webhook
from fastapi.responses import PlainTextResponse

remediations = 0

app = FastAPI(
    title="API d'administration de conteneurs",
    description="Pilote les conteneurs Docker étiquetés adminapi.managed=true.",
    version="1.0.0",
)
log = logging.getLogger("adminapi")

NON_AUTHENTIFIE = {401: {"description": "Token absent ou inconnu"}}
INTERDIT = {403: {"description": "Action réservée au rôle admin"}}
INTROUVABLE = {404: {"description": "Conteneur inconnu ou non géré par l'API"}}
CONFLIT = {409: {"description": "Conflit avec l'état actuel"}}
MAUVAISE_PASSERELLE = {502: {"description": "NetBox indisponible"}}


class Conteneur(BaseModel):
    id: str
    name: str
    image: str
    state: str


class ConteneurACreer(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{1,30}$", examples=["web1"])
    image: Literal["nginx:alpine", "redis:alpine", "httpd:alpine"]


def synchroniser(nom, statut):
    """Docker est déjà à jour : on reporte l'état dans NetBox, sinon on signale (502)."""
    try:
        netbox.definir_statut(nom, statut)
    except netbox.NetBoxIndisponible as erreur:
        log.error("NetBox non mis à jour pour %s (%s) : %s", nom, statut, erreur)
        raise HTTPException(502, "Action faite dans Docker, mais NetBox est indisponible")


@app.get("/health", tags=["supervision"], summary="Vérifie que l'API répond")
def sante():
    return {"status": "ok"}


@app.get("/containers", tags=["conteneurs"], summary="Liste les conteneurs gérés",
         response_model=list[Conteneur],
         dependencies=[Depends(exiger_lecture)],
         responses={**NON_AUTHENTIFIE})
def lister():
    return docker.lister()


@app.get("/containers/{identifiant}", tags=["conteneurs"],
         summary="Détail d'un conteneur géré", response_model=Conteneur,
         dependencies=[Depends(exiger_lecture)],
         responses={**NON_AUTHENTIFIE, **INTROUVABLE})
def lire(identifiant: str):
    try:
        return docker.lire(identifiant)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")


@app.post("/containers", status_code=201, tags=["conteneurs"], response_model=Conteneur,
          summary="Crée et démarre un conteneur",
          dependencies=[Depends(exiger_admin)],
          responses={**NON_AUTHENTIFIE, **INTERDIT, **CONFLIT, **MAUVAISE_PASSERELLE})
def creer(corps: ConteneurACreer):
    try:
        conteneur = docker.creer(corps.name, corps.image)
    except docker.Conflit:
        raise HTTPException(409, "Ce nom est déjà pris")
    try:
        netbox.definir_statut(conteneur["name"], "active")
    except netbox.NetBoxIndisponible as erreur:
        log.error("NetBox a échoué à la création de %s : %s", conteneur["name"], erreur)
        docker.supprimer(conteneur["id"])
        raise HTTPException(502, "Inventaire NetBox indisponible, création annulée")
    return conteneur


@app.post("/containers/{identifiant}/stop", tags=["conteneurs"], response_model=Conteneur,
          summary="Arrête un conteneur",
          dependencies=[Depends(exiger_admin)],
          responses={**NON_AUTHENTIFIE, **INTERDIT, **INTROUVABLE, **CONFLIT,
                     **MAUVAISE_PASSERELLE})
def arreter(identifiant: str):
    try:
        conteneur = docker.arreter(identifiant)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")
    except docker.Conflit:
        raise HTTPException(409, "Déjà arrêté")
    synchroniser(conteneur["name"], "offline")
    return conteneur


@app.post("/containers/{identifiant}/start", tags=["conteneurs"], response_model=Conteneur,
          summary="Démarre un conteneur arrêté",
          dependencies=[Depends(exiger_admin)],
          responses={**NON_AUTHENTIFIE, **INTERDIT, **INTROUVABLE, **CONFLIT,
                     **MAUVAISE_PASSERELLE})
def demarrer(identifiant: str):
    try:
        conteneur = docker.demarrer(identifiant)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")
    except docker.Conflit:
        raise HTTPException(409, "Déjà démarré")
    synchroniser(conteneur["name"], "active")
    return conteneur


@app.delete("/containers/{identifiant}", status_code=204, tags=["conteneurs"],
            summary="Supprime un conteneur",
            dependencies=[Depends(exiger_admin)],
            responses={**NON_AUTHENTIFIE, **INTERDIT, **INTROUVABLE, **MAUVAISE_PASSERELLE})
def supprimer(identifiant: str):
    try:
        conteneur = docker.lire(identifiant)
        docker.supprimer(identifiant)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")
    try:
        netbox.supprimer_vm(conteneur["name"])
    except netbox.NetBoxIndisponible as erreur:
        log.error("VM %s non supprimée dans NetBox : %s", conteneur["name"], erreur)
        raise HTTPException(502, "Conteneur supprimé, mais NetBox est indisponible")
    return Response(status_code=204)


class Alerte(BaseModel):
    alert: Literal["container_down"]
    container: str = Field(pattern=r"^[a-z][a-z0-9-]{1,30}$", examples=["web1"])


@app.post("/webhooks/alerts", status_code=202, tags=["webhooks"],
          summary="Reçoit une alerte et redémarre le conteneur visé",
          dependencies=[Depends(exiger_secret_webhook)],
          responses={401: {"description": "Secret de webhook absent ou faux"},
                     **INTROUVABLE, **MAUVAISE_PASSERELLE})
def recevoir_alerte(alerte: Alerte):
    global remediations
    try:
        conteneur = docker.lire(alerte.container)
    except docker.Inconnu:
        raise HTTPException(404, "Conteneur introuvable")
    if conteneur["state"] == "running":
        return {"status": "déjà en marche", "container": conteneur["name"]}
    try:
        conteneur = docker.demarrer(conteneur["id"])
    except docker.Conflit:
        pass
    else:
        remediations += 1
    synchroniser(conteneur["name"], "active")
    log.info("Remédiation : %s redémarré", conteneur["name"])
    return {"status": "redémarré", "container": conteneur["name"]}

@app.get("/metrics", tags=["supervision"], summary="Métriques au format Prometheus",
         response_class=PlainTextResponse,
         responses={**MAUVAISE_PASSERELLE})

def metriques():
    etats = {"running": 0, "exited": 0}
    for conteneur in docker.lister():
        etats[conteneur["state"]] = etats.get(conteneur["state"], 0) + 1
    lignes = [
        "# HELP adminapi_containers Nombre de conteneurs gérés, par état.",
        "# TYPE adminapi_containers gauge",
        *[f'adminapi_containers{{state="{etat}"}} {n}' for etat, n in sorted(etats.items())],
        "# HELP adminapi_remediations_total Redémarrages déclenchés par une alerte.",
        "# TYPE adminapi_remediations_total counter",
        f"adminapi_remediations_total {remediations}",
    ]
    return "\n".join(lignes) + "\n"
