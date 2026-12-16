"""Rechargement du texte original : seule une annonce retirée (404, 410) est « introuvable »."""

import httpx
import pytest
from conftest import annonce

from jobsearch import originaux
from jobsearch.sources.base import RouteCassee


class _Source:
    nom = "jobup"

    def __init__(self, erreur):
        self.erreur = erreur

    def detail(self, a):
        raise self.erreur


def _fiche(reg):
    return annonce(reg, statut="B", texte="résumé", texte_origine="extrait", ids_source=["jobup:9"])


@pytest.mark.parametrize("code", [404, 410])
def test_annonce_retiree_est_introuvable(reg, code):
    e = _fiche(reg)
    assert not originaux.recharger(reg, reg.get(e), {"jobup": _Source(RouteCassee("GET x → HTTP %d" % code))})
    assert reg.get(e)["texte_origine"] == "introuvable"


@pytest.mark.parametrize("erreur", [
    RouteCassee("GET x → HTTP 429"), RouteCassee("GET x → HTTP 503"), RouteCassee("GET x → HTTP 403"),
    httpx.ReadTimeout("délai"), httpx.ConnectError("connexion")])
def test_panne_passagere_laisse_la_fiche_a_reessayer(reg, erreur):
    e = _fiche(reg)
    assert not originaux.recharger(reg, reg.get(e), {"jobup": _Source(erreur)})
    assert reg.get(e)["texte_origine"] == "extrait"
    assert [f["empreinte"] for f in originaux.a_recharger(reg)] == [e]


# --- Texte collé à la main ------------------------------------------------------------

LONG = "Nous cherchons une cheffe ou un chef de projet pour piloter la transformation numérique. " * 4


def test_texte_colle_devient_l_original(reg):
    e = annonce(reg, statut="retenue", sources=["indeed"], texte="")
    originaux.coller(reg, e, "\r\n" + LONG + "\n\n\n\nPostuler avant le 31 décembre 2026.\r\n")
    f = reg.get(e)
    assert f["texte"].startswith("Nous cherchons") and "\n\n\n" not in f["texte"] and "\r" not in f["texte"]
    assert f["texte_origine"] == "plateforme" and f["langue"] == "fr"
    assert any("collé à la main" in j["texte"] for j in reg.journal(e))
    assert e not in [x["empreinte"] for x in originaux.a_recharger(reg)]


def test_texte_colle_remplace_un_extrait(reg):
    e = _fiche(reg)
    originaux.coller(reg, e, LONG)
    assert reg.get(e)["texte"] == LONG.strip() and reg.get(e)["texte_origine"] == "plateforme"
    assert any("remplace 6" in j["texte"] for j in reg.journal(e))


@pytest.mark.parametrize("texte, attendu", [("", "colle le texte"), ("   \n ", "colle le texte"),
                                            ("Chef de projet IT", "trop court")])
def test_texte_colle_refuse(reg, texte, attendu):
    e = annonce(reg, statut="retenue", texte="")
    with pytest.raises(originaux.TexteRefuse, match=attendu):
        originaux.coller(reg, e, texte)
    assert reg.get(e)["texte"] == ""


def test_texte_colle_borne_et_annonce_inconnue(reg):
    e = annonce(reg, statut="retenue", texte="")
    originaux.coller(reg, e, "a" * (originaux.TEXTE_MAX + 500))
    assert len(reg.get(e)["texte"]) == originaux.TEXTE_MAX
    with pytest.raises(originaux.TexteRefuse, match="introuvable"):
        originaux.coller(reg, "inconnue", LONG)
