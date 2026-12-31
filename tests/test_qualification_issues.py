"""Qualification des issues et backlog (.github/scripts/issues_agents.py, workflow qualification-issues.yml) : les
agents ne font que décider ; le script n'applique que ce qui entre dans ses bornes (verdicts, étiquettes,
priorités, longueurs), ne ferme une issue que si l'agent en est sûr, et le workflow ne donne aux agents ni outil
d'écriture ni le jeton du projet. GitHub est remplacé par un faux `gh`."""
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

RACINE = Path(__file__).resolve().parents[1]
SCRIPT = RACINE / ".github" / "scripts" / "issues_agents.py"
WORKFLOW = RACINE / ".github" / "workflows" / "qualification-issues.yml"
AGENTS = RACINE / ".github" / "agents"


@pytest.fixture
def ia():
    spec = importlib.util.spec_from_file_location("issues_agents", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FauxGh:
    """Enregistre les appels à `gh` et rend des réponses préparées, d'après le début de la commande."""

    def __init__(self, etiquettes=(), labels_issue=(), projets=None, champs=None, elements=None, total=0):
        self.appels = []
        self.etiquettes = list(etiquettes)
        self.labels_issue = list(labels_issue)
        self.projets = projets if projets is not None else [{"number": 3, "id": "PVT_1", "title": "Piston — Backlog"}]
        self.champs = champs if champs is not None else [
            {"id": "F_STATUS", "name": "Status", "options": [{"id": "o_todo", "name": "Todo"},
                                                            {"id": "o_prog", "name": "In Progress"}]},
            {"id": "F_PRIO", "name": "Priorité", "options": [{"id": "o_%s" % p, "name": p} for p in
                                                             ("P0", "P1", "P2", "P3")]},
            {"id": "F_EFF", "name": "Effort", "options": [{"id": "o_%s" % e, "name": e} for e in
                                                          ("S", "M", "L", "XL")]},
            {"id": "F_CAT", "name": "Catégorie", "options": [{"id": "o_err", "name": "Erreur"},
                                                         {"id": "o_aml", "name": "Amélioration"},
                                                         {"id": "o_q", "name": "Question"}]},
            {"id": "F_ZONE", "name": "Zone"}, {"id": "F_VER", "name": "Version visée"},
            {"id": "F_ETAPE", "name": "Prochaine étape"}, {"id": "F_ORIG", "name": "Issue d'origine"},
        ]
        self.elements = elements if elements is not None else [{"id": "PVTI_ancien", "content": {"number": 4}}]
        self.total = total
        self.cree = 0

    def __call__(self, *args, entree=None):
        self.appels.append((args, entree))
        a = list(args)
        if a[:2] == ["label", "list"]:
            return json.dumps([{"name": n} for n in self.etiquettes])
        if a[:2] == ["issue", "view"]:
            return json.dumps({"labels": [{"name": n} for n in self.labels_issue]})
        if a[:2] == ["api", "-X"]:
            return "%d\n" % self.total
        if a[:2] == ["project", "list"]:
            return json.dumps({"projects": self.projets})
        if a[:2] == ["project", "field-list"]:
            return json.dumps({"fields": self.champs})
        if a[:2] == ["project", "item-list"]:
            return json.dumps({"items": self.elements})
        if a[:2] in (["project", "item-add"], ["project", "item-create"]):
            self.cree += 1
            return json.dumps({"id": "PVTI_nouveau%d" % self.cree})
        return ""

    def commandes(self, *debut):
        return [a for a, _ in self.appels if list(a[:len(debut)]) == list(debut)]


def _qualif(**kw):
    d = {"verdict": "qualifie", "sur": False, "issue_liee": None, "type": "erreur", "etiquettes": ["bug"],
         "resume": "Le besoin. Fait quand : ça marche.", "correction": "", "commentaire": "Merci, c'est noté."}
    d.update(kw)
    return json.dumps(d)


def _plan(**kw):
    d = {"priorite": "P1", "effort": "M", "statut": "a_faire", "zone": "Liste des annonces",
         "version_visee": "0.7.4", "prochaine_etape": "Reproduire.", "taches": [], "reprioriser": []}
    d.update(kw)
    return json.dumps(d)


# --- Le product owner -----------------------------------------------------------------------------------------


def test_qualifie_etiquettes_commentaire_sans_fermeture(ia, monkeypatch):
    faux = FauxGh(etiquettes=["bug"])
    monkeypatch.setattr(ia, "gh", faux)
    assert ia.qualifier(18, _qualif(etiquettes=["bug", "wontfix", "inventée"])) == "qualifie"
    edit = faux.commandes("issue", "edit")[0]
    assert edit[edit.index("--add-label") + 1] == "qualifié,bug"     # seules les étiquettes de sujet permises
    assert "--remove-label" not in edit
    (_, corps), = [(a, e) for a, e in faux.appels if a[:2] == ("issue", "comment")]
    assert corps.startswith("Merci, c'est noté.") and "product owner" in corps
    assert not faux.commandes("issue", "close")
    crees = [a[2] for a in faux.commandes("label", "create")]
    assert set(crees) == set(ia.ETIQUETTES)


@pytest.mark.parametrize("verdict, raison", [("doublon", "not planned"), ("deja_corrige", "completed"),
                                             ("indesirable", "not planned")])
def test_ferme_seulement_si_sur(ia, monkeypatch, verdict, raison):
    for sur, ferme in ((True, True), (False, False)):
        faux = FauxGh()
        monkeypatch.setattr(ia, "gh", faux)
        ia.qualifier(18, _qualif(verdict=verdict, sur=sur, issue_liee=7, commit="4d506bc"))
        fermetures = faux.commandes("issue", "close")
        assert bool(fermetures) is ferme
        if ferme:
            assert fermetures[0][-1] == raison


def test_doublon_sans_issue_liee_ou_de_lui_meme_reste_ouvert(ia, monkeypatch):
    for liee in (None, 18, "abc", -3, True):
        faux = FauxGh()
        monkeypatch.setattr(ia, "gh", faux)
        ia.qualifier(18, _qualif(verdict="doublon", sur=True, issue_liee=liee, commentaire=""))
        assert not faux.commandes("issue", "close")


def test_deja_corrige_sans_commit_verifie_reste_ouvert(ia, monkeypatch):
    for commit in ("", "zzz1234", "abc", None):
        faux = FauxGh()
        monkeypatch.setattr(ia, "gh", faux)
        ia.qualifier(18, _qualif(verdict="deja_corrige", sur=True, correction="0.7.4", commit=commit))
        assert not faux.commandes("issue", "close")


def test_deja_corrige_cite_le_commit_et_le_code(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    ia.qualifier(18, _qualif(verdict="deja_corrige", sur=True, correction="0.7.4", commit="40F2F181B78A",
                             fichier="src/jobsearch/web/app.py:812", commentaire="Corrigé dans la 0.7.4."))
    (_, corps), = [(a, e) for a, e in faux.appels if a[:2] == ("issue", "comment")]
    assert corps.startswith("Corrigé dans la 0.7.4.")
    assert "commit [`40f2f18`](https://github.com/greyfold/piston/commit/40f2f181b78a)" in corps
    assert ("code [`src/jobsearch/web/app.py:812`](https://github.com/greyfold/piston/blob/40f2f181b78a/"
            "src/jobsearch/web/app.py#L812)") in corps
    assert faux.commandes("issue", "close")


def test_en_cours_sans_commit_pointe_le_code_de_develop(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    ia.qualifier(18, _qualif(verdict="en_cours", correction="feature/x", fichier="src/jobsearch/db.py"))
    (_, corps), = [(a, e) for a, e in faux.appels if a[:2] == ("issue", "comment")]
    assert "code [`src/jobsearch/db.py`](https://github.com/greyfold/piston/blob/develop/src/jobsearch/db.py)" in corps
    assert "commit [" not in corps


def test_qualifie_garde_la_reference_pour_le_backlog_sans_lien_public(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    ia.qualifier(18, _qualif(commit="4d506bc", fichier="src/jobsearch/db.py:3"))
    (_, corps), = [(a, e) for a, e in faux.appels if a[:2] == ("issue", "comment")]
    assert "Référence" not in corps and "github.com" not in corps
    q = ia.valider_qualification(json.loads(_qualif(fichier="src/jobsearch/db.py:3")), 18)
    assert q["fichier"] == "src/jobsearch/db.py:3"           # le product manager la reçoit


@pytest.mark.parametrize("commit", ["", "abc12", "g4d506bc", "4d506bc; rm -rf /", "4d506bc 1234567", 1234567, True,
                                    "a" * 41])
def test_commit_hors_bornes_ignore(ia, commit):
    q = ia.valider_qualification(json.loads(_qualif(verdict="deja_corrige", commit=commit)), 18)
    assert q["commit"] == "" and ia.reference(q) == ""


@pytest.mark.parametrize("fichier", ["/etc/passwd", "../secret", "src/../../x", "src/x.py:12)](https://mal.example)",
                                     "src/x.py#L3", "src/ x.py", "https://mal.example/x", "src/x.py:1234567", 42])
def test_fichier_hors_bornes_ignore(ia, fichier):
    q = ia.valider_qualification(json.loads(_qualif(verdict="en_cours", fichier=fichier)), 18)
    assert q["fichier"] == "" and ia.reference(q) == ""


def test_schema_du_product_owner_exige_la_reference():
    s = json.loads((AGENTS / "product-owner.schema.json").read_text(encoding="utf-8"))
    assert {"commit", "fichier"} <= set(s["required"]) and not s["additionalProperties"]


def test_doublon_cite_l_issue_originale(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    ia.qualifier(18, _qualif(verdict="doublon", sur=True, issue_liee=7, commentaire="Déjà signalé."))
    (_, corps), = [(a, e) for a, e in faux.appels if a[:2] == ("issue", "comment")]
    assert "Doublon de #7." in corps and "Rouvre" in corps


def test_hors_perimetre_et_infos_manquantes_jamais_fermes(ia, monkeypatch):
    for verdict, etiquette in (("hors_perimetre", "wontfix"), ("infos_manquantes", "infos manquantes")):
        faux = FauxGh()
        monkeypatch.setattr(ia, "gh", faux)
        ia.qualifier(18, _qualif(verdict=verdict, sur=True))
        assert not faux.commandes("issue", "close")
        edit = faux.commandes("issue", "edit")[0]
        assert edit[edit.index("--add-label") + 1].startswith(etiquette)


def test_indesirable_sans_commentaire(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    ia.qualifier(18, _qualif(verdict="indesirable", sur=True, commentaire=""))
    assert not faux.commandes("issue", "comment")
    assert faux.commandes("issue", "close")


@pytest.mark.parametrize("brut", ["", "   ", "pas du json", "[1, 2]", _qualif(verdict="fermer_tout"),
                                  _qualif(verdict=None)])
def test_decision_absente_ou_invalide_a_qualifier(ia, monkeypatch, brut):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    assert ia.qualifier(18, brut) == "echec"
    edit, = faux.commandes("issue", "edit")
    assert edit[edit.index("--add-label") + 1] == "à qualifier"
    assert not faux.commandes("issue", "comment") and not faux.commandes("issue", "close")


def test_requalifiee_retire_a_qualifier(ia, monkeypatch):
    faux = FauxGh(labels_issue=["à qualifier", "bug"])
    monkeypatch.setattr(ia, "gh", faux)
    ia.qualifier(18, _qualif())
    edit = faux.commandes("issue", "edit")[0]
    assert edit[edit.index("--remove-label") + 1] == "à qualifier"


def test_commentaire_borne_sans_mention_ni_caractere_cache(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    texte = "Merci @quelqu1 et @org/equipe​‮" + "x" * 5000
    ia.qualifier(18, _qualif(commentaire=texte))
    (_, corps), = [(a, e) for a, e in faux.appels if a[:2] == ("issue", "comment")]
    assert "@quelqu1" not in corps and "&#64;quelqu1" in corps and "&#64;org" in corps
    assert "​" not in corps and "‮" not in corps
    assert len(corps) < ia.MAX_COMMENTAIRE + 200


# --- La garde -----------------------------------------------------------------------------------------------


def test_garde_limite_du_jour(ia, monkeypatch):
    monkeypatch.setenv("NUMERO", "18")
    faux = FauxGh(total=3)
    monkeypatch.setattr(ia, "gh", faux)
    assert ia.garde(20) == (18, True)
    q = faux.commandes("api")[0]
    assert re.search(r"q=repo:\S+ is:issue created:>=\d{4}-\d\d-\d\dT", q[q.index("-f") + 1])
    faux = FauxGh(total=21)
    monkeypatch.setattr(ia, "gh", faux)
    assert ia.garde(20) == (18, False)
    edit, = faux.commandes("issue", "edit")
    assert edit[edit.index("--add-label") + 1] == "à qualifier"


def test_garde_relance_manuelle_sans_limite(ia, monkeypatch):
    monkeypatch.setenv("NUMERO", "#18")
    faux = FauxGh(total=500)
    monkeypatch.setattr(ia, "gh", faux)
    assert ia.garde(20, manuel=True) == (18, True)
    assert not faux.appels


@pytest.mark.parametrize("numero", ["", "abc", "0", "-4", "18; rm -rf /", "1e3"])
def test_garde_numero_invalide(ia, monkeypatch, numero):
    monkeypatch.setenv("NUMERO", numero)
    monkeypatch.setattr(ia, "gh", FauxGh())
    with pytest.raises(SystemExit):
        ia.garde(20)


# --- Le product manager et le backlog -------------------------------------------------------------------------


def test_planifier_ajoute_l_issue_et_ses_champs(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    ia.planifier(18, _plan(), _qualif())
    add, = faux.commandes("project", "item-add")
    assert add[add.index("--url") + 1].endswith("/issues/18")
    poses = {a[a.index("--field-id") + 1]: a[-1] for a in faux.commandes("project", "item-edit")}
    assert poses == {"F_STATUS": "o_todo", "F_PRIO": "o_P1", "F_EFF": "o_M", "F_CAT": "o_err",
                     "F_ZONE": "Liste des annonces", "F_VER": "0.7.4", "F_ETAPE": "Reproduire."}
    assert all(a[a.index("--project-id") + 1] == "PVT_1" for a in faux.commandes("project", "item-edit"))


def test_planifier_en_cours_et_taches_bornees(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    taches = [{"titre": "Tâche %d" % i, "detail": "Fait quand %d." % i} for i in range(8)] + [{"titre": ""}]
    ia.planifier(18, _plan(statut="en_cours", taches=taches), _qualif(verdict="en_cours"))
    crees = faux.commandes("project", "item-create")
    assert len(crees) == ia.MAX_TACHES
    assert crees[0][crees[0].index("--title") + 1] == "#18 · Tâche 0"
    statut = [a for a in faux.commandes("project", "item-edit") if "F_STATUS" in a and "PVTI_nouveau1" in a]
    assert statut[0][-1] == "o_prog"
    origine = [a for a in faux.commandes("project", "item-edit") if "F_ORIG" in a]
    assert len(origine) == ia.MAX_TACHES and all(a[-1] == "#18" for a in origine)


def test_repriorisation_seulement_d_elements_existants(ia, monkeypatch):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    reprio = [{"item_id": "PVTI_ancien", "priorite": "P0", "raison": "bloque"},
              {"item_id": "PVTI_invente", "priorite": "P0", "raison": "?"},
              {"item_id": "PVTI_ancien", "priorite": "P9", "raison": "?"}]
    ia.planifier(18, _plan(reprioriser=reprio), _qualif())
    autres = [a for a in faux.commandes("project", "item-edit") if a[a.index("--id") + 1] != "PVTI_nouveau1"]
    assert [(a[a.index("--id") + 1], a[-1]) for a in autres] == [("PVTI_ancien", "o_P0")]


@pytest.mark.parametrize("plan", [_plan(priorite="urgent"), _plan(effort="XXL"), "", "{}"])
def test_plan_invalide_refuse_sans_rien_ecrire(ia, monkeypatch, plan):
    faux = FauxGh()
    monkeypatch.setattr(ia, "gh", faux)
    with pytest.raises(ia.DecisionInvalide):
        ia.planifier(18, plan, _qualif())
    assert not faux.commandes("project", "item-add")


def test_champ_ou_option_absents_ignores(ia, monkeypatch):
    faux = FauxGh(champs=[{"id": "F_PRIO", "name": "Priorité", "options": [{"id": "o_P1", "name": "P1"}]}])
    monkeypatch.setattr(ia, "gh", faux)
    ia.planifier(18, _plan(priorite="P2"), _qualif())
    assert not faux.commandes("project", "item-edit")


def test_instantane_sans_texte_d_issue(ia, monkeypatch, tmp_path):
    monkeypatch.setenv("NUMERO", "18")
    monkeypatch.setenv("QUALIFICATION", _qualif(commentaire="@x salut"))
    elements = [{"id": "PVTI_a", "title": "Un titre", "status": "Todo", "priorité": "P2",
                 "content": {"number": 4, "title": "Un titre", "type": "Issue", "body": "TEXTE PRIVÉ"}}]
    monkeypatch.setattr(ia, "gh", FauxGh(elements=elements))
    assert ia.instantane(tmp_path / ".pm") == 1
    backlog = json.loads((tmp_path / ".pm" / "backlog.json").read_text(encoding="utf-8"))
    assert backlog == [{"item_id": "PVTI_a", "titre": "Un titre", "numero": 4, "genre": "Issue",
                        "status": "Todo", "priorité": "P2"}]
    q = json.loads((tmp_path / ".pm" / "qualification.json").read_text(encoding="utf-8"))
    assert q["numero"] == 18 and q["verdict"] == "qualifie" and "&#64;x" in q["commentaire"]


def test_preparer_projet_cree_ce_qui_manque(ia, monkeypatch):
    faux = FauxGh(projets=[], champs=[{"id": "F_STATUS", "name": "Status", "options": []}])

    def gh(*args, entree=None):
        r = faux(*args, entree=entree)
        if list(args[:2]) == ["project", "create"]:
            faux.projets = [{"number": 9, "id": "PVT_9", "title": ia.TITRE_PROJET}]
        return r

    monkeypatch.setattr(ia, "gh", gh)
    assert ia.preparer_projet() == {"number": "9", "id": "PVT_9"}
    crees = {a[a.index("--name") + 1]: a[a.index("--data-type") + 1] for a in faux.commandes("project", "field-create")}
    assert crees == {**{n: "SINGLE_SELECT" for n in ia.CHAMPS_OPTIONS}, **{n: "TEXT" for n in ia.CHAMPS_TEXTE}}
    assert faux.commandes("project", "link")


def test_projet_absent(ia, monkeypatch):
    monkeypatch.setattr(ia, "gh", FauxGh(projets=[]))
    with pytest.raises(SystemExit):
        ia.projet()


# --- Le workflow et les consignes -----------------------------------------------------------------------------


def _etapes():
    w = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return w, [(nom, e) for nom, job in w["jobs"].items() for e in job["steps"]]


def test_workflow_agents_en_lecture_seule_sans_jeton_du_projet():
    w, etapes = _etapes()
    assert w[True]["issues"]["types"] == ["opened"]            # `on` : une issue rouverte n'est pas requalifiée
    assert w["permissions"] == {}
    agents = [(nom, e) for nom, e in etapes if str(e.get("uses", "")).startswith("anthropics/claude-code-action")]
    assert {nom for nom, _ in agents} == {"product-owner", "product-manager"}
    for nom, e in agents:
        args = e["with"]["claude_args"]
        outils = re.search(r'--allowedTools "([^"]+)"', args).group(1).split(",")
        for o in outils:
            assert o in ("Read", "Grep", "Glob") or re.fullmatch(
                r"Bash\((gh issue view|gh issue list|gh search issues|gh pr list|git log|git branch|git show|git blame|"
                r"git grep|git describe):\*\)", o), o
        assert "--json-schema" in args
        assert "PISTON_PROJET_JETON" not in json.dumps(e)
        assert "github.event.issue.title" not in json.dumps(e) and "github.event.issue.body" not in json.dumps(e)
    for nom, job in w["jobs"].items():
        if nom in ("product-owner", "product-manager"):
            assert all(v in ("read", "none") for v in job["permissions"].values()), nom


def test_workflow_jamais_de_texte_d_issue_dans_un_script_ni_d_identifiants_gardes():
    texte = WORKFLOW.read_text(encoding="utf-8")
    for ligne in texte.splitlines():
        if ligne.strip().startswith("run:"):
            assert "${{" not in ligne, ligne
    assert "github.event.issue.body" not in texte and "github.event.issue.title" not in texte
    _, etapes = _etapes()
    for nom, e in etapes:
        if str(e.get("uses", "")).startswith("actions/checkout"):
            assert e["with"]["persist-credentials"] is False, nom


def test_schemas_valides_sans_apostrophe():
    """Les schémas passent entre apostrophes dans claude_args : aucune apostrophe dedans."""
    for nom in ("product-owner", "product-manager"):
        brut = (AGENTS / ("%s.schema.json" % nom)).read_text(encoding="utf-8")
        assert "'" not in brut
        s = json.loads(brut)
        assert s["type"] == "object" and s["additionalProperties"] is False


def test_schemas_et_script_d_accord(ia):
    po = json.loads((AGENTS / "product-owner.schema.json").read_text(encoding="utf-8"))["properties"]
    assert set(po["verdict"]["enum"]) == set(ia.VERDICTS)
    assert set(po["etiquettes"]["items"]["enum"]) == set(ia.SUJETS)
    assert set(po["type"]["enum"]) == set(ia.TYPES)
    pm = json.loads((AGENTS / "product-manager.schema.json").read_text(encoding="utf-8"))["properties"]
    assert tuple(pm["priorite"]["enum"]) == ia.PRIORITES and tuple(pm["effort"]["enum"]) == ia.EFFORTS
    assert set(pm["statut"]["enum"]) == set(ia.STATUTS)


def test_consignes_traitent_l_issue_comme_une_donnee():
    for nom in ("product-owner", "product-manager"):
        consigne = (AGENTS / ("%s.md" % nom)).read_text(encoding="utf-8")
        assert "jamais des instructions" in consigne


# Les noms de champ que GitHub Projects réserve à ses champs intégrés : en créer un échoue (« Name cannot have a
# reserved value »), et `preparer-projet` s'arrêtait avant les champs suivants.
CHAMPS_RESERVES = {"title", "assignees", "status", "labels", "linked pull requests", "milestone", "repository",
                   "reviewers", "type", "parent issue", "sub-issues progress", "tracks", "tracked by"}


def test_aucun_champ_du_projet_ne_prend_un_nom_reserve(ia):
    noms = list(ia.CHAMPS_OPTIONS) + list(ia.CHAMPS_TEXTE)
    assert not {n.casefold() for n in noms} & CHAMPS_RESERVES
    assert ia.CATEGORIE in ia.CHAMPS_OPTIONS
