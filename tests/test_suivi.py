"""Onglet Suivi d'une annonce : les grandes étapes, les entretiens avec leurs notes, toutes les étapes datées."""

import datetime as dt
from html import unescape
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import entretiens, suivi

AUJ = dt.date.today()
DEMAIN = (AUJ + dt.timedelta(days=1)).isoformat()
HIER = (AUJ - dt.timedelta(days=1)).isoformat()


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    return TestClient(appmod.app)


def _relire(reg):
    reg.cx.rollback()                                   # voir ce que le serveur a validé sur sa connexion
    return reg


# --- Champs d'un entretien ---------------------------------------------------------------------------------


@pytest.mark.parametrize("saisie, attendu", [("14:00", "14:00"), ("9h30", "09:30"), ("14h", "14:00"),
                                             ("8.15", "08:15"), (" 7 : 05 ", "07:05"), ("", None)])
def test_heure_lue_et_normalisee(saisie, attendu):
    assert entretiens._nettoyer({"date": "2026-12-15", "heure": saisie})["heure"] == attendu


@pytest.mark.parametrize("donnees, motif", [
    ({}, "date de l'entretien manquante"),
    ({"date": "15.12.2026"}, "date illisible"),
    ({"date": "2026-02-30"}, "date illisible"),
    ({"date": "2026-12-15", "heure": "25:00"}, "heure illisible"),
    ({"date": "2026-12-15", "heure": "midi"}, "heure illisible"),
])
def test_champs_refuses(donnees, motif):
    with pytest.raises(entretiens.EntretienRefuse, match=motif):
        entretiens._nettoyer(donnees)


def test_champs_bornes_et_fins_de_ligne():
    d = entretiens._nettoyer({"date": "2026-12-15", "etape": "x" * 500, "notes": "a\r\nb\r\n\r\n\r\n\r\nc" + "n" * 30000})
    assert len(d["etape"]) == entretiens.LONGUEURS["etape"]
    assert len(d["notes"]) == entretiens.LONGUEURS["notes"]
    assert d["notes"].startswith("a\nb\n\nc") and "\r" not in d["notes"]
    assert d["avec"] is None and d["lieu"] is None


# --- Enregistrer, modifier, retirer ----------------------------------------------------------------------------


def test_ajouter_modifier_retirer(reg):
    e = annonce(reg, statut="entretien")
    i = entretiens.ajouter(reg, e, {"date": "2026-12-15", "heure": "14h", "avec": "Mme Exemple", "notes": "Bon contact"})
    reg.commit()
    [x] = entretiens.tenus(reg, e)
    assert (x["id"], x["heure"], x["avec"], x["notes"], x["jour"]) == (i, "14:00", "Mme Exemple", "Bon contact",
                                                                        dt.date(2026, 12, 15))
    assert any(j["texte"] == "entretien ajouté · 2026-12-15" for j in reg.journal(e))

    entretiens.modifier(reg, e, i, {"date": "2026-12-16", "etape": "Entretien technique", "notes": ""})
    x = entretiens.un(reg, e, i)
    assert (x["date"], x["etape"], x["avec"], x["notes"], x["heure"]) == ("2026-12-16", "Entretien technique", None, None, None)

    entretiens.supprimer(reg, e, i)
    assert entretiens.tenus(reg, e) == []
    assert any(j["texte"] == "entretien retiré · 2026-12-16 · Entretien technique" for j in reg.journal(e))


def test_meme_jour_complete_au_lieu_de_doubler(reg):
    e = annonce(reg, statut="entretien")
    i = entretiens.ajouter(reg, e, {"date": "2026-12-15", "avec": "Mme Exemple"})
    assert entretiens.ajouter(reg, e, {"date": "2026-12-15", "notes": "Notes", "avec": ""}) == i
    [x] = entretiens.tenus(reg, e)
    assert x["avec"] == "Mme Exemple" and x["notes"] == "Notes"


def test_entretien_d_une_autre_annonce_ou_inconnu(reg):
    a = annonce(reg, entreprise="Alpha SA", statut="entretien")
    b = annonce(reg, entreprise="Beta SA", statut="entretien")
    i = entretiens.ajouter(reg, a, {"date": "2026-12-15"})
    for appel in (lambda: entretiens.modifier(reg, b, i, {"date": "2026-12-15"}),
                  lambda: entretiens.supprimer(reg, b, i),
                  lambda: entretiens.supprimer(reg, a, 999)):
        with pytest.raises(entretiens.EntretienRefuse, match="introuvable"):
            appel()
    with pytest.raises(entretiens.EntretienRefuse, match="annonce introuvable"):
        entretiens.ajouter(reg, "inconnue", {"date": "2026-12-15"})
    assert len(entretiens.tenus(reg, a)) == 1


