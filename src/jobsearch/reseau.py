"""Les clients HTTP de l'application, robustes aux réglages réseau de l'ordinateur.

httpx lit par défaut les réglages de l'ordinateur : les variables HTTP_PROXY, HTTPS_PROXY, ALL_PROXY,
SSL_CERT_FILE et, sous Windows, le proxy des paramètres Internet (registre). Sur un PC d'entreprise, ces
réglages peuvent le faire échouer dès la création du client : proxy SOCKS (`socks4://`, schéma inconnu de httpx ;
`socks5://`, module absent), fichier de certificats qui n'existe pas. Le superviseur s'arrêtait ainsi au
lancement, sans rien dire (« le superviseur s'est arrêté (code 1) »).

- `local(…)` : vers le tableau de bord ou le travailleur (localhost, 127.0.0.1). Ignore ces réglages : une requête
  locale ne passe jamais par le proxy de l'entreprise, qui ne saurait pas la joindre.
- `externe(…)` : vers Internet. Suit le proxy de l'ordinateur quand httpx sait s'en servir, sinon se connecte
  directement plutôt que de tomber.
"""

import logging

import httpx

journal = logging.getLogger(__name__)

# Ce que httpx lève quand un réglage de l'ordinateur est inutilisable : schéma de proxy inconnu (ValueError),
# module SOCKS absent (ImportError), fichier ou dossier de certificats illisible (OSError, dont ssl.SSLError).
ERREURS_REGLAGES = (ValueError, ImportError, OSError)


def local(**options):
    """Un client pour localhost : sans proxy ni certificats de l'ordinateur."""
    return httpx.Client(trust_env=False, **options)


def externe(**options):
    """Un client pour Internet : le proxy de l'ordinateur s'il est utilisable, sinon une connexion directe."""
    try:
        return httpx.Client(**options)
    except ERREURS_REGLAGES as e:
        journal.warning("réglages réseau de l'ordinateur inutilisables (%s : %s) : connexion directe",
                        type(e).__name__, e)
        return httpx.Client(trust_env=False, **options)
