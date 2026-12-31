"""Les clients HTTP face aux réglages réseau d'un PC d'entreprise (proxy, certificats) : jamais de plantage."""

import httpx
import pytest

from jobsearch import reseau, superviseur

# Des réglages que httpx ne sait pas utiliser : il lève dès la création du client.
INUTILISABLES = [
    ("ALL_PROXY", "socks4://proxy:1080"),           # schéma inconnu (proxy SOCKS de Windows : socks4)
    ("HTTPS_PROXY", "socks5://proxy:1080"),         # module SOCKS absent
    ("HTTP_PROXY", "ftp://proxy:21"),               # schéma inconnu
    ("SSL_CERT_FILE", "/inexistant/certificats.pem"),
]

PROXYS = ("ALL_PROXY", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "all_proxy", "https_proxy", "http_proxy",
          "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR")


@pytest.fixture(autouse=True)
def sans_reglages(monkeypatch):
    for v in PROXYS:
        monkeypatch.delenv(v, raising=False)


@pytest.mark.parametrize("variable,valeur", INUTILISABLES)
def test_reglage_inutilisable_fait_tomber_httpx(monkeypatch, variable, valeur):
    """Le constat : sans précaution, httpx lève (c'est ce qui arrêtait le superviseur, code 1)."""
    monkeypatch.setenv(variable, valeur)
    with pytest.raises(reseau.ERREURS_REGLAGES):
        httpx.Client()


@pytest.mark.parametrize("variable,valeur", INUTILISABLES)
def test_local_ignore_les_reglages(monkeypatch, variable, valeur):
    monkeypatch.setenv(variable, valeur)
    with reseau.local(timeout=1) as c:
        assert c._trust_env is False


@pytest.mark.parametrize("variable,valeur", INUTILISABLES)
def test_externe_se_connecte_directement_si_reglage_inutilisable(monkeypatch, variable, valeur):
    monkeypatch.setenv(variable, valeur)
    with reseau.externe(timeout=1) as c:
        assert c._trust_env is False


def test_externe_suit_un_proxy_utilisable(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.entreprise:8080")
    with reseau.externe(timeout=1) as c:
        assert c._trust_env is True
        assert any("proxy.entreprise" in str(getattr(t, "_pool", t).__dict__.get("_proxy_url", ""))
                   for t in c._mounts.values() if t is not None)


def test_local_ne_passe_jamais_par_le_proxy(monkeypatch):
    """Même avec un proxy valide, une requête vers localhost reste locale (le proxy ne la joindrait pas)."""
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.entreprise:8080")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.entreprise:8080")
    with reseau.local(timeout=1) as c:
        assert not any(t is not None for t in c._mounts.values())


def test_options_transmises():
    with reseau.externe(timeout=7, headers={"X-Essai": "1"}) as c:
        assert c.timeout.connect == 7 and c.headers["X-Essai"] == "1"


@pytest.mark.parametrize("variable,valeur", INUTILISABLES)
def test_superviseur_se_construit_malgre_les_reglages(monkeypatch, tmp_path, variable, valeur):
    monkeypatch.setenv(variable, valeur)
    s = superviseur.Superviseur(port=8775, donnees=tmp_path, ecrire=lambda ligne: None)
    assert s.http._trust_env is False


def test_client_du_travailleur_local(monkeypatch):
    from jobsearch.travailleur import client
    monkeypatch.setattr(client, "_HTTP", None)
    monkeypatch.setenv("ALL_PROXY", "socks4://proxy:1080")
    assert client._http()._trust_env is False
    client._HTTP.close()