def test_liste_titres_et_rendez_vous_de_la_fiche(reg):
    e = annonce(reg, statut="entretien")
    entretiens.ajouter(reg, e, {"date": "2026-12-10"})
    entretiens.ajouter(reg, e, {"date": "2026-12-20", "etape": "Entretien final"})
    fiche = {"date": dt.date(2026, 12, 15), "heure": "13:30", "avec": "M. Exemple", "lieu": "Siège"}
    l = entretiens.liste(reg, e, fiche)
    assert [x["titre"] for x in l] == ["1er entretien", "2e entretien", "Entretien final"]
    assert l[1]["id"] is None and l[1]["preparation"] and l[1]["avec"] == "M. Exemple"
    # Déjà enregistré à sa date : le rendez-vous de la fiche n'est pas montré deux fois.
    entretiens.ajouter(reg, e, {"date": "2026-12-15"})
    assert len(entretiens.liste(reg, e, fiche)) == 3


def test_a_venir_avec_les_entretiens_de_la_table(reg, tmp_path):
    a = annonce(reg, entreprise="Alpha SA", statut="entretien")
    b = annonce(reg, entreprise="Beta SA", statut="entretien")
    r = annonce(reg, entreprise="Refus SA", statut="refus")
    entretiens.ajouter(reg, a, {"date": "2026-11-21", "heure": "10:00", "lieu": "Siège"})
    entretiens.ajouter(reg, a, {"date": "2026-11-19"})                     # passé
    entretiens.ajouter(reg, r, {"date": "2026-11-22"})                     # candidature refusée
    entretiens.ajouter(reg, b, {"date": "2026-11-20"})                     # aussi dans la fiche : une fois
    (tmp_path / "entretiens").mkdir()
    (tmp_path / "entretiens" / ("%s.md" % b)).write_text("---\ndate: 2026-11-20\nheure: '09:00'\n---\nPrépa",
                                                        encoding="utf-8")
    res = entretiens.a_venir(reg, aujourdhui=dt.date(2026, 11, 20))
    assert [(x["_annonce"]["entreprise"], x["onglet"], x["heure"]) for x in res] == [
        ("Beta SA", "entretien", "09:00"), ("Alpha SA", "suivi", "10:00")]
    assert res[1]["date"] == dt.date(2026, 11, 21) and res[1]["lieu"] == "Siège"


# --- Étapes et chronologie ----------------------------------------------------------------------------------------


def _etats(f, l=(), auj=AUJ):
    return [(e["libelle"], e["etat"]) for e in suivi.etapes(f, list(l), auj)]


def test_etapes_selon_le_statut(reg):
    f = {"statut": "retenue", "cree_le": "2026-12-01 08:00", "decision_le": "2026-12-02"}
    assert _etats(f) == [("Trouvée", "faite"), ("Oui", "faite"), ("Envoyée", "en_cours"), ("Entretien", ""),
                         ("Réponse", "")]
    f.update(statut="candidature", postulee_le="2026-12-03")
    assert _etats(f)[2:] == [("Envoyée", "faite"), ("Entretien", "en_cours"), ("Réponse", "")]
    futur = [{"jour": AUJ + dt.timedelta(days=3)}]
    passe = [{"jour": AUJ - dt.timedelta(days=3)}]
    f["statut"] = "entretien"
    assert _etats(f, futur)[3:] == [("Préparation", "en_cours"), ("Entretien", ""), ("Réponse", "")]
    assert _etats(f, passe)[3:] == [("Entretien", "faite"), ("Réponse", "en_cours")]
    assert _etats(f, passe + futur)[3:5] == [("Préparation", "en_cours"), ("2 entretiens", "")]
    f.update(statut="offre", reponse_le="2026-12-10")
    assert _etats(f, passe)[3:] == [("Entretien", "faite"), ("Offre", "faite")]
    f["statut"] = "refus"
    assert _etats(f)[3:] == [("Entretien", ""), ("Refus", "faite")]          # refus sans entretien : sautée
    e = suivi.etapes(f, [], AUJ)
    assert e[0]["date"] == dt.date(2026, 12, 1) and e[2]["date"] == dt.date(2026, 12, 3)


def test_chronologie_tiree_des_champs_du_journal_et_des_entretiens(reg):
    e = annonce(reg, statut="refus", cree_le="2026-12-01 08:00", sources=["jobup"], postulee_le="2026-12-03",
                canal_envoi="portail", accuse_le="2026-12-04", motif_refus="Profil plus senior retenu")
    reg.noter(e, "évaluation · 80/100", "2026-12-01 09:00")
    reg.noter(e, "tableau de bord · Oui · nouvelle → retenue", "2026-12-02 10:00")
    reg.noter(e, "relance n°1", "2026-12-08 09:00")
    reg.noter(e, "note · Appel de la RH", "2026-12-09 11:00")
    reg.noter(e, "tableau de bord · Entretien · candidature → entretien", "2026-12-09 11:05")
    reg.noter(e, "tableau de bord · Refus · entretien → refus", "2026-12-20 16:00")
    entretiens.ajouter(reg, e, {"date": "2026-12-12", "heure": "14:00", "avec": "Mme Exemple"})
    f = reg.get(e)
    l = entretiens.liste(reg, e)
    c = suivi.chronologie(f, reg.journal(e), l, dt.date(2026, 12, 15))
    assert [(x["quand"], x["texte"]) for x in c] == [
        ("2026-12-01 08:00", "Annonce trouvée sur jobup"),
        ("2026-12-02 10:00", "Tu as dit oui"),
        ("2026-12-03", "Candidature envoyée · portail"),
        ("2026-12-04", "Accusé de réception"),
        ("2026-12-08 09:00", "Relance n°1"),
        ("2026-12-09 11:00", "Note : Appel de la RH"),
        ("2026-12-09 11:05", "Invitation à un entretien"),
        ("2026-12-12 14:00", "1er entretien avec Mme Exemple"),
        ("2026-12-20 16:00", "Refus · Profil plus senior retenu"),
    ]
    assert [x["a_venir"] for x in c][-1] is True and not any(x["a_venir"] for x in c[:-1])


