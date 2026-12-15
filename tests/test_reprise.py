"""Reprise d'une ancienne recherche : annonces et pièces, parcours rattaché, profil complété (reprise.py)."""

import json

import pytest

from conftest import annonce
from jobsearch import config, dossier, entretiens, parcours, profil, reprise
from jobsearch.fingerprint import empreinte


def _export(tmp_path, annonces=None, parcours_=None, profil_=None, fichiers=None):
    """Un dossier export-piston d'essai ; `fichiers` : {chemin relatif: contenu}."""
    racine = tmp_path / "export-piston"
    racine.mkdir(exist_ok=True)
    if annonces is not None:
        (racine / "annonces.json").write_text(json.dumps(
            {"format": "jobsearch-annonces", "version": 1, "source": "Tableur d'essai", "annonces": annonces}),
            encoding="utf-8")
    if parcours_ is not None:
        (racine / "parcours.json").write_text(json.dumps(
            {"format": "jobsearch-parcours", "version": 1, "elements": parcours_, "documents": []}), encoding="utf-8")
    if profil_ is not None:
        (racine / "profil.json").write_text(json.dumps(dict({"format": "jobsearch-profil", "version": 1}, **profil_)),
                                            encoding="utf-8")
    for chemin, contenu in (fichiers or {}).items():
        p = racine / chemin
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(contenu if isinstance(contenu, bytes) else contenu.encode("utf-8"))
    return racine


CANDIDATURE = {
    "ref": "A0042", "entreprise": "Exemple SA", "titre": "Chef·fe de projet digital", "lieu": "Lausanne",
    "canton": "VD", "url": "https://www.exemple.ch/emplois/1234", "source": "site-employeur", "id_source": "1234",
    "publiee_le": "2026-09-01", "texte": "Texte complet de l'annonce. " * 40, "texte_origine": "plateforme",
    "langue": "fr", "taux_min": 80, "taux_max": 100, "permanent": True, "vue_le": "2026-09-02",
    "statut": "entretien", "decision_le": "2026-09-03", "raisons": ["Poste en lien avec mon expérience"],
    "postulee_le": "2026-09-05", "canal_envoi": "formulaire", "accuse_le": "2026-09-05",
    "preuve_jobroom_le": "2026-09-06",
    "entretiens": [{"date": "2026-09-20", "heure": "10:00", "tour": "1er entretien", "avec": "RH", "note": "Bien passé"},
                   {"date": "2026-09-12", "note": "Appel de présélection"}],
    "contacts": [{"role": "recruteuse", "nom": "Alex Exemple", "email": "alex@exemple.ch"}],
    "adresse_employeur": {"rue": "Rue d'Exemple", "numero": "1", "npa": "1000", "ville": "Lausanne"},
    "journal": [{"quand": "2026-09-05 18:40", "texte": "Candidature envoyée par le formulaire du site"},
                {"quand": "pas une date", "texte": "ignorée"}],
    "fichiers": [{"chemin": "fichiers/A0042/Lettre.md", "genre": "lettre", "envoye": True},
                 {"chemin": "fichiers/A0042/CV.pdf", "genre": "cv", "envoye": True}],
    "autres": {"note_statut": "Envoyée par le portail", "relance_prevue_le": "2026-09-15", "occurrences": 2,
               "cree_le_plateforme": "2026-09-02 08:10", "adresse_origine": "registre du commerce",
               "doublons_fusionnes": [{"entreprise": "Exemple", "titre": "Chef de projet digital (H/F)",
                                       "url": "https://jobup.ch/x", "sources": ["jobup"],
                                       "ids_source": ["jobup:abc"], "vue_le": "2026-09-02",
                                       "journal": [{"quand": "2026-09-02 08:00", "texte": "vue · source jobup"}]}]},
}
ECARTEE = {"ref": "A0043", "entreprise": "Autre SA", "titre": "Data Engineer", "source": "jobup", "id_source": "z9",
           "statut": "C", "motif": "Métier exclu", "vue_le": "2026-09-04",
           "journal": [{"quand": "2026-09-04 15:21", "texte": "statut · nouvelle → C"}]}
PIECES = {"fichiers/A0042/Lettre.md": "Lausanne, le 5 septembre 2026\n\nMadame, Monsieur,",
          "fichiers/A0042/CV.pdf": b"%PDF-1.4 essai"}


