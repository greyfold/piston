"""Tests de fonctionnalités et cas limites : entretiens, téléphone, pays,
pré-remplissage VM, adéquation, dates et formatage.
"""

from __future__ import annotations

import datetime as dt

import pytest

from conftest import annonce
from jobsearch import adequation, dates, entretiens, formatage, pays, preremplir_vm, telephone


# ---------------------------------------------------------------------------
# entretiens.py
# ---------------------------------------------------------------------------

def test_entretiens_lire_absent_et_sans_frontmatter(tmp_path, monkeypatch):
    monkeypatch.setattr(entretiens, "DATA", tmp_path)
    assert entretiens.lire("inexistante") is None

    d = entretiens.dossier()
    d.mkdir(parents=True)
    (d / "sans_tete.md").write_text("Notes libres sans entête YAML.\n", encoding="utf-8")
    f = entretiens.lire("sans_tete")
    assert f is not None
    assert f["date"] is None and f["heure"] == ""
    assert f["corps"] == "Notes libres sans entête YAML."


def test_entretiens_lire_frontmatter_et_heure_entier_yaml(tmp_path, monkeypatch):
    """En YAML 1.1, 13:30 non cité est lu comme un entier (810 minutes) : entretiens._heure le rétablit."""
    monkeypatch.setattr(entretiens, "DATA", tmp_path)
    d = entretiens.dossier()
    d.mkdir(parents=True)
    (d / "abc123.md").write_text(
        "---\n"
        "date: 2026-12-10\n"
        "heure: 13:30\n"
        "lieu: Lausanne\n"
        "avec: Marie Exemple\n"
        "---\n\n"
        "## Points clés\n\nPréparer les questions.\n",
        encoding="utf-8",
    )
    f = entretiens.lire("abc123")
    assert f["date"] == dt.date(2026, 12, 10)
    assert f["heure"] == "13:30"
    assert f["lieu"] == "Lausanne"
    assert f["avec"] == "Marie Exemple"
    assert "## Points clés" in f["corps"]


def test_entretiens_lire_date_invalide_et_frontmatter_vide(tmp_path, monkeypatch):
    monkeypatch.setattr(entretiens, "DATA", tmp_path)
    d = entretiens.dossier()
    d.mkdir(parents=True)
    (d / "date_ko.md").write_text("---\ndate: pas-une-date\nheure:\n---\nCorps", encoding="utf-8")
    f = entretiens.lire("date_ko")
    assert f["date"] is None and f["heure"] == "" and f["corps"] == "Corps"

    (d / "tete_vide.md").write_text("---\n\n---\nTexte seul", encoding="utf-8")
    f2 = entretiens.lire("tete_vide")
    assert f2["date"] is None and f2["corps"] == "Texte seul"


def test_entretiens_a_venir_tri_filtrage_statut_et_prefixe(reg, tmp_path, monkeypatch):
    monkeypatch.setattr(entretiens, "DATA", tmp_path)
    # Sans dossier entretiens/ -> liste vide
    assert entretiens.a_venir(reg, aujourdhui=dt.date(2026, 11, 20)) == []

    e_tard = annonce(reg, entreprise="Alpha SA", titre="PM", statut="entretien")
    e_tot = annonce(reg, entreprise="Beta SA", titre="Lead", statut="candidature")
    e_passe = annonce(reg, entreprise="Ancienne SA", titre="PO", statut="entretien")
    e_refus = annonce(reg, entreprise="Refus SA", titre="PM", statut="refus")
    e_ecarte = annonce(reg, entreprise="Ecarte SA", titre="PM", statut="C")

    d = entretiens.dossier()
    d.mkdir(parents=True)
    # Préfixe court d'empreinte accepté par reg.resoudre()
    (d / f"{e_tard[:8]}.md").write_text("---\ndate: 2026-11-22\nheure: '14:00'\n---\nTard", encoding="utf-8")
    (d / f"{e_tot}.md").write_text("---\ndate: 2026-11-20\nheure: '09:30'\n---\nAujourd'hui", encoding="utf-8")
    (d / f"{e_passe}.md").write_text("---\ndate: 2026-11-19\nheure: '10:00'\n---\nHier", encoding="utf-8")
    (d / f"{e_refus}.md").write_text("---\ndate: 2026-11-21\nheure: '11:00'\n---\nRefus", encoding="utf-8")
    (d / f"{e_ecarte}.md").write_text("---\ndate: 2026-11-21\nheure: '12:00'\n---\nEcarte", encoding="utf-8")
    (d / "inconnue.md").write_text("---\ndate: 2026-11-21\nheure: '15:00'\n---\nOrphelin", encoding="utf-8")

    res = entretiens.a_venir(reg, aujourdhui=dt.date(2026, 11, 20))
    assert [r["_annonce"]["entreprise"] for r in res] == ["Beta SA", "Alpha SA"]
    assert res[0]["heure"] == "09:30" and res[1]["heure"] == "14:00"