def test_chronologie_sans_journal_reprend_le_oui_des_champs(reg):
    e = annonce(reg, statut="retenue", cree_le="2026-12-01 08:00", decision_le="2026-12-02", sources=[])
    c = suivi.chronologie(reg.get(e), reg.journal(e), [], AUJ)
    assert [x["texte"] for x in c] == ["Annonce trouvée", "Tu as dit oui"]


# --- Pages et routes --------------------------------------------------------------------------------------------------


def test_onglet_suivi_dès_le_oui_et_par_defaut_une_fois_envoyee(web, reg):
    nouvelle = annonce(reg, entreprise="Nouvelle SA", statut="nouvelle")
    page = web.get("/annonce/%s?onglet=suivi" % nouvelle).text
    assert "?onglet=suivi" not in page and "Étapes de la candidature" not in page
    retenue = annonce(reg, entreprise="Retenue SA", statut="retenue")
    page = web.get("/annonce/%s" % retenue).text
    assert "?onglet=suivi" in page and 'aria-current="page">Suivi' not in page
    envoyee = annonce(reg, entreprise="Envoyee SA", statut="candidature", postulee_le=HIER)
    page = web.get("/annonce/%s" % envoyee).text
    assert 'aria-current="page">Suivi' in page and "Étapes de la candidature" in page
    assert "Pas encore d'entretien" in unescape(page)
    assert 'data-ouvrir-modale="ajout-entretien"' in page and 'id="ajout-entretien"' in page


def test_ajouter_un_entretien_fait_passer_la_candidature_en_entretien(web, reg):
    e = annonce(reg, statut="candidature", postulee_le=HIER)
    r = web.post("/annonce/%s/entretiens" % e, data={"date": DEMAIN, "heure": "14h", "avec": "Mme Exemple",
                                                     "retour": "/annonce/%s?onglet=suivi" % e}, follow_redirects=False)
    assert r.status_code == 303 and "Entretien enregistré" in unquote(r.headers["location"])
    f = _relire(reg).get(e)
    assert f["statut"] == "entretien" and f["echeance"] == DEMAIN
    [x] = entretiens.tenus(reg, e)
    assert x["heure"] == "14:00"
    page = web.get("/annonce/%s" % e).text
    assert "1er entretien" in page and "Mme Exemple" in page and "à venir" in page and "Ajouter des notes" in page
    assert "Entretiens à venir" in web.get("/").text


def test_second_entretien_a_venir_devient_l_echeance(web, reg):
    e = annonce(reg, statut="entretien", echeance=HIER)
    entretiens.ajouter(reg, e, {"date": HIER}); reg.commit()
    web.post("/annonce/%s/entretiens" % e, data={"date": DEMAIN, "etape": "Entretien final"})
    f = _relire(reg).get(e)
    assert f["statut"] == "entretien" and f["echeance"] == DEMAIN and f["prochaine_action"] == "Préparer l'entretien"
    # Un entretien passé noté après coup sur une candidature refusée ne touche pas au statut.
    reg.cx.execute("UPDATE annonces SET statut='refus' WHERE empreinte=?", (e,)); reg.commit()
    web.post("/annonce/%s/entretiens" % e, data={"date": "2026-01-05"})
    assert _relire(reg).get(e)["statut"] == "refus" and len(entretiens.tenus(reg, e)) == 3


def test_notes_modifiees_puis_entretien_retire(web, reg):
    e = annonce(reg, statut="entretien")
    i = entretiens.ajouter(reg, e, {"date": HIER}); reg.commit()
    r = web.post("/annonce/%s/entretiens/%d" % (e, i), data={
        "date": HIER, "notes": "## Questions\n\n- Pourquoi nous ?\n\n<script>alert(1)</script>"}, follow_redirects=False)
    assert r.status_code == 303 and "onglet=suivi" in r.headers["location"]
    page = web.get("/annonce/%s?onglet=suivi" % e).text
    assert "<h2>Questions</h2>" in page and "<li>Pourquoi nous ?</li>" in page
    assert "<script>alert(1)</script>" not in page                 # le HTML des notes n'est jamais rendu
    assert 'data-confirmer-modale="entretien-%d-retirer"' % i in page and ">Modifier<" in page
    r = web.post("/annonce/%s/entretiens/%d" % (e, i), data={"supprimer": "1"}, follow_redirects=False)
    assert "Entretien retiré" in unquote(r.headers["location"])
    assert entretiens.tenus(_relire(reg), e) == []