def test_reprise_nominale(reg, tmp_path):
    racine = _export(tmp_path, [CANDIDATURE, ECARTEE], fichiers=PIECES)
    b = reprise.reprendre(racine, reg)["annonces"]
    assert (b["nouvelles"], b["completees"], b["pieces"], b["dossiers"], b["entretiens"], b["doublons"]) == \
        (2, 0, 2, 1, 1, 1)
    emp = empreinte("Exemple SA", "Chef·fe de projet digital")
    f = reg.get(emp)
    assert f["statut"] == "entretien" and f["postulee_le"] == "2026-09-05" and f["canal_envoi"] == "formulaire"
    assert f["jobroom_saisie_le"] == "2026-09-06" and f["relance_le"] == "2026-09-15"
    assert f["raison_decision"] == ["Poste en lien avec mon expérience"] and f["permanent"] is True
    assert f["cree_le"] == "2026-09-02 08:10" and f["occurrences"] == 2
    assert set(f["ids_source"]) == {"site-employeur:1234", "jobup:abc"}
    assert reg.par_id_source("jobup:abc") == emp                 # le doublon ressorti retrouve la principale
    assert f["extra"]["adresse_employeur"]["origine"] == "registre du commerce"
    assert f["extra"]["contacts"][0]["nom"] == "Alex Exemple"
    assert f["extra"]["note_statut"] == "Envoyée par le portail"
    assert f["extra"]["reprise"]["refs"] == ["A0042"]
    textes = [j["texte"] for j in reg.journal(emp)]
    assert "Candidature envoyée par le formulaire du site" in textes and "ignorée" not in textes
    assert any("réf. A0042" in t for t in textes)
    # Les pièces : un dossier « importe », daté de l'envoi.
    d = dossier.etat(reg, emp)
    assert d["etat"] == "importe" and d["chemin"].endswith("2026-09-05 - Exemple SA - Chef·fe de projet digital")
    assert sorted(p.name for p in (config.DATA / "dossiers").iterdir().__next__().iterdir()) == ["CV.pdf", "Lettre.md"]
    # L'entretien : le dernier en tête, tous dans le corps.
    e = entretiens.lire(emp)
    assert str(e["date"]) == "2026-09-20" and e["heure"] == "10:00" and e["avec"] == "RH"
    assert "2026-09-12" in e["corps"] and "Bien passé" in e["corps"]
    # Le doublon fusionné garde sa fiche, renvoyée à la principale.
    ed = empreinte("Exemple", "Chef de projet digital (H/F)")
    assert ed != emp and reg.get(ed)["statut"] == "doublon" and reg.get(ed)["extra"]["doublon_de"] == emp
    assert reg.get(empreinte("Autre SA", "Data Engineer"))["motif"] == "Métier exclu"


def test_reprise_relancee_ne_double_rien(reg, tmp_path):
    racine = _export(tmp_path, [CANDIDATURE, ECARTEE], fichiers=PIECES)
    reprise.reprendre(racine, reg)
    emp = empreinte("Exemple SA", "Chef·fe de projet digital")
    journal = len(reg.journal(emp))
    b = reprise.reprendre(racine, reg)["annonces"]
    assert b["deja_reprises"] == 2 and b["nouvelles"] == b["completees"] == b["pieces"] == 0
    assert len(reg.journal(emp)) == journal
    assert len(list((config.DATA / "dossiers").iterdir())) == 1


def test_fiche_connue_completee_et_statut_avance(reg, tmp_path):
    emp = annonce(reg, entreprise="Exemple SA", titre="Chef·fe de projet digital", statut="C",
                  motif="Pré-tri : taux", texte="court", texte_origine="extrait", vue_le="2026-09-10",
                  lieu="Lausanne VD")
    b = reprise.reprendre(_export(tmp_path, [CANDIDATURE]), reg)["annonces"]
    assert (b["nouvelles"], b["completees"], b["statut_avance"]) == (0, 1, 1)
    f = reg.get(emp)
    assert f["statut"] == "entretien" and f["motif"] is None            # le motif d'écart ne suit pas
    assert f["texte_origine"] == "plateforme" and len(f["texte"]) > 100  # l'extrait cède au texte complet
    assert f["lieu"] == "Lausanne VD" and f["vue_le"] == "2026-09-02"   # rien d'écrasé ; première vue la plus ancienne
    assert any("statut C → entretien" in j["texte"] for j in reg.journal(emp))


def test_fiche_plus_avancee_ne_recule_pas(reg, tmp_path):
    emp = annonce(reg, entreprise="Autre SA", titre="Data Engineer", statut="candidature", postulee_le="2026-10-01")
    reprise.reprendre(_export(tmp_path, [ECARTEE]), reg)
    f = reg.get(emp)
    assert f["statut"] == "candidature" and f["postulee_le"] == "2026-10-01" and not f.get("motif")


def test_identifiant_connu_et_doublon_cibles(reg, tmp_path):
    # Même identifiant de plateforme, intitulé écrit autrement : la fiche connue est complétée.
    emp = annonce(reg, entreprise="Autre", titre="Data Engineer (m/w/d) Lausanne", ids_source=["jobup:z9"])
    # Un doublon de Piston renvoie à sa principale.
    p = annonce(reg, entreprise="Principale SA", titre="UX Lead")
    annonce(reg, entreprise="Exemple SA", titre="Chef·fe de projet digital", statut="doublon",
            extra={"doublon_de": p})
    b = reprise.reprendre(_export(tmp_path, [ECARTEE, dict(CANDIDATURE, fichiers=[])]), reg)["annonces"]
    assert b["completees"] == 2
    assert reg.get(emp)["statut"] == "C"
    assert reg.get(p)["statut"] == "entretien" and reg.get(empreinte("Exemple SA", "Chef·fe de projet digital"))[
        "statut"] == "doublon"


def test_annonces_ecartees_et_pieces_hors_export(reg, tmp_path):
    (tmp_path / "secret.txt").write_text("hors de l'export", encoding="utf-8")
    racine = _export(tmp_path, [
        {"ref": "A1", "entreprise": "X", "titre": "", "statut": "C"},
        {"ref": "A2", "entreprise": "X", "titre": "Y", "statut": "A"},
        {"ref": "A3", "entreprise": "X", "titre": "Z", "statut": "doublon"},
        {"entreprise": "X", "titre": "W", "statut": "C"},
        dict(ECARTEE, fichiers=[{"chemin": "../secret.txt", "genre": "autre"},
                                {"chemin": "fichiers/A0043/absent.pdf", "genre": "cv"}]),
    ])
    b = reprise.reprendre(racine, reg)["annonces"]
    assert len(b["ecartees"]) == 4 and b["nouvelles"] == 1
    assert b["pieces"] == 0 and len(b["pieces_absentes"]) == 2
    assert not (config.DATA / "dossiers").exists() or not any((config.DATA / "dossiers").iterdir())


@pytest.mark.parametrize("contenu, message", [
    ("{pas du json", "JSON illisible"),
    (json.dumps({"format": "autre", "annonces": []}), "jobsearch-annonces"),
    (json.dumps({"format": "jobsearch-annonces", "version": 2, "annonces": []}), "version 2"),
    (json.dumps({"format": "jobsearch-annonces", "version": 1}), "« annonces » manque"),
])
def test_fichier_refuse(reg, tmp_path, contenu, message):
    racine = tmp_path / "export"
    racine.mkdir()
    (racine / "annonces.json").write_text(contenu, encoding="utf-8")
    with pytest.raises(reprise.RepriseInvalide, match=message):
        reprise.reprendre(racine, reg)


def test_dossier_vide_ou_absent(reg, tmp_path):
    with pytest.raises(reprise.RepriseInvalide, match="introuvable"):
        reprise.reprendre(tmp_path / "nulle-part", reg)
    with pytest.raises(reprise.RepriseInvalide, match="ni annonces.json"):
        reprise.reprendre(tmp_path, reg)


def test_dossier_importe_jamais_reecrit(reg, tmp_path):
    retenue = dict(CANDIDATURE, ref="A0050", statut="retenue", postulee_le=None, entretiens=[], autres={},
                   fichiers=[{"chemin": "fichiers/A0042/Lettre.md", "genre": "lettre"}])
    reprise.reprendre(_export(tmp_path, [retenue], fichiers=PIECES), reg)
    emp = empreinte("Exemple SA", "Chef·fe de projet digital")
    d = dossier.etat(reg, emp)
    lettre = (dossier.Path(d["chemin"]) / "Lettre.md").read_text(encoding="utf-8")
    assert dossier.mettre_a_date(reg, emp) is None                       # pas redatée au jour
    assert (dossier.Path(d["chemin"]) / "Lettre.md").read_text(encoding="utf-8") == lettre
    assert emp not in [f["empreinte"] for f in dossier.a_produire(reg)]   # pas refaite au passage du matin
    assert dossier.libelle(d) == "Dossier repris de l'ancienne recherche"


def test_piston_garde_son_dossier(reg, tmp_path):
    emp = annonce(reg, entreprise="Exemple SA", titre="Chef·fe de projet digital", statut="retenue")
    dossier._schema(reg)
    reg.cx.execute("INSERT INTO dossiers (empreinte, etat, chemin) VALUES (?,?,?)", (emp, "pret", "/nulle/part"))
    reprise.reprendre(_export(tmp_path, [CANDIDATURE], fichiers=PIECES), reg)
    assert dossier.etat(reg, emp)["chemin"] == "/nulle/part"
    p = reg.get(emp)["extra"]["reprise"]["pieces"][0]
    assert p["dossier"].endswith("(ancienne base)") and len(p["pieces"]) == 2


# --- Parcours ------------------------------------------------------------------------------------


def _parcours_existant(reg):
    parcours._schema(reg)
    poste = parcours.ajouter(reg, "poste", "Designer", organisation="Exemple", debut="01.2020", fin="", origine="cv")
    parcours.ajouter(reg, "poste", "Graphiste", organisation="Exemple", debut="01.2015", fin="12.2019", origine="cv")
    parcours.ajouter(reg, "certification", "Scrum Product Owner", organisation="Scrum Org", fin="2021", origine="cv")
    parcours.ajouter(reg, "langue", "English", detail="Courant (C1)", origine="cv")
    reg.commit()
    return poste


EXPORT_PARCOURS = [
    {"genre": "poste", "titre": "Lead Designer", "organisation": "Exemple SA", "debut": "03.2020", "fin": "12.2022",
     "detail": "Périmètre : une équipe de quatre.", "origine": "cv",
     "enfants": [{"genre": "realisation", "titre": "Refonte du parcours client", "origine": "cv"}]},
    {"genre": "certification", "titre": "Certified Scrum Product Owner (CSPO)", "organisation": "Scrum Alliance",
     "fin": "2021"},
    {"genre": "langue", "titre": "Anglais", "detail": "Courant (C1)"},
    {"genre": "langue", "titre": "Allemand"},
    {"genre": "formation", "titre": "Bachelor en design", "organisation": "Haute école Exemple", "fin": "2014"},
]


def test_parcours_rattache_aux_experiences_saisies(reg, tmp_path):
    poste = _parcours_existant(reg)
    b = reprise.reprendre(_export(tmp_path, parcours_=EXPORT_PARCOURS), reg, avec_profil=False)["parcours"]
    els = parcours.elements(reg)
    sous = [e for e in els if e["parent"] == poste]
    assert [e["titre"] for e in sous] == ["Refonte du parcours client"]
    assert len([e for e in els if e["genre"] == "poste"]) == 2                    # pas de second « Designer »
    assert parcours.element(reg, poste)["detail"] == "Périmètre : une équipe de quatre."
    assert parcours.element(reg, poste)["debut"] == "01.2020"                     # la date saisie fait foi
    assert ("Designer", "03.2020–12.2022", "01.2020–") in b["dates_differentes"]
    assert {e["titre"] for e in els if e["genre"] == "langue"} == {"English", "Allemand"}
    assert {e["titre"] for e in els if e["genre"] == "certification"} == {"Scrum Product Owner"}
    assert "Bachelor en design" in {e["titre"] for e in els if e["genre"] == "formation"}


def test_parcours_ajoute_a_cote(reg, tmp_path):
    _parcours_existant(reg)
    reprise.reprendre(_export(tmp_path, parcours_=EXPORT_PARCOURS), reg, parcours_mode="ajouter", avec_profil=False)
    assert len([e for e in parcours.elements(reg) if e["genre"] == "poste"]) == 3


