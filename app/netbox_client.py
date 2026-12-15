import os

import requests

NETBOX_URL = os.environ.get("NETBOX_URL", "http://127.0.0.1:8080")
TIMEOUT = 10
N = f"{NETBOX_URL}/api/virtualization"

_session = requests.Session()
_session.headers.update({
    "Authorization": f"Bearer {os.environ['NETBOX_TOKEN']}",
    "Accept": "application/json",
})


class NetBoxIndisponible(Exception):
    """NetBox ne répond pas, ou répond une erreur."""


def _appeler(methode, url, **options):
    try:
        reponse = _session.request(methode, url, timeout=TIMEOUT, **options)
    except requests.RequestException as e:
        raise NetBoxIndisponible(str(e)) from e
    if reponse.status_code >= 400:
        raise NetBoxIndisponible(f"NetBox a répondu {reponse.status_code}")
    return reponse


def _id_cluster():
    reponse = _appeler("GET", f"{N}/clusters/", params={"name": "docker-local"})
    resultats = reponse.json()["results"]
    if not resultats:
        raise NetBoxIndisponible("cluster docker-local introuvable")
    return resultats[0]["id"]


def _trouver_vm(nom, id_cluster):
    reponse = _appeler(
        "GET", f"{N}/virtual-machines/",
        params={"name": nom, "cluster_id": id_cluster},
    )
    resultats = reponse.json()["results"]
    return resultats[0]["id"] if resultats else None


def definir_statut(nom, statut):
    """Crée la machine virtuelle si elle manque, sinon met son statut à jour."""
    id_cluster = _id_cluster()
    id_vm = _trouver_vm(nom, id_cluster)
    if id_vm is None:
        _appeler("POST", f"{N}/virtual-machines/",
                 json={"name": nom, "cluster": id_cluster, "status": statut})
    else:
        _appeler("PATCH", f"{N}/virtual-machines/{id_vm}/", json={"status": statut})


def supprimer_vm(nom):
    id_vm = _trouver_vm(nom, _id_cluster())
    if id_vm is not None:
        _appeler("DELETE", f"{N}/virtual-machines/{id_vm}/")