def test_notes_du_rendez_vous_de_la_fiche(web, reg, tmp_path):
    e = annonce(reg, statut="entretien")
    (tmp_path / "entretiens").mkdir()
    (tmp_path / "entretiens" / ("%s.md" % e)).write_text("---\ndate: %s\nheure: '13:30'\navec: M. Exemple\n---\nPrépa"
                                                        % HIER, encoding="utf-8")
    page = web.get("/annonce/%s?onglet=suivi" % e).text
    assert "M. Exemple" in page and 'id="entretien-fiche"' in page and ">Préparation" in page
    web.post("/annonce/%s/entretiens" % e, data={"date": HIER, "heure": "13:30", "avec": "M. Exemple", "notes": "Bien passé"})
    [x] = entretiens.tenus(_relire(reg), e)
    assert x["notes"] == "Bien passé"


@pytest.mark.parametrize("donnees, motif", [({"date": ""}, "date de l'entretien manquante"),
                                            ({"date": "demain"}, "date illisible"),
                                            ({"date": DEMAIN, "heure": "99:99"}, "heure illisible")])
def test_saisie_refusee_ne_change_rien(web, reg, donnees, motif):
    e = annonce(reg, statut="candidature")
    r = web.post("/annonce/%s/entretiens" % e, data=donnees, follow_redirects=False)
    loc = unquote(r.headers["location"])
    assert r.status_code == 303 and motif in loc and "ok=0" in loc
    assert entretiens.tenus(_relire(reg), e) == [] and reg.get(e)["statut"] == "candidature"


def test_routes_inconnues_et_retour_externe(web, reg):
    assert web.post("/annonce/inconnue/entretiens", data={"date": DEMAIN}).status_code == 404
    assert web.post("/annonce/inconnue/entretiens/1", data={"date": DEMAIN}).status_code == 404
    e = annonce(reg, statut="entretien")
    r = web.post("/annonce/%s/entretiens/999" % e, data={"date": DEMAIN}, follow_redirects=False)
    assert "entretien introuvable" in unquote(r.headers["location"])
    assert web.post("/annonce/%s/entretiens/abc" % e, data={"date": DEMAIN}).status_code == 422
    r = web.post("/annonce/%s/entretiens" % e, data={"date": DEMAIN, "retour": "//ailleurs.example"},
                 follow_redirects=False)
    assert r.headers["location"].startswith("/annonce/%s?onglet=suivi" % e)


def test_echappement_des_champs(web, reg):
    e = annonce(reg, statut="entretien")
    entretiens.ajouter(reg, e, {"date": HIER, "avec": '<img src=x onerror="alert(1)">', "etape": "<b>Final</b>"})
    reg.commit()
    page = web.get("/annonce/%s?onglet=suivi" % e).text
    assert "<img src=x" not in page and "<b>Final</b>" not in page
    assert "&lt;b&gt;Final&lt;/b&gt;" in page


def test_journal_et_accueil_menent_au_suivi(web, reg):
    e = annonce(reg, statut="candidature", postulee_le=HIER, prochaine_action="Relancer si aucune réponse",
                echeance=DEMAIN)
    page = web.get("/annonce/%s?onglet=suivi" % e).text
    assert "Relancer si aucune réponse" in page                     # ce qui l'attend, dans le suivi
    assert "Relancer si aucune réponse" not in web.get("/annonce/%s?onglet=journal" % e).text


def test_annonce_reprise_sans_date_trouvee_fausse(reg):
    """Reprise d'une ancienne recherche : entrée au registre après l'envoi ; sans publication plus ancienne, la date
    « trouvée » est tue plutôt que fausse."""
    f = {"statut": "candidature", "cree_le": "2026-12-09 10:00", "postulee_le": "2026-11-20", "sources": ["jobup"]}
    assert suivi.trouvee_le(f) is None and suivi.etapes(f, [], AUJ)[0]["date"] is None
    assert [x["texte"] for x in suivi.chronologie(f, [], [], AUJ)] == ["Candidature envoyée"]
    f["publiee_le"] = "2026-11-15"
    assert suivi.trouvee_le(f) == dt.date(2026, 11, 15)
    assert suivi.chronologie(f, [], [], AUJ)[0] == {"quand": "2026-11-15", "texte": "Annonce trouvée sur jobup",
                                                     "a_venir": False}


def test_meme_jour_dans_l_ordre_des_etapes(reg):
    """Le même jour, l'envoi (sans heure) ne passe pas avant le oui ni la découverte, même horodatés plus tard."""
    e = annonce(reg, statut="refus", cree_le="2026-12-15 09:44", postulee_le="2026-12-15", sources=[])
    reg.noter(e, "tableau de bord · Refus · candidature → refus", "2026-12-15 08:00")
    reg.noter(e, "tableau de bord · Oui · nouvelle → retenue", "2026-12-15 10:30")
    c = suivi.chronologie(reg.get(e), reg.journal(e), [], AUJ)
    assert [x["texte"] for x in c] == ["Annonce trouvée", "Tu as dit oui", "Candidature envoyée", "Refus"]
    assert all(set(x) == {"quand", "texte", "a_venir"} for x in c)


# --- Entretiens proposés par mail ---------------------------------------------------------------------------------


@pytest.mark.parametrize("texte, attendu", [
    ("Nous vous proposons un entretien le mardi 23 décembre à 14h00 dans nos locaux", ("2026-12-23", "14:00")),
    ("Entretien le 23.12.2026, 10:30", ("2026-12-23", "10:30")),
    ("Invitation : 18 décembre 2026 de 9h30 à 10h30", ("2026-12-18", "09:30")),
    ("RDV 15 déc. vers 14 h", ("2026-12-15", "14:00")),
    ("Interview on December 22, 2026", ("2026-12-22", None)),
    ("Suite à votre candidature du 1er décembre, entretien le 5 janvier", ("2027-01-05", None)),
    ("Quelles sont vos disponibilités la semaine prochaine ?", (None, None)),
    ("Entretien le 10 juin 2027", (None, None)),                        # trop loin : pas une date de rendez-vous
    ("", (None, None)),
])
def test_rendez_vous_lu_dans_le_mail(texte, attendu):
    from jobsearch.dates import rendez_vous
    assert rendez_vous(texte, dt.date(2026, 12, 10)) == attendu


def _mail(objet, texte, ident, recu="2026-12-10T10:00:00"):
    return {"subject": objet, "content_preview": texte, "sender": "RH Exemple <rh@exemple.ch>", "account": "iCloud",
            "received_date": recu, "internet_message_id": ident, "mail_link": "message://%3C" + ident + "%3E"}


def test_invitation_du_courrier_devient_un_entretien_a_confirmer(reg):
    from jobsearch import courrier
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut="candidature", postulee_le="2026-12-01")
    courrier.traiter(reg, [_mail("Exemple SA - votre entretien",
                                 "Nous vous proposons un entretien le mardi 23 décembre à 14h00.", "inv-1")])
    assert reg.get(e)["statut"] == "entretien"
    [x] = entretiens.tenus(reg, e)
    assert (x["date"], x["heure"], x["a_confirmer"], x["date_connue"]) == ("2026-12-23", "14:00", True, True)
    assert x["courrier"]["objet"] == "Exemple SA - votre entretien" and x["courrier"]["lien"].startswith("message://")
    assert any("entretien proposé par mail du 2026-12-10 · rendez-vous lu : 2026-12-23 14:00" in j["texte"]
               for j in reg.journal(e))
    # Un deuxième tour, par un autre mail, alors que la candidature est déjà en entretien : un autre entretien
    courrier.traiter(reg, [_mail("Exemple SA - second entretien", "Pouvez-vous nous indiquer vos disponibilités ?",
                                 "inv-2", "2026-12-24T09:00:00")])
    l = entretiens.liste(reg, e)
    assert [(x["titre"], x["date"], x["date_connue"]) for x in l] == [
        ("1er entretien", "2026-12-23", True), ("2e entretien", "2026-12-24", False)]
    # Le même mail relu n'ajoute rien
    courrier.traiter(reg, [_mail("Exemple SA - second entretien", "", "inv-2", "2026-12-24T09:00:00")])
    assert len(entretiens.tenus(reg, e)) == 2


def test_invitation_tranchee_a_la_main_et_entretien_deja_note(reg):
    from jobsearch import courrier
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut="candidature", postulee_le="2026-12-01")
    entretiens.ajouter(reg, e, {"date": "2026-12-18", "notes": "Déjà noté"}); reg.commit()
    courrier._schema(reg)
    reg.cx.execute("INSERT INTO courriers (id, recu_le, objet, extrait, empreinte, classe, etat, lu_le) "
                   "VALUES ('c1', '2026-12-11', 'Rencontre', 'Nous vous attendons le 18 décembre à 9h.', ?, "
                   "'ambigu', 'a_trancher', '2026-12-11')", (e,))
    courrier.clore(reg, "c1", "applique", e, "entretien")
    [x] = entretiens.tenus(reg, e)                    # lié à l'entretien déjà noté ce jour-là, pas doublé
    assert x["courrier_id"] == "c1" and x["notes"] == "Déjà noté" and not x["a_confirmer"]
    assert reg.get(e)["statut"] == "entretien"


def test_migration_reprend_les_invitations_deja_appliquees(tmp_path):
    import sqlite3
    from jobsearch.db import Registre
    chemin = tmp_path / "ancienne.db"
    Registre(chemin).fermer()
    cx = sqlite3.connect(chemin)                     # la table du 17.12 au matin, sans lien aux mails
    cx.executescript("DROP TABLE entretiens; CREATE TABLE entretiens (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                     "empreinte TEXT NOT NULL, date TEXT NOT NULL, heure TEXT, etape TEXT, avec TEXT, lieu TEXT, "
                     "notes TEXT, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);"
                     "CREATE TABLE courriers (id TEXT PRIMARY KEY, recu_le TEXT, compte TEXT, expediteur TEXT, "
                     "objet TEXT, extrait TEXT, lien TEXT, empreinte TEXT, classe TEXT, etat TEXT NOT NULL, "
                     "message TEXT, lu_le TEXT NOT NULL);")
    cx.execute("INSERT INTO annonces (empreinte, entreprise, titre, statut) VALUES ('e1', 'Exemple SA', 'PM', 'entretien')")
    cx.executemany("INSERT INTO courriers (id, recu_le, objet, extrait, empreinte, classe, etat, lu_le) "
                   "VALUES (?,?,?,?,?,?,?,?)", [
                       ("m1", "2026-12-05", "Votre entretien", "Rendez-vous le 9 décembre à 10h30.", "e1",
                        "entretien", "applique", "x"),
                       ("m2", "2026-12-06", "Refus", "", "e1", "refus", "applique", "x"),
                       ("m3", "2026-12-07", "Entretien ?", "", "e1", "entretien", "a_trancher", "x")])
    cx.commit(); cx.close()
    r = Registre(chemin)
    try:
        [x] = entretiens.tenus(r, "e1")
        assert (x["courrier_id"], x["date"], x["heure"], x["a_confirmer"]) == ("m1", "2026-12-09", "10:30", True)
        Registre(chemin).fermer()                     # une seule fois
        assert len(entretiens.tenus(r, "e1")) == 1
    finally:
        r.fermer()


def test_etapes_avec_un_entretien_a_confirmer():
    f = {"statut": "entretien", "cree_le": "2026-12-01", "postulee_le": "2026-12-02"}
    passe_a_confirmer = [{"jour": AUJ - dt.timedelta(days=2), "a_confirmer": True}]
    assert _etats(f, passe_a_confirmer)[3:] == [("Entretien", "en_cours"), ("Réponse", "")]
    assert suivi.etapes(f, passe_a_confirmer, AUJ)[3]["date"] is None


def test_carte_d_un_entretien_propose_par_mail_puis_confirme(web, reg):
    from jobsearch import courrier
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut="candidature", postulee_le=HIER)
    recu = AUJ.isoformat() + "T08:00:00"
    courrier.traiter(reg, [_mail("Exemple SA - <votre> entretien", "Merci de nous indiquer vos disponibilités.",
                                 "inv-web", recu)])
    page = web.get("/annonce/%s" % e).text
    assert "date à confirmer" in page and ">Confirmer la date<" in page
    assert "Exemple SA - &lt;votre&gt; entretien" in page and 'href="message://%3Cinv-web%3E"' in page
    assert "Invitation à un entretien par mail" in page
    assert page.count("Invitation à un entretien") == 1          # le clic déclenché par le mail ne se répète pas
    [x] = entretiens.tenus(_relire(reg), e)
    modale = page[page.index('id="entretien-%d"' % x["id"]):]
    assert 'name="date" value=""' in modale[:4000]                # date du mail pas reprise comme rendez-vous
    r = web.post("/annonce/%s/entretiens/%d" % (e, x["id"]), data={"date": DEMAIN, "heure": "11:00",
                                                                  "notes": "Préparer l'étude de cas"},
                 follow_redirects=False)
    assert "Entretien enregistré" in unquote(r.headers["location"])
    x = entretiens.un(_relire(reg), e, x["id"])
    assert not x["a_confirmer"] and x["date"] == DEMAIN and x["courrier"]["objet"] == "Exemple SA - <votre> entretien"
    assert reg.get(e)["echeance"] == DEMAIN
    page = web.get("/annonce/%s" % e).text
    assert "date à confirmer" not in page and "Préparer l&#39;étude de cas" in page and "à venir" in page


def test_entretien_a_date_inconnue_vient_apres_les_autres(reg):
    from jobsearch import courrier
    e = annonce(reg, statut="entretien")
    courrier.traiter(reg, [_mail("Exemple SA - second entretien", "Vos disponibilités ?", "inv-3", "2026-12-17T08:00:00")])
    entretiens.ajouter(reg, e, {"date": "2026-12-17", "heure": "09:30"})        # tenu le jour même du mail
    l = entretiens.liste(reg, e)
    assert [(x["titre"], x["a_confirmer"]) for x in l] == [("1er entretien", False), ("2e entretien", True)]


# --- Page Candidatures : recherche, filtre, ordre ----------------------------------------------------------

def _candidatures(reg):
    a = annonce(reg, entreprise="Alpha Énergie SA", titre="Chef de projet", statut="candidature",
                postulee_le="2026-11-02", echeance="2026-12-20", canal_envoi="e-mail")
    b = annonce(reg, entreprise="Beta Logistique", titre="Responsable qualité", statut="entretien",
                postulee_le="2026-11-20", echeance="2026-12-10")
    c = annonce(reg, entreprise="Gamma Conseil", titre="Analyste", statut="refus",
                postulee_le="2026-10-01", reponse_le="2026-11-25", motif_refus="profil trop junior")
    d = annonce(reg, entreprise="Delta Studio", titre="Designer", statut="retenue", decision_le="2026-12-01")
    annonce(reg, entreprise="Epsilon Hors Suivi", titre="Analyste", statut="nouvelle")
    annonce(reg, entreprise="Zeta Écartée", titre="Analyste", statut="C")
    return a, b, c, d


def test_chercher_lit_les_candidatures_sans_accents_ni_majuscules(reg):
    a, b, c, d = _candidatures(reg)
    assert [f["empreinte"] for f in suivi.chercher(reg, "ENERGIE")] == [a]
    # Tous les mots doivent se trouver ; un mot pris dans l'intitulé et un autre dans l'entreprise suffisent
    assert [f["empreinte"] for f in suivi.chercher(reg, "projet alpha")] == [a]
    assert suivi.chercher(reg, "projet beta") == []
    # Le motif d'un refus est lu, et les annonces hors suivi (à trancher, non) n'en sont jamais
    assert [f["empreinte"] for f in suivi.chercher(reg, "junior")] == [c]
    assert [f["empreinte"] for f in suivi.chercher(reg, "analyste")] == [c]
    assert {f["empreinte"] for f in suivi.chercher(reg, "")} == {a, b, c, d}


def test_chercher_trouve_dans_les_notes_d_entretien(reg):
    a, b, c, d = _candidatures(reg)
    entretiens.ajouter(reg, b, {"date": "2026-12-01", "avec": "Mme Exemple", "notes": "Parler du télétravail"})
    reg.commit()
    trouvees = suivi.chercher(reg, "teletravail")
    assert [f["empreinte"] for f in trouvees] == [b] and trouvees[0]["_dans_entretiens"]
    # Un mot dans la fiche et l'autre dans les notes : trouvée aussi, toujours signalée par ses entretiens
    assert [f["empreinte"] for f in suivi.chercher(reg, "beta exemple")] == [b]
    # Trouvée par la fiche seule : rien à signaler
    assert not suivi.chercher(reg, "beta")[0].get("_dans_entretiens")


def test_chercher_filtre_par_statut_et_ignore_un_statut_hors_suivi(reg):
    a, b, c, d = _candidatures(reg)
    assert [f["empreinte"] for f in suivi.chercher(reg, statut="refus")] == [c]
    assert [f["empreinte"] for f in suivi.chercher(reg, "analyste", statut="entretien")] == []
    for inconnu in ("nouvelle", "C", "'; DROP TABLE annonces; --"):
        assert {f["empreinte"] for f in suivi.chercher(reg, statut=inconnu)} == {a, b, c, d}
    assert suivi.compter(reg) == {"candidature": 1, "entretien": 1, "refus": 1, "retenue": 1}


def test_trier_les_candidatures(reg):
    a, b, c, d = _candidatures(reg)
    ordre = lambda tri: [f["empreinte"] for f in suivi.chercher(reg, tri=tri)]  # noqa: E731
    assert ordre("echeance") == [b, a, d, c]               # échéance la plus proche d'abord, puis les autres par nom
    assert ordre("inconnu") == ordre("echeance")
    assert ordre("entreprise") == [a, b, d, c]
    assert ordre("etape") == [b, a, d, c]                  # entretien, envoyée, oui, refus
    assert ordre("recentes") == [d, c, b, a]               # oui du 1.12, réponse du 25.11, envois du 20.11 et du 2.11


def test_page_candidatures_recherche_filtre_et_ordre(web, reg):
    a, b, c, d = _candidatures(reg)
    html = web.get("/candidatures").text
    assert 'class="filtres"' in html and 'data-filtre-auto' in html and "<h2>En cours" in html
    assert ">Envoyée (1)</option>" in html and ">Oui, à envoyer (1)</option>" in html and "Offre (" not in html
    assert 'value="recentes"' in html and "Les plus récentes d&#39;abord" in html

    # Une recherche remplace les sections par une seule liste, refus compris
    res = web.get("/candidatures?q=analyste").text
    assert "<h2>En cours" not in res and "<h2>Refus" not in res
    assert "1 candidature pour « analyste »." in res and "Gamma Conseil" in res and "profil trop junior" in res
    assert "Epsilon" not in res and "Zeta" not in res and 'value="analyste"' in res

    # Le statut seul suffit à passer en liste ; l'ordre « par entreprise » s'y applique
    res = web.get("/candidatures?statut=candidature").text
    assert "Alpha Énergie SA" in res and "Beta Logistique" not in res and '<option value="candidature" selected' in res
    res = web.get("/candidatures?tri=entreprise").text
    assert "<h2>En cours" in res and res.index("Alpha Énergie SA") < res.index("Beta Logistique") < res.index("Delta Studio")
    assert res.split("<main>")[1].index("Alpha") < res.split("<main>")[1].index("Beta")

    # Rien trouvé : l'état vide, avec un retour à toute la liste
    vide = web.get("/candidatures?q=introuvable").text
    assert "Aucun résultat pour « introuvable »" in vide and 'href="/candidatures">Tout afficher' in vide
    assert "Aucune candidature à cette étape" in web.get("/candidatures?statut=offre").text


def test_page_candidatures_entrees_hostiles(web, reg):
    _candidatures(reg)
    html = web.get("/candidatures", params={"q": "<script>alert(1)</script>"}).text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    for params in ({"statut": "inconnu"}, {"tri": "x; DROP"}, {"q": "é" * 5000}, {"q": "   "}):
        assert web.get("/candidatures", params=params).status_code == 200
    # Un statut ou un ordre inconnu : la page par sections, comme sans filtre
    assert "<h2>En cours" in web.get("/candidatures?statut=inconnu&tri=x").text


def test_page_candidatures_sans_candidature_ni_filtres(web, reg):
    annonce(reg, entreprise="Epsilon", statut="nouvelle")
    html = web.get("/candidatures?q=epsilon").text
    assert "Aucune candidature pour le moment" in html and 'class="filtres"' not in html