def test_correspondant_cas_limites():
    existants = [{"id": 1, "genre": "poste", "titre": "Designer", "organisation": "Exemple", "debut": "", "fin": ""},
                 {"id": 2, "genre": "poste", "titre": "Chef", "organisation": "Autre SA", "debut": "2010", "fin": "2012"}]
    # Sans dates : il faut des intitulés proches.
    assert reprise.correspondant({"genre": "poste", "titre": "Designer senior", "organisation": "Exemple SA"},
                                 existants)["id"] == 1
    assert reprise.correspondant({"genre": "poste", "titre": "Comptable", "organisation": "Exemple"}, existants) is None
    # Même employeur, périodes disjointes : pas le même poste.
    assert reprise.correspondant({"genre": "poste", "titre": "Chef", "organisation": "Autre", "debut": "2015",
                                  "fin": "2016"}, existants) is None
    # Une formation sans école : reconnue à son intitulé, jamais rapprochée d'une autre.
    ecoles = [{"id": 3, "genre": "formation", "titre": "Bachelor AI Specialist", "organisation": "École"}]
    assert reprise.correspondant({"genre": "formation", "titre": "Brevet AI Specialist (en cours)"}, ecoles)["id"] == 3
    assert reprise.correspondant({"genre": "formation", "titre": "Maturité", "organisation": ""}, ecoles) is None
    # Déjà pris par un autre élément importé.
    assert reprise.correspondant({"genre": "poste", "titre": "Designer", "organisation": "Exemple"}, existants,
                                 {1}) is None
    # Une parenthèse dans l'employeur ne le confond pas avec un autre.
    assert reprise.correspondant({"genre": "poste", "titre": "Chef", "organisation": "Nouvelle SA (rachetée par Autre)",
                                  "debut": "2010", "fin": "2011"}, existants) is None


# --- Profil --------------------------------------------------------------------------------------


def test_profil_complete_sans_rien_ecraser(reg, tmp_path):
    avant = profil.charger()
    b = reprise.reprendre(_export(tmp_path, profil_={
        "identite": {"prenom": "Autre", "civilite": "Personne", "date_naissance": "1990-02-06", "nationalite": "Suisse"},
        "recherche": {"cantons": ["vd", "GE"], "postes": [{"intitule": "UX Lead", "variantes": ["Head of UX"]}],
                      "entreprises": ["Exemple SA"]},
        "exclusions": {"mots_titre": ["stage"]},
        "evaluation": {"criteres": {"teletravail": "présence"}, "angles": ["UX leadership", "Nouvel angle"]},
        "dossier": {"certifications": [{"titre": "Certified Scrum Product Owner", "organisme": "Scrum Alliance",
                                        "date": "2021"}],
                    "langues": [{"langue": "Italien", "niveau": "Avancé (B2)"}]},
        "objectifs": {"semaine_min": 3}}), reg, parcours_mode="non")["profil"]
    p = profil.charger()
    assert p["identite"]["prenom"] == avant["identite"]["prenom"]               # rien d'écrasé
    assert p["identite"]["date_naissance"] == "06.02.1990" and p["identite"]["nationalite"] == "Suisse"
    assert "civilite" not in p["identite"]                                      # hors de la liste : ignorée
    assert p["recherche"]["cantons"] == ["VD", "GE"]
    assert [x["intitule"] for x in p["recherche"]["postes"]] == ["UX Lead"]
    assert p["evaluation"]["angles"][-1] == "Nouvel angle" and p["evaluation"]["angles"].count("UX leadership") == 1
    assert p["evaluation"]["criteres"] == avant["evaluation"]["criteres"]       # ancienne forme : intouchée
    assert p["objectifs"]["semaine_min"] == 3
    assert b["certifications"] == 1 and b["langues"] == 1
    assert any("Italien" in l for l in p["dossier"]["langues"])



def test_profil_ancienne_civilite_mx_reprise_en_neutre(reg, tmp_path):
    p = profil.charger()
    profil._poser_civilite(p, "")
    profil.ecrire(p)
    reprise.reprendre(_export(tmp_path, profil_={"identite": {"civilite": "Mx"}}), reg, parcours_mode="non")
    assert profil.charger()["identite"]["civilite"] == "Neutre"

def test_profil_reconnait_ses_lignes_sous_un_autre_nom():
    profil.ecrire(dict(profil.charger(), dossier={
        "certifications": ["Scrum Product Owner | Scrum Org | 2021"], "langues": ["English | Courant (C1)"],
        "formations": ["Bachelor of Design | Haute école Exemple | 2014"]}))
    b = reprise.completer_profil({"dossier": {
        "certifications": [{"titre": "Certified Scrum Product Owner (CSPO)", "organisme": "Scrum Alliance"},
                           {"titre": "Google AI Professional Certificate", "organisme": "Google", "date": "09.2026"}],
        "formations": [{"titre": "Bachelor en design", "etablissement": "Haute école Exemple", "date": "2014"}],
        "langues": [{"langue": "Anglais", "niveau": "Courant (C1)"}, {"langue": "Allemand"}]}})
    assert b == {"certifications": 1, "langues": 1}
    p = profil.charger()["dossier"]
    assert p["certifications"][-1].startswith("Google AI Professional Certificate") and p["langues"][-1] == "Allemand"
