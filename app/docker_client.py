import os
import requests

DOCKER = os.environ["DOCKER_API_URL"]
ETIQUETTE = "adminapi.managed"
session = requests.Session()


class Inconnu(Exception):
    """Conteneur absent, ou non géré par l'API."""


class Conflit(Exception):
    """Nom déjà pris, ou conteneur déjà dans l'état demandé."""


def representation(detail):
    return {
        "id": detail["Id"],
        "name": detail["Name"].lstrip("/"),
        "image": detail["Config"]["Image"],
        "state": detail["State"]["Status"],
    }


def lire_gere(ident):
    r = session.get(f"{DOCKER}/containers/{ident}/json", timeout=10)
    if r.status_code == 404:
        raise Inconnu
    r.raise_for_status()
    detail = r.json()
    if (detail["Config"]["Labels"] or {}).get(ETIQUETTE) != "true":
        raise Inconnu
    return detail


def creer(nom, image):
    corps = {"Image": image, "Labels": {ETIQUETTE: "true"}}
    r = session.post(f"{DOCKER}/containers/create", params={"name": nom}, json=corps, timeout=10)
    if r.status_code == 409:
        raise Conflit
    r.raise_for_status()
    ident = r.json()["Id"]
    session.post(f"{DOCKER}/containers/{ident}/start", timeout=10).raise_for_status()
    return representation(lire_gere(ident))  # relu APRÈS le start


def arreter(ident):
    lire_gere(ident)
    r = session.post(f"{DOCKER}/containers/{ident}/stop", params={"t": 2}, timeout=30)
    if r.status_code == 304:  # raise_for_status() ne lève rien sur un 304
        raise Conflit
    r.raise_for_status()
    return representation(lire_gere(ident))


def demarrer(ident):
    lire_gere(ident)
    r = session.post(f"{DOCKER}/containers/{ident}/start", timeout=10)
    if r.status_code == 304:
        raise Conflit
    r.raise_for_status()
    return representation(lire_gere(ident))


def supprimer(ident):
    lire_gere(ident)
    session.delete(f"{DOCKER}/containers/{ident}", params={"force": "true"}, timeout=30).raise_for_status()