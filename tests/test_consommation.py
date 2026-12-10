"""Consommation de l'IA : jetons notés à chaque appel, résumé, page Réglages › Consommation de l'IA."""

import datetime as dt

import pytest
from starlette.testclient import TestClient

from jobsearch import consommation, moteur
from jobsearch.db import Registre


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBSEARCH_DB", str(tmp_path / "jobsearch.db"))
    r = Registre()
    yield r
    r.fermer()


def _lignes(reg):
    consommation._schema(reg)
    return [dict(r) for r in reg.cx.execute("SELECT * FROM consommation ORDER BY id")]


def test_comptes_entree_totale_selon_le_fournisseur():
    u = {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 800, "cache_creation_input_tokens": 50}
    assert consommation.comptes(u, "claude") == {"entree": 950, "cache_lu": 800, "cache_cree": 50, "sortie": 20}
    # Codex compte le cache dans l'entrée : on n'ajoute rien.
    assert consommation.comptes({"input_tokens": 900, "cache_read_input_tokens": 800, "output_tokens": 7}, "codex") == \
        {"entree": 900, "cache_lu": 800, "cache_cree": 0, "sortie": 7}


@pytest.mark.parametrize("usage", [None, {}, "n'importe quoi", {"input_tokens": None, "output_tokens": "abc"},
                                   {"input_tokens": -5}])
def test_comptes_valeurs_absentes_ou_mal_formees(usage):
    assert consommation.comptes(usage, "claude") == {"entree": 0, "cache_lu": 0, "cache_cree": 0, "sortie": 0}


def test_protege_note_les_jetons_de_chaque_appel(reg):
    from pydantic import BaseModel

    class Note(BaseModel):
        note: int

    faux = moteur.FauxMoteur(["Bonjour.", Note(note=3)])
    p = moteur.Protege(faux)
    p.executer(moteur.Tache("dossier", "Consigne.", masquer=False, fournisseur="claude"), "message")
    p.executer(moteur.Tache("évaluation", "Consigne.", schema=Note, masquer=False, fournisseur="claude"), "message")
    lignes = _lignes(reg)
    assert [l["tache"] for l in lignes] == ["dossier", "évaluation"]
    assert lignes[0]["entree"] == 900 and lignes[0]["sortie"] == 700 and lignes[0]["fournisseur"] == "claude"
    assert lignes[1]["entree"] == 20900 and lignes[1]["cache_lu"] == 20000
    # Ni le message ni la réponse ne sont gardés.
    assert "message" not in str(lignes) and "Bonjour" not in str(lignes)


def test_un_echec_de_l_ia_ne_note_rien(reg):
    p = moteur.Protege(moteur.FauxMoteur([moteur.MoteurImpossible("limite")]))
    with pytest.raises(moteur.MoteurImpossible):
        p.executer(moteur.Tache("dossier", "Consigne.", masquer=False), "message")
    assert _lignes(reg) == []


def test_une_base_inaccessible_ne_casse_pas_la_tache(monkeypatch):
    def casse(*a, **k):
        raise OSError("base verrouillée")
    monkeypatch.setattr(consommation, "Registre", casse)
    r = moteur.Protege(moteur.FauxMoteur(["Bonjour."])).executer(moteur.Tache("dossier", "C.", masquer=False), "m")
    assert r.texte == "Bonjour."


def test_resume_par_periode_tache_et_modele(reg):
    jour = dt.date(2026, 12, 10)
    R = moteur.Resultat
    consommation.noter(moteur.Tache("évaluation", ""), R("", usage={"input_tokens": 1000, "output_tokens": 100}, modele="claude-sonnet-5-5"),
                       "claude", reg, quand="2026-12-10T08:00:00")
    consommation.noter(moteur.Tache("dossier", ""), R("", usage={"input_tokens": 3000, "output_tokens": 900}, modele="claude-opus-5-5"),
                       "claude", reg, quand="2026-12-05T08:00:00")
    consommation.noter(moteur.Tache("essai : structure", ""), R("", usage={"input_tokens": 10, "output_tokens": 1}),
                       "codex", reg, quand="2026-11-20T08:00:00")
    consommation.noter(moteur.Tache("évaluation", ""), R("", usage={"input_tokens": 5, "output_tokens": 5}),
                       "claude", reg, quand="2026-10-01T08:00:00")           # hors des 30 jours
    s = consommation.resume(reg, jour)
    p = {x["cle"]: x for x in s["periodes"]}
    assert (p["jour"]["total"], p["jour"]["appels"]) == (1100, 1)
    assert (p["semaine"]["total"], p["semaine"]["appels"]) == (5000, 2)
    assert (p["mois"]["total"], p["mois"]["appels"]) == (5011, 3)
    assert [t["libelle"] for t in s["taches"]] == ["Dossiers de candidature", "Évaluation des annonces", "Essais du moteur"]
    assert s["modeles"][0]["libelle"] == "Claude · claude-opus-5-5"
    assert any(m["libelle"] == "Codex" for m in s["modeles"])
    assert not s["vide"]


def test_appel_sans_jetons_ignore(reg):
    assert consommation.noter(moteur.Tache("x", ""), moteur.Resultat("", usage={}), "claude", reg) is False
    assert consommation.resume(reg)["vide"]


def test_filtre_jetons():
    from jobsearch.web.app import jetons_fr
    assert jetons_fr(None) == "0" and jetons_fr(950) == "950"
    assert jetons_fr(45300) == "45 300"
    assert jetons_fr(1_000_000) == "1 M" and jetons_fr(1_250_000) == "1,2 M"


def test_page_vide_puis_remplie(reg):
    from jobsearch.web.app import app
    web = TestClient(app)
    page = web.get("/reglages/consommation")
    assert page.status_code == 200 and "Aucun appel à l&#39;IA pour l&#39;instant" in page.text
    consommation.noter(moteur.Tache("<script>alert(1)</script>", ""),
                       moteur.Resultat("", usage={"input_tokens": 45000, "output_tokens": 300}, modele="<b>m</b>"),
                       "claude", reg)
    page = web.get("/reglages/consommation").text
    assert "45 300" in page and "Par tâche, sur 30 jours" in page
    assert "<script>alert(1)</script>" not in page and "<b>m</b>" not in page
    assert "/reglages/consommation" in web.get("/reglages").text