def test_accuse_declenche_preparation_sans_creer_de_rendez_vous(web, reg):
    from jobsearch import courrier
    e = annonce(reg, entreprise="Exemple SA", statut="candidature", postulee_le=HIER, relance_le=DEMAIN,
                echeance=DEMAIN, extra={"origine": "portail"})
    m = _mail("Confirmation de réception de votre postulation", "Merci.", "accuse", AUJ.isoformat())
    assert courrier.traiter(reg, [m, m])["appliques"] == 1
    f = reg.get(e)
    assert f["accuse_le"] == AUJ.isoformat() and f["statut"] == "candidature"
    assert f["relance_le"] == f["echeance"] == DEMAIN and not f["reponse_le"]
    assert not entretiens.tenus(reg, e) and not entretiens.a_venir(reg)
    assert _etats(f)[3:5] == [("Préparation", "en_cours"), ("Entretien", "")]
    url = "/annonce/%s" % e
    for page in ("/candidatures", "/candidatures?statut=candidature", url):
        html = web.get(page).text
        assert "Réception confirmée" in html and url + "?onglet=entretien" in html
    assert "Aucun entretien prévu" in web.get(url + "?onglet=entretien").text
    data = {"motivation": "Projet local", "exemples": "</textarea><script>1</script>", "questions": "Équipe ?",
            "faite": "1", "retour": "//exemple.invalid"}
    r = web.post(url + "/preparation", data=data, follow_redirects=False)
    assert r.headers["location"].startswith(url + "?onglet=entretien&")
    page = web.get(url + "?onglet=entretien").text
    assert "Projet local" in page and "Équipe ?" in page and "&lt;/textarea&gt;" in page
    f = _relire(reg).get(e)
    assert f["extra"]["origine"] == "portail"
    assert _etats(f)[3:5] == [("Préparation", "faite"), ("Entretien", "en_cours")]
    web.post(url + "/preparation", data={"motivation": "x" * 5001})
    assert reg.get(e)["extra"] == f["extra"]
    courrier.traiter(reg, [_mail("Votre entretien", "Nous vous invitons à un entretien.", "tour", AUJ.isoformat())])
    assert "Projet local" in web.get(url + "?onglet=entretien").text
    assert _etats(reg.get(e), entretiens.liste(reg, e))[3] == ("Préparation", "en_cours")
    assert not entretiens.a_venir(reg)


def test_confirmation_complete_invitation_et_declenche_preparation(web, reg):
    from jobsearch import courrier
    e = annonce(reg, entreprise="Exemple SA", statut="candidature", postulee_le=HIER)
    proposition = _mail("Votre entretien", "Quelles sont vos disponibilités ?", "proposition", HIER)
    confirmation = _mail("Confirmation de notre entretien", "Le %s à 14h30." % DEMAIN, "fixe", AUJ.isoformat())
    bilan = courrier.traiter(reg, [confirmation, proposition, confirmation])
    assert bilan["appliques"] == 2 and bilan["deja_vus"] == 1
    [x] = entretiens.tenus(reg, e)
    assert (x["date"], x["heure"], x["a_confirmer"]) == (DEMAIN, "14:30", False)
    assert x["courrier"]["objet"] == confirmation["subject"]
    f = reg.get(e)
    assert f["statut"] == "entretien" and f["echeance"] == DEMAIN and f["reponse_le"] == HIER
    assert f["prochaine_action"] == "Préparer l'entretien"
    assert len(entretiens.a_venir(reg)) == 1
    assert "14:30" in web.get("/annonce/%s?onglet=entretien" % e).text
    entretiens.modifier(reg, e, x["id"], {"date": DEMAIN, "heure": "15h", "notes": "Note privée"})
    reg.commit()
    courrier.traiter(reg, [dict(confirmation, internet_message_id="rappel")])
    [x] = entretiens.tenus(reg, e)
    assert x["notes"] == "Note privée" and x["heure"] == "15:00"


def test_confirmation_a_trancher_puis_appliquee_manuellement(reg):
    from jobsearch import courrier
    a = annonce(reg, entreprise="Exemple SA", titre="Analyste", statut="candidature", postulee_le=HIER)
    b = annonce(reg, entreprise="Exemple SA", titre="Responsable", statut="candidature", postulee_le=HIER)
    courrier.traiter(reg, [_mail("Interview confirmation", "On %s at 10:00" % DEMAIN, "c", AUJ.isoformat())])
    [c] = courrier.a_trancher(reg)
    assert not entretiens.tenus(reg, a) and not entretiens.tenus(reg, b)
    courrier.clore(reg, c["id"], "applique", b, "entretien")
    assert reg.get(b)["echeance"] == DEMAIN and reg.get(a)["statut"] == "candidature"
    assert not entretiens.tenus(reg, b)[0]["a_confirmer"]


def test_aucune_preparation_active_apres_refus(web, reg):
    e = annonce(reg, statut="refus", accuse_le=HIER)
    assert "onglet=entretien" not in web.get("/annonce/%s" % e).text
    r = web.post("/annonce/%s/preparation" % e, data={"faite": "1"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and not _relire(reg).get(e)["extra"]
    assert web.post("/annonce/inconnue/preparation").status_code == 404
