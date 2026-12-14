"""Prévenir la personne : notification de l'ordinateur, et sur le téléphone par ntfy si activé."""

import httpx

from . import hote
from .config import reglages


def lien_local(lien):
    """Un chemin du tableau de bord (« /dossier/x#retouches »), jamais une adresse : ce qui n'en est
    pas un devient l'accueil. Le clic sur une notification ne mène que dans l'application."""
    lien = str(lien or "/").strip()
    if not lien.startswith("/") or lien.startswith("//") or "\\" in lien or any(ord(c) < 32 for c in lien):
        return "/"
    return lien[:500]


def _adresse(lien, nom="localhost"):
    w = reglages().get("web") or {}
    return "http://%s:%s/%s" % (nom, w.get("port", 8765), (lien or "").lstrip("/"))


def _hote_telephone():
    """Le nom de l'ordinateur sur le réseau local (<nom>.local), d'où le téléphone le joint."""
    return hote.nom_reseau()


def notifier(titre, texte, urgent=False, lien="/", telephone=True, bouton=None):
    """Notification sur l'ordinateur, par ce que le système fournit (`hote.notifier`) et, si un sujet
    ntfy est réglé et `telephone`, sur le téléphone. Un clic ouvre `lien` du tableau de bord : dans
    l'application sur l'ordinateur, sur le Wi-Fi de la maison depuis le téléphone.

    `bouton` : ce qui demande une action (se connecter dans « Navigateur », relire un formulaire) porte un
    bouton qui ouvre l'application à `lien`, et passe même si les notifications sont coupées dans les
    réglages. L'ordinateur ne lance jamais Chrome. Le réglage `notifications.macos` vaut pour tout
    système (son nom est resté)."""
    r = reglages().get("notifications") or {}
    lien = lien_local(lien)
    envoyes = []
    if (r.get("macos", True) or bouton) and hote.notifier(titre, texte, urgent, lien=lien, bouton=bouton):
        envoyes.append(hote.SYSTEME)
    sujet = (r.get("ntfy_sujet") or "").strip()
    if sujet and telephone:
        message = {"topic": sujet, "title": titre, "message": texte[:3500],
                   "priority": 4 if urgent else 3, "tags": ["briefcase"]}
        nom = _hote_telephone()
        if nom:
            message["click"] = _adresse(lien, nom)
        try:
            # En JSON : les en-têtes HTTP ne portent pas les accents des titres.
            from . import reseau
            with reseau.externe(timeout=10) as http:
                http.post(r.get("ntfy_serveur") or "https://ntfy.sh", json=message).raise_for_status()
            envoyes.append("ntfy")
        except httpx.HTTPError:
            pass
    return envoyes