# ---------------------------------------------------------------------------
# telephone.py
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "brut,pays_code,attendu",
    [
        ("0791234567", "CH", "+41 79 123 45 67"),
        ("+41 79 123 45 67", "CH", "+41 79 123 45 67"),
        ("0041 79 123 45 67", "CH", "+41 79 123 45 67"),
        ("+410791234567", "CH", "+41 79 123 45 67"),
        ("06 12 34 56 78", "FR", "+33 6 12 34 56 78"),
        ("+33 6 12 34 56 78", None, "+33 6 12 34 56 78"),
        ("+1 415 555 0199", None, "+1 (415) 555-0199"),
        ("+44 07700 900123", None, "+44 7700 900123"),
        ("0791234567999999", "CH", "+41 79 123 45 67"),   # tronqué au masque
        ("", "CH", ""),
        ("   ---   ", "CH", ""),
        ("+41", "CH", ""),                                # indicatif seul sans chiffre national
    ],
)
def test_telephone_normaliser_cas_limites(brut, pays_code, attendu):
    assert telephone.normaliser(brut, pays=pays_code) == attendu


def test_telephone_pays_de_et_decomposer():
    assert telephone.pays_de("+41 79 000 00 00") == "CH"
    assert telephone.pays_de("0033 6 12 34 56 78") == "FR"
    assert telephone.pays_de("+1 212 555 0100") == "US"
    assert telephone.pays_de("+1 514 555 0100", defaut="CA") == "CA"   # indicatif partagé conserve le défaut
    assert telephone.pays_de("079 123 45 67", defaut="CH") == "CH"
    assert telephone.pays_de("+999 12345", defaut="FR") == "FR"       # indicatif inconnu -> défaut
    assert telephone.decomposer("+41 79 123 45 67") == ("CH", "791234567")
    assert telephone.masque("US") == "(###) ###-####"
    assert telephone.masque("LI") is None                             # sans masque spécifique


# ---------------------------------------------------------------------------
# pays.py
# ---------------------------------------------------------------------------

def test_pays_region_des_cantons_et_tri():
    assert pays.region_des_cantons([]) == ""
    assert pays.region_des_cantons(["INCONNU"]) == ""
    assert pays.region_des_cantons(["VD", "GE"]) == "Suisse romande"
    assert pays.region_des_cantons(["TI"]) == "Suisse italienne"
    assert pays.region_des_cantons(["ZH", "BE"]) == "Suisse alémanique"
    assert pays.region_des_cantons(["VD", "ZH"]) == "Suisse"
    assert pays.region_des_cantons(["VD", "TI"]) == "Suisse"
    # La liste des États est triée sans tenir compte des accents (Égypte avant Espagne)
    assert pays.TOUS.index("Égypte") < pays.TOUS.index("Espagne")
    assert "Suisse" in pays.TOUS and "France" in pays.TOUS


# ---------------------------------------------------------------------------
# preremplir_vm.py
# ---------------------------------------------------------------------------

def test_preremplir_vm_formulaire_succes_et_evenement_envoi(monkeypatch):
    evenements = []
    monkeypatch.setattr(preremplir_vm, "noter", evenements.append)
    monkeypatch.setattr(
        preremplir_vm,
        "donnees",
        lambda: {
            "type": "pre-formulaire",
            "empreinte": "emp123",
            "lien": "https://exemple.ch/postuler",
            "valeurs": {"prenom": "Camille"},
            "documents": {},
        },
    )

    def faux_employeur(lien, valeurs, docs, a_l_envoi=None):
        assert lien == "https://exemple.ch/postuler"
        msg = a_l_envoi("https://exemple.ch/merci")
        assert "Marquer envoyée" in msg

    monkeypatch.setattr(preremplir_vm.navigateur, "preremplir_employeur", faux_employeur)
    assert preremplir_vm.main() == 0
    assert evenements[0] == {"type": "envoyee", "empreinte": "emp123", "url": "https://exemple.ch/merci"}
    assert evenements[-1]["etat"] == "fait"


def test_preremplir_vm_jobroom_et_cas_erreurs(monkeypatch):
    evenements = []
    monkeypatch.setattr(preremplir_vm, "noter", evenements.append)
    monkeypatch.setattr(
        preremplir_vm,
        "donnees",
        lambda: {"type": "pre-jobroom", "preuves": [{"empreinte": "emp456", "valeurs": {}, "jetons": ["a"]}]},
    )

    def faux_lot(preuves, signaler):
        signaler({"type": "jobroom_connecte"})
        signaler({"type": "jobroom_fait", "empreinte": preuves[0]["empreinte"], "deja": False})
        return "fait", "1 preuve(s) saisie(s)"
    monkeypatch.setattr(preremplir_vm.navigateur, "saisir_preuves_jobroom", faux_lot)
    assert preremplir_vm.main() == 0
    assert any(e.get("type") == "jobroom_fait" and e["empreinte"] == "emp456" for e in evenements)
    assert evenements[-1] == {"type": "etat", "etat": "fait", "message": "1 preuve(s) saisie(s)"}

    # Connexion non faite : la saisie s'arrête, code 1
    evenements.clear()
    monkeypatch.setattr(preremplir_vm.navigateur, "saisir_preuves_jobroom",
                        lambda preuves, signaler: ("arret", "connexion à Job-Room non faite"))
    assert preremplir_vm.main() == 1
    assert evenements == [{"type": "etat", "etat": "arret", "message": "connexion à Job-Room non faite"}]

    # Type inconnu -> arrêt + code 1
    evenements.clear()
    monkeypatch.setattr(preremplir_vm, "donnees", lambda: {"type": "inconnu"})
    assert preremplir_vm.main() == 1
    assert evenements == [{"type": "etat", "etat": "arret", "message": "tâche de pré-remplissage inconnue"}]

    # Navigateur occupé -> arrêt + code 1
    evenements.clear()
    monkeypatch.setattr(
        preremplir_vm,
        "donnees",
        lambda: {"type": "pre-formulaire", "empreinte": "e", "lien": "u", "valeurs": {}, "documents": {}},
    )

    def occupe(*_a, **_k):
        raise preremplir_vm.navigateur.NavigateurOccupe("Chrome déjà ouvert")

    monkeypatch.setattr(preremplir_vm.navigateur, "preremplir_employeur", occupe)
    assert preremplir_vm.main() == 1
    assert evenements == [{"type": "etat", "etat": "arret", "message": "Chrome déjà ouvert"}]

    # Exception imprévue -> message tronqué à 200 caractères
    evenements.clear()

    def plante(*_a, **_k):
        raise RuntimeError("X" * 300)

    monkeypatch.setattr(preremplir_vm.navigateur, "preremplir_employeur", plante)
    assert preremplir_vm.main() == 1
    assert evenements[0]["etat"] == "arret"
    assert len(evenements[0]["message"]) < 240


# ---------------------------------------------------------------------------
# adequation.py, formatage.py et dates.py — cas limites
# ---------------------------------------------------------------------------

def test_adequation_normaliser_bornes_doublons_et_sans_objet():
    entrees = [
        adequation.Categorie(
            categorie="langues", demande=False, note=95, synthese="  Non exigé  ",
            atouts=["Français"], ecarts=["Allemand"],
        ),
        adequation.Categorie(
            categorie="competences", demande=True, note=140, synthese=" Bon niveau ",
            atouts=["A1", " ", "A2", "A3", "A4", "A5"], ecarts=["", "E1"],
        ),
        # Doublon de catégorie ignoré
        adequation.Categorie(
            categorie="competences", demande=True, note=10, synthese="Doublon", atouts=[], ecarts=[],
        ),
    ]
    out = adequation.normaliser(entrees)
    # Ordre canonique : competences avant langues
    assert [c.categorie for c in out] == ["competences", "langues"]
    assert out[0].note == 100 and len(out[0].atouts) == adequation.MAX_POINTS and out[0].ecarts == ["E1"]
    assert out[1].note == 0 and out[1].atouts == [] and out[1].ecarts == []

    # lire() et resume() sur résultat vide ou partiel
    assert adequation.lire(None) == []
    assert adequation.resume({}) == ""
    assert adequation.niveau(80) == "haute"
    assert adequation.niveau(60) == "moyenne"
    assert adequation.niveau(59) == "basse"


def test_formatage_xss_entrees_vides_et_urls_piegees():
    assert str(formatage.annonce_html("")) == ""
    assert str(formatage.annonce_html(None)) == ""
    rendu = str(formatage.annonce_html('<script>alert("xss")</script>\n- Item <b>gras</b>\nhttps://exemple.ch/?a=1&b=2'))
    assert "<script>" not in rendu and "&lt;script&gt;" in rendu
    assert "<b>" not in rendu and "&lt;b&gt;" in rendu
    assert 'href="https://exemple.ch/?a=1&amp;b=2"' in rendu
    assert 'rel="noopener noreferrer"' in rendu


def test_dates_delai_cas_limites():
    assert dates.delai_postulation("") is None
    assert dates.delai_postulation(None) is None
    assert dates.delai_postulation("Date limite : 31.02.2026") is None   # date impossible
    assert dates.delai_postulation("Délai de postulation : 15 novembre 2026") == "2026-11-15"
