"""Reprise d'une ancienne recherche d'emploi : le dossier `export-piston/` qu'une IA a produit depuis
l'ancienne base (docs : « Spécification : transférer une base de recherche d'emploi vers Piston »).

Trois fichiers, chacun facultatif :
- `annonces.json` (format `jobsearch-annonces`) et son dossier `fichiers/` : les offres vues, décisions,
  candidatures, entretiens et refus, avec leur journal et leurs pièces ;
- `parcours.json` (format `jobsearch-parcours`) : repris par `parcours.importer_export`, au choix
  ajouté, rattaché aux expériences déjà saisies ou en remplacement ;
- `profil.json` (format `jobsearch-profil`) : complète le profil sans rien écraser.

Rien ne s'écrase : une annonce déjà connue (même identifiant de plateforme, ou même employeur et
même intitulé) est complétée, et prend le statut importé seulement s'il est plus avancé. Une reprise
relancée ne double rien : une référence déjà reprise est passée. Les pièces sont copiées dans un
dossier de candidature marqué « importe », que l'application ne réécrit jamais (date de la lettre,
retouches, rattrapage du matin).
"""

import copy
import datetime as dt
import json
import re
import shutil
from pathlib import Path

import yaml

from . import config, dossier, entretiens, parcours, profil
from .db import STATUTS, maintenant
from .doublons import RANG, cle_entreprise, meme_employeur, principal_de
from .fingerprint import empreinte, normaliser

FORMAT_ANNONCES, FORMAT_PROFIL, VERSION = "jobsearch-annonces", "jobsearch-profil", 1
FICHIERS = {"annonces": "annonces.json", "parcours": "parcours.json", "profil": "profil.json"}
TAILLE_MAX = 200_000_000                 # octets d'un fichier JSON : des dizaines de milliers d'annonces
IMPORTE = "importe"                      # état du dossier de candidature repris

STATUTS_REPRIS = [s for s in STATUTS if s not in ("A", "doublon")]
# Une décision prime sur « à trancher » ; ensuite, la plus avancée (doublons.RANG).
RANG_REPRISE = dict(RANG, nouvelle=len(RANG))

# Champs de l'annonce repris tels quels.
DESCRIPTION = ["lieu", "canton", "url", "url_postuler", "publiee_le", "fin_publication", "delai_postulation",
               "texte", "texte_origine", "langue", "taux_min", "taux_max", "permanent"]
SUIVI = ["statut", "decision_le", "raison_decision", "raison_note", "motif", "postulee_le", "canal_envoi",
         "accuse_le", "reponse_le", "motif_refus", "prochaine_action", "echeance", "relance_le", "flag_rh",
         "jobroom_saisie_le", "jobroom_maj", "passe_ecart"]
DATES = {"publiee_le", "fin_publication", "delai_postulation", "vue_le", "decision_le", "postulee_le",
         "accuse_le", "reponse_le", "echeance", "relance_le", "jobroom_saisie_le", "revue_le"}
# Clés d'`autres` qui ont leur colonne (la spécification les range là, faute de champ à elles).
AUTRES_COLONNES = {"passe_ecart": "passe_ecart", "occurrences": "occurrences", "revue_le": "revue_le",
                   "requetes": "requetes", "limite": "limite", "angle": "angle", "exigences": "exigences",
                   "cv_genere": "cv_genere", "jobroom_maj": "jobroom_maj", "relance_prevue_le": "relance_le",
                   "cree_le_plateforme": "cree_le"}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_QUAND = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}(:\d{2})?)?$")
_NOM_INTERDIT = re.compile(r"[\\/:*?\"<>|]")


class RepriseInvalide(ValueError):
    pass


def _vide(v):
    return v is None or v == "" or v == [] or v == {}


def lire_json(chemin, format_attendu):
    """Le JSON d'un fichier de l'export, vérifié : format et version. Lève RepriseInvalide."""
    chemin = Path(chemin)
    if chemin.stat().st_size > TAILLE_MAX:
        raise RepriseInvalide("%s : fichier trop gros" % chemin.name)
    try:
        brut = json.loads(chemin.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise RepriseInvalide("%s : JSON illisible (%s)" % (chemin.name, e)) from e
    if not isinstance(brut, dict) or brut.get("format") != format_attendu:
        raise RepriseInvalide("%s : ce n'est pas un fichier « %s »" % (chemin.name, format_attendu))
    if (brut.get("version") or 0) > VERSION:
        raise RepriseInvalide("%s : version %s, plus récente que celle que Piston sait lire" % (
            chemin.name, brut.get("version")))
    return brut


# --- Annonces ------------------------------------------------------------------------------------


def _date(v):
    v = str(v or "").strip()
    return v if _DATE.match(v) else None


def _quand(v):
    v = str(v or "").strip()
    return v[:16] if _QUAND.match(v) else None


def _entier(v):
    try:
        return int(v) if not _vide(v) and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def _cle_source(source, ident):
    return "%s:%s" % (source, ident) if source and ident else None


def fiche_importee(x):
    """Une annonce de l'export → (fiche du registre sans empreinte, journal, ce qui va en marge).

    La marge : entretiens, relances, offre, contacts et pièces, que le registre n'a pas en colonnes."""
    f = {"entreprise": (x.get("entreprise") or "?").strip() or "?", "titre": (x.get("titre") or "").strip()}
    autres = dict(x.get("autres") or {})
    for k in DESCRIPTION + [c for c in SUIVI if c not in ("raison_decision", "jobroom_saisie_le")] + ["vue_le"]:
        v = x.get(k)
        if k in DATES:
            v = _date(v)
        elif k in ("taux_min", "taux_max", "passe_ecart"):
            v = _entier(v)
        elif k == "permanent":
            v = v if isinstance(v, bool) else None
        if not _vide(v):
            f[k] = v
    if f.get("statut") not in STATUTS_REPRIS:
        f["statut"] = None
    if x.get("raisons"):
        f["raison_decision"] = [str(r) for r in x["raisons"] if str(r or "").strip()]
    if _date(x.get("preuve_jobroom_le")):
        f["jobroom_saisie_le"] = _date(x["preuve_jobroom_le"])
    if x.get("sans_suite") and f.get("statut") == "refus" and not f.get("motif"):
        f["motif"] = "Sans suite : aucune réponse"
    for cle, col in AUTRES_COLONNES.items():
        if cle in autres and not _vide(autres[cle]):
            v = autres.pop(cle)
            if col in DATES:
                v = _date(v)
            elif col == "cree_le":
                v = _quand(v)
            elif col in ("passe_ecart", "occurrences"):
                v = _entier(v)
            elif col in ("limite", "cv_genere"):
                v = bool(v)
            elif col in ("requetes", "exigences"):
                v = [str(e) for e in v] if isinstance(v, list) else [str(v)]
            if not _vide(v) and _vide(f.get(col)):
                f[col] = v
    f.setdefault("cree_le", (f.get("vue_le") or "") and f["vue_le"] + " 00:00" or None)
    if not f["cree_le"]:
        del f["cree_le"]
    sources = [s for s in [x.get("source")] + list(autres.pop("sources", None) or []) if s]
    ids = [_cle_source(x.get("source"), x.get("id_source"))] + list(autres.pop("ids_source", None) or [])
    f["sources"] = list(dict.fromkeys(str(s) for s in sources))
    f["ids_source"] = list(dict.fromkeys(str(i) for i in ids if i))
    f.setdefault("requetes", [])
    f.setdefault("occurrences", 0)
    marge = {k: x[k] for k in ("entretiens", "relances", "offre_recue", "contacts", "fichiers") if x.get(k)}
    if isinstance(x.get("adresse_employeur"), dict) and any(x["adresse_employeur"].values()):
        a = {k: str(v) for k, v in x["adresse_employeur"].items() if v}
        a["origine"] = str(autres.pop("adresse_origine", "") or "ancienne base")
        autres["adresse_employeur"] = a
    for k in ("contacts", "entretiens", "relances", "offre_recue"):
        if marge.get(k):
            autres[k] = marge[k]
    f["extra"] = autres
    journal = [(q, str(j.get("texte") or "").strip()) for j in x.get("journal") or []
               if isinstance(j, dict) and (q := _quand(j.get("quand"))) and str(j.get("texte") or "").strip()]
    for i, r in enumerate(x.get("relances") or [], 1):           # Piston compte les relances au journal
        if isinstance(r, dict) and _date(r.get("date")):
            journal.append((r["date"] + " 00:00", " · ".join(
                t for t in ("relance n°%d" % i, r.get("canal") or "", r.get("note") or "") if t)))
    o = x.get("offre_recue")
    if isinstance(o, dict) and _date(o.get("date")):
        journal.append((o["date"] + " 00:00", "offre reçue" + (" · %s" % o["note"] if o.get("note") else "")))
    return f, sorted(journal, key=lambda j: j[0]), marge


def _union(*listes):
    return list(dict.fromkeys(x for l in listes for x in (l or [])))


def fusionner_fiches(e, n):
    """La fiche du registre `e` complétée par la fiche importée `n` : rien de rempli ne s'efface ; le suivi
    importé ne remplace celui de la fiche que s'il est plus avancé."""
    out = dict(e)
    re_, rn = RANG_REPRISE.get(e.get("statut"), 99), RANG_REPRISE.get(n.get("statut"), 99)
    if rn < re_:
        for c in SUIVI:
            out[c] = n.get(c)
        out["raison_decision"] = n.get("raison_decision") or []
    elif n.get("statut") == e.get("statut"):
        for c in SUIVI:
            if _vide(out.get(c)) and not _vide(n.get(c)):
                out[c] = n[c]
    for c in [c for c in DESCRIPTION if c not in ("texte", "texte_origine")] + ["angle", "exigences"]:
        if _vide(out.get(c)) and not _vide(n.get(c)):
            out[c] = n[c]
    ancien, neuf = e.get("texte") or "", n.get("texte") or ""
    if neuf and (not ancien or (n.get("texte_origine") == "plateforme" and e.get("texte_origine") != "plateforme")
                 or len(neuf) > max(len(ancien) * 2, len(ancien) + 500)):
        out["texte"], out["texte_origine"] = neuf, n.get("texte_origine")
    for c in ("vue_le", "revue_le", "cree_le"):
        vals = [v for v in (e.get(c), n.get(c)) if v]
        if vals:
            out[c] = min(vals) if c != "revue_le" else max(vals)
    for c in ("sources", "ids_source", "requetes"):
        out[c] = _union(e.get(c), n.get(c))
    out["occurrences"] = (e.get("occurrences") or 0) + (n.get("occurrences") or 0)
    out["cv_genere"] = bool(e.get("cv_genere") or n.get("cv_genere"))
    out["limite"] = bool(e.get("limite") or n.get("limite"))
    out["extra"] = {**(n.get("extra") or {}), **(e.get("extra") or {})}
    return out


def _cible(reg, f):
    """L'empreinte où ranger l'annonce : celle d'un identifiant déjà connu, sinon employeur + intitulé ; un
    doublon renvoie à sa fiche principale. Et la fiche qui s'y trouve (ou None)."""
    emp = next((e for k in f["ids_source"] if (e := reg.par_id_source(k)) and reg.get(e)), None) \
        or empreinte(f["entreprise"], f["titre"])
    g = reg.get(emp)
    if g and g.get("statut") == "doublon" and (p := principal_de(g)) and reg.get(p):
        emp, g = p, reg.get(p)
    return emp, g


def _propre(t, n):
    return re.sub(r"\s+", " ", _NOM_INTERDIT.sub("-", t or "")).strip()[:n]


def _nom_libre(dossier_parent, base):
    nom, i = base, 2
    while (dossier_parent / nom).exists():
        nom, i = "%s (%d)" % (base, i), i + 1
    return dossier_parent / nom


def _copier(source, cible_dossier):
    """Copie un fichier, sans jamais en écraser un autre ; rend le nom retenu."""
    cible_dossier.mkdir(parents=True, exist_ok=True)
    nom = _NOM_INTERDIT.sub("-", source.name)
    cible = cible_dossier / nom
    if cible.exists():
        if cible.stat().st_size == source.stat().st_size and cible.read_bytes() == source.read_bytes():
            return nom                              # déjà là (reprise relancée)
        racine, ext = Path(nom).stem, Path(nom).suffix
        i = 2
        while (cible_dossier / ("%s (%d)%s" % (racine, i, ext))).exists():
            i += 1
        cible = cible_dossier / ("%s (%d)%s" % (racine, i, ext))
    shutil.copy2(source, cible)
    return cible.name


def _pieces(reg, emp, f, ref, fichiers, racine, bilan):
    """Copie les pièces de l'annonce dans son dossier de candidature. Une annonce qui a déjà un dossier fait
    par Piston garde le sien : les pièces reprises vont à côté, dans un dossier à elles. Rend
    {"dossier": chemin, "pieces": [{nom, genre, envoye}]}."""
    dossier._schema(reg)
    racine = Path(racine).resolve()
    d = dossier.etat(reg, emp)
    parent = config.DATA / "dossiers"
    date = (f.get("postulee_le") or f.get("decision_le") or f.get("vue_le") or (f.get("cree_le") or "")[:10]
            or dt.date.today().isoformat())
    base = "%s - %s - %s" % (date, _propre(f["entreprise"], 40), _propre(f["titre"], 60))
    if d and d["etat"] == IMPORTE:
        cible, enregistrer = Path(d["chemin"]), False
    else:
        cible, enregistrer = _nom_libre(parent, base + (" (ancienne base)" if d else "")), not d
    pieces = []
    for p in fichiers:
        chemin = str((p or {}).get("chemin") or "")
        source = (racine / chemin).resolve()
        if not chemin or racine not in source.parents or not source.is_file():
            bilan["pieces_absentes"].append("%s : %s" % (ref, chemin or "(sans chemin)"))
            continue
        nom = _copier(source, cible)
        pieces.append({"nom": nom, "genre": p.get("genre") or "autre", "envoye": bool(p.get("envoye"))})
        bilan["pieces"] += 1
    if not pieces:
        return None
    if enregistrer:
        reg.cx.execute("INSERT INTO dossiers (empreinte, etat, debut, fin, chemin) VALUES (?,?,?,?,?)",
                       (emp, IMPORTE, date + " 00:00", date + " 00:00", str(cible)))
        bilan["dossiers"] += 1
    return {"dossier": str(cible), "pieces": pieces}


def _fiche_entretien(emp, liste, bilan):
    """La fiche d'entretien de l'annonce (data/entretiens) : le dernier rendez-vous en tête, tous les
    entretiens repris dans le corps. Une fiche déjà là n'est pas touchée."""
    liste = sorted((e for e in liste if isinstance(e, dict) and _date(e.get("date"))), key=lambda e: (
        e["date"], e.get("heure") or ""))
    chemin = entretiens.dossier() / ("%s.md" % emp)
    if not liste or chemin.exists():
        return
    dernier = liste[-1]
    tete = {"date": dt.date.fromisoformat(dernier["date"])}
    for k in ("heure", "lieu", "avec"):
        if dernier.get(k):
            tete[k] = str(dernier[k])
    lignes = ["Entretiens repris de l'ancienne recherche :", ""]
    for e in liste:
        quoi = " · ".join(str(e[k]) for k in ("heure", "tour", "avec", "lieu") if e.get(k))
        lignes.append("- %s%s%s" % (e["date"], " · " + quoi if quoi else "",
                                    " : " + str(e["note"]) if e.get("note") else ""))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text("---\n%s---\n%s\n" % (yaml.safe_dump(tete, allow_unicode=True, sort_keys=False),
                                             "\n".join(lignes)), encoding="utf-8")
    bilan["entretiens"] += 1


def _doublons(reg, emp, principale, doublons, ref, bilan):
    """Les fiches que l'ancienne base avait fusionnées dans celle-ci : leurs identifiants rejoignent la
    principale (une plateforme qui les ressert la retrouve), et chacune garde sa fiche « doublon »."""
    for d in doublons or []:
        if not isinstance(d, dict) or not (d.get("titre") or "").strip():
            continue
        ids = [str(i) for i in d.get("ids_source") or [] if i]
        principale["ids_source"] = _union(principale.get("ids_source"), ids)
        principale["sources"] = _union(principale.get("sources"), [str(s) for s in d.get("sources") or []])
        ed = empreinte(d.get("entreprise") or principale["entreprise"], d["titre"])
        if ed == emp or reg.get(ed):
            bilan["doublons_deja_la"] += 1
            continue
        extra = {k: v for k, v in d.items() if k not in ("entreprise", "titre", "url", "sources", "ids_source",
                                                           "vue_le", "motif", "journal")}
        extra.update(doublon_de=emp, reprise={"refs": [ref], "le": maintenant()})
        reg.enregistrer({"empreinte": ed, "entreprise": (d.get("entreprise") or principale["entreprise"]).strip(),
                         "titre": d["titre"].strip(), "url": d.get("url") or "", "statut": "doublon",
                         "sources": [str(s) for s in d.get("sources") or []], "ids_source": [],
                         "requetes": [], "occurrences": 0, "vue_le": _date(d.get("vue_le")),
                         "cree_le": (_date(d.get("vue_le")) or dt.date.today().isoformat()) + " 00:00",
                         "motif": "Même poste que %s — %s" % (emp[:12], principale.get("titre") or ""),
                         "extra": extra})
        for j in d.get("journal") or []:
            if isinstance(j, dict) and (q := _quand(j.get("quand"))) and j.get("texte"):
                reg.noter(ed, str(j["texte"]), q)
        reg.noter(ed, "repris de l'ancienne recherche (réf. %s) · doublon de %s" % (ref, emp[:12]))
        bilan["doublons"] += 1


def importer_annonces(reg, brut, racine):
    """Reprend les annonces d'un export `jobsearch-annonces` ; `racine` : le dossier de l'export (les chemins
    des pièces partent de là). Rend le bilan."""
    if not isinstance(brut.get("annonces"), list):
        raise RepriseInvalide("annonces.json : la liste « annonces » manque")
    dossier._schema(reg)
    bilan = {"lues": len(brut["annonces"]), "nouvelles": 0, "completees": 0, "deja_reprises": 0,
             "statut_avance": 0, "ecartees": [], "par_statut": {}, "pieces": 0, "dossiers": 0,
             "pieces_absentes": [], "entretiens": 0, "doublons": 0, "doublons_deja_la": 0}
    source = str(brut.get("source") or "ancienne base")
    for x in brut["annonces"]:
        ref = str((x or {}).get("ref") or "").strip() if isinstance(x, dict) else ""
        if not ref or not (x.get("titre") or "").strip() or (x.get("statut") not in STATUTS_REPRIS):
            bilan["ecartees"].append("%s : %s" % (ref or "?", "statut « %s » inconnu" % x.get("statut")
                                                   if isinstance(x, dict) and (x.get("titre") or "").strip()
                                                   else "sans référence ni intitulé"))
            continue
        n, journal, marge = fiche_importee(x)
        emp, e = _cible(reg, n)
        refs = ((e or {}).get("extra") or {}).get("reprise", {}).get("refs", [])
        if ref in refs:
            bilan["deja_reprises"] += 1
            continue
        if e:
            f = fusionner_fiches(e, n)
            avance = f.get("statut") != e.get("statut")
            bilan["completees"] += 1
            bilan["statut_avance"] += avance
            note = "repris de l'ancienne recherche (réf. %s) : fiche complétée%s" % (
                ref, " · statut %s → %s" % (e["statut"], f["statut"]) if avance else "")
        else:
            f = dict(n, empreinte=emp, cv_genere=bool(n.get("cv_genere")))
            bilan["nouvelles"] += 1
            note = "repris de l'ancienne recherche (réf. %s, %s)" % (ref, source)
        f["empreinte"] = emp
        reprise = dict((f.get("extra") or {}).get("reprise") or {})
        reprise["refs"] = refs + [ref]
        reprise["le"] = maintenant()
        _doublons(reg, emp, f, (f.get("extra") or {}).pop("doublons_fusionnes", None), ref, bilan)
        if marge.get("fichiers"):
            p = _pieces(reg, emp, f, ref, marge["fichiers"], racine, bilan)
            if p:
                reprise.setdefault("pieces", []).append(p)
                f["cv_genere"] = f.get("cv_genere") or any(x["genre"] == "cv" for x in p["pieces"])
        f["extra"] = dict(f.get("extra") or {}, reprise=reprise)
        reg.enregistrer(f)
        for quand, texte in journal:
            reg.noter(emp, texte, quand)
        reg.noter(emp, note)
        if marge.get("entretiens"):
            _fiche_entretien(emp, marge["entretiens"], bilan)
        bilan["par_statut"][f["statut"]] = bilan["par_statut"].get(f["statut"], 0) + 1
    reg.commit()
    return bilan


# --- Parcours ------------------------------------------------------------------------------------

# Noms d'une même langue, d'une langue à l'autre : « Anglais » et « English » sont la même ligne.
LANGUES = [{"francais", "french", "franzosisch", "francese", "frances"},
           {"anglais", "english", "englisch", "inglese", "ingles"},
           {"allemand", "german", "deutsch", "tedesco", "aleman"},
           {"italien", "italian", "italienisch", "italiano"},
           {"espagnol", "spanish", "spanisch", "spagnolo", "espanol"},
           {"portugais", "portuguese", "portugiesisch", "portoghese", "portugues"},
           {"suisse allemand", "swiss german", "schweizerdeutsch"},
           {"neerlandais", "dutch", "niederlandisch", "olandese"},
           {"russe", "russian", "russisch", "russo"},
           {"arabe", "arabic", "arabisch", "arabo"},
           {"chinois", "chinese", "chinesisch", "cinese", "mandarin"},
           {"japonais", "japanese", "japanisch", "giapponese"}]
_VIDES = set("de du des d la le les l et en a au aux of the and for in to with en cours".split())


def _mots(t):
    return {m for m in normaliser(re.sub(r"\([^)]*\)", " ", t or "")).split() if m not in _VIDES}


def _proches(a, b, seuil=0.6):
    """Deux intitulés proches : la plupart des mots du plus court sont dans l'autre."""
    ma, mb = _mots(a), _mots(b)
    return bool(ma and mb) and len(ma & mb) / min(len(ma), len(mb)) >= seuil


def _langue(t):
    n = normaliser(t)
    return next((i for i, noms in enumerate(LANGUES) if n in noms), n)


def _employeur(t):
    return re.sub(r"\([^)]*\)", " ", t or "")


def _mois(v, fin=False):
    """« 03.2024 » → 2024 × 12 + 2 ; « 2024 » → janvier (décembre pour une fin) ; vide → None."""
    v = str(v or "").strip()
    if m := re.fullmatch(r"(\d{1,2})\.(\d{4})", v):
        return int(m.group(2)) * 12 + int(m.group(1)) - 1
    if re.fullmatch(r"\d{4}", v):
        return int(v) * 12 + (11 if fin else 0)
    return None


def _periode(e):
    debut = _mois(e.get("debut"))
    if debut is None:
        return None
    fin = _mois(e.get("fin"), fin=True)
    auj = dt.date.today()
    return debut, fin if fin is not None else auj.year * 12 + auj.month - 1


def _chevauchement(a, b):
    pa, pb = _periode(a), _periode(b)
    if not pa or not pb:
        return None
    return min(pa[1], pb[1]) - max(pa[0], pb[0]) + 1


def correspondant(n, existants, pris=()):
    """L'élément de premier niveau déjà saisi qui décrit la même chose que `n` (même genre), ou None.

    Une expérience : même employeur (« Exemple SA » et « Exemple ») et périodes qui se chevauchent, la plus
    longue en commun l'emporte ; sans dates, des intitulés proches. Une formation : même école, ou
    intitulés proches. Une certification ou une compétence : intitulés proches. Une langue : la même,
    dans quelque langue qu'elle soit nommée."""
    genre = n.get("genre")
    meilleur, score = None, None
    for e in existants:
        if e["genre"] != genre or e["id"] in pris:
            continue
        if genre in parcours.CADRES:
            if not meme_employeur(_employeur(n.get("organisation")), _employeur(e.get("organisation"))):
                continue
            c = _chevauchement(n, e)
            if c is None:
                if not _proches(n.get("titre"), e.get("titre")):
                    continue
                c = 0
            elif c <= 0:
                continue
        elif genre == "formation":
            ecole = bool(cle_entreprise(_employeur(n.get("organisation"))) and
                         meme_employeur(_employeur(n.get("organisation")), _employeur(e.get("organisation"))))
            if not ecole and not _proches(n.get("titre"), e.get("titre")):
                continue
            c = 1 + ecole
        elif genre == "langue":
            if _langue(n.get("titre")) != _langue(e.get("titre")):
                continue
            c = 1
        else:
            if not _proches(n.get("titre"), e.get("titre"), 0.99 if genre == "competence" else 0.6):
                continue
            c = 1
        if score is None or c > score:
            meilleur, score = e, c
    return meilleur


def rattacher(reg, brut):
    """Prépare un export du parcours pour qu'il se range dans le parcours déjà saisi : chaque élément de
    premier niveau qui a son correspondant (`correspondant`) en prend l'intitulé et l'organisation, si bien
    que l'import le reconnaît et range dessous ce qu'il apporte. Ce qui est saisi fait foi : intitulés,
    dates et détails restent ceux de la base. Rend les correspondances [(élément importé d'origine,
    élément de la base)]."""
    existants = [e for e in parcours.elements(reg) if e["parent"] is None]
    pris, paires = set(), []
    for n in brut.get("elements") or []:
        if not isinstance(n, dict):
            continue
        e = correspondant(n, existants, pris)
        if e:
            pris.add(e["id"])
            paires.append((copy.deepcopy(n), e))
            n["titre"], n["organisation"] = e["titre"], e["organisation"]
    return paires


def importer_parcours(reg, brut, mode="rattacher"):
    """mode : « ajouter » (tout à côté de l'existant), « rattacher » (sous les expériences déjà saisies) ou
    « remplacer ». Rend le bilan de `parcours.importer_export`, plus `rattaches` [(importé, existant)]
    et `dates_differentes` [(intitulé, dates importées, dates de la base)]."""
    if mode not in ("ajouter", "rattacher", "remplacer"):
        raise RepriseInvalide("mode de reprise du parcours inconnu : %s" % mode)
    parcours._schema(reg)
    brut = copy.deepcopy(brut)
    paires = rattacher(reg, brut) if mode == "rattacher" else []
    b = parcours.importer_export(reg, json.dumps(brut, ensure_ascii=False).encode("utf-8"),
                                 remplacer=mode == "remplacer")
    differences = []
    for n, e in paires:
        if (n.get("detail") or "").strip() and not (e.get("detail") or "").strip() and n["genre"] != "formation":
            reg.cx.execute("UPDATE parcours SET detail=? WHERE id=?",
                           (parcours._propre(n["detail"], parcours.DETAIL_MAX), e["id"]))
        avant = (e.get("debut") or "", e.get("fin") or "")
        apres = (n.get("debut") or "", n.get("fin") or "")
        if n["genre"] in parcours.DATES and any(apres) and apres != avant:
            differences.append((e["titre"], "–".join(apres), "–".join(avant)))
    reg.commit()
    b["rattaches"] = [(n.get("titre"), e["titre"]) for n, e in paires]
    b["dates_differentes"] = differences
    return b


# --- Profil --------------------------------------------------------------------------------------


def _ligne(t):
    return re.sub(r"\s+", " ", str(t or "")).strip()


def _elements_du_profil(brut):
    """Les listes du CV du profil importé (formations, certifications, langues), comme éléments du parcours."""
    d = brut.get("dossier") or {}
    out = []
    for x in d.get("formations") or []:
        out.append({"genre": "formation", "titre": _ligne(x.get("titre")), "organisation": _ligne(x.get("etablissement")),
                    "fin": _ligne(x.get("date"))})
    for x in d.get("certifications") or []:
        out.append({"genre": "certification", "titre": _ligne(x.get("titre")),
                    "organisation": _ligne(x.get("organisme")), "fin": _ligne(x.get("date"))})
    for x in d.get("langues") or []:
        niveau = profil.niveau_langue(x.get("niveau")) if x.get("niveau") else ""
        out.append({"genre": "langue", "titre": _ligne(x.get("langue")), "detail": niveau or ""})
    return [e for e in out if e["titre"]]


def _elements_des_lignes(p):
    """Les lignes « nom | organisme | date » des listes du CV du profil actuel, comme éléments."""
    out, i = [], 0
    for genre, cle in profil.LISTES_CV.items():
        for ligne in profil.lire(p, cle) or []:
            morceaux = [m.strip() for m in str(ligne).split("|")]
            i -= 1
            out.append({"id": i, "genre": genre, "titre": morceaux[0],
                        "organisation": morceaux[1] if len(morceaux) > 1 and genre != "langue" else ""})
    return out


def _ajouter_a_liste(p, cle, valeurs, bilan, nom):
    actuelles = list(profil.lire(p, cle) or [])
    vus = {normaliser(v) for v in actuelles}
    nouvelles = []
    for v in valeurs or []:
        v = _ligne(v)
        if v and normaliser(v) not in vus:
            vus.add(normaliser(v))
            nouvelles.append(v)
    if nouvelles:
        profil._poser(p, cle, actuelles + nouvelles)
        bilan[nom] = nouvelles


def completer_profil(brut):
    """Complète le profil avec un export `jobsearch-profil`, sans rien écraser : un champ vide se remplit,
    une liste gagne ce qui lui manque (postes, cantons, entreprises, mots exclus, angles, activités), et
    les formations, certifications et langues absentes du profil comme du parcours s'ajoutent à leur onglet.
    Rend {rubrique: [ce qui a été ajouté]}."""
    p = copy.deepcopy(profil.charger())
    bilan = {}
    ident = brut.get("identite") or {}
    remplis = []
    for k, v in ident.items():
        v = _ligne(v)
        if not v or not _vide(profil.lire(p, "identite." + k)):
            continue
        if k == "civilite":
            v = profil.ANCIENNES_CIVILITES.get(v, v)
            if v not in profil.CIVILITES:
                continue
        if k == "date_naissance":
            if not _date(v):
                continue
            v = ".".join(reversed(v.split("-")))
        profil._poser(p, "identite." + k, v)
        remplis.append(k)
    if remplis:
        bilan["identite"] = remplis
    r = brut.get("recherche") or {}
    if r.get("niveau") and not profil.lire(p, "recherche.niveau") and profil.niveau_connu(r["niveau"]):
        profil._poser(p, "recherche.niveau", r["niveau"])
        bilan["niveau"] = [r["niveau"]]
    _ajouter_a_liste(p, "recherche.cantons", [str(c).upper() for c in r.get("cantons") or []], bilan, "cantons")
    _ajouter_a_liste(p, "recherche.entreprises", r.get("entreprises"), bilan, "entreprises")
    if r.get("postes"):
        avant = profil.normaliser_postes(profil.lire(p, profil.POSTES) or [])
        apres = profil.normaliser_postes(avant + list(r["postes"]))
        if len(apres) > len(avant) or any(a != b for a, b in zip(apres, avant)):
            profil._poser(p, profil.POSTES, apres)
            bilan["postes"] = [x["intitule"] for x in apres[len(avant):]]
    _ajouter_a_liste(p, "exclusions.mots_titre", (brut.get("exclusions") or {}).get("mots_titre"), bilan,
                     "mots_exclus")
    ev = brut.get("evaluation") or {}
    _ajouter_a_liste(p, "evaluation.angles", ev.get("angles"), bilan, "angles")
    _ajouter_a_liste(p, "evaluation.activites", ev.get("activites"), bilan, "activites")
    if ev.get("interet") and not profil.lire(p, "evaluation.interet"):
        profil._poser(p, "evaluation.interet", _ligne(ev["interet"]))
        bilan["interet"] = [_ligne(ev["interet"])]
    criteres = profil.lire(p, "evaluation.criteres") or {}
    criteres = dict(criteres) if isinstance(criteres, dict) else None      # ancienne forme (lignes) : intouchée
    poses = []
    for k, v in (ev.get("criteres") or {}).items() if criteres is not None else ():
        if _vide(criteres.get(k)) and not _vide(v):
            try:
                propre = profil.normaliser_criteres({k: v})
            except Exception:
                continue
            if k in propre:
                criteres[k] = propre[k]
                poses.append(k)
    if poses:
        profil._poser(p, "evaluation.criteres", criteres)
        bilan["criteres"] = poses
    o = brut.get("objectifs") or {}
    for k in ("semaine_min", "mois_min"):
        if _entier(o.get(k)) is not None and profil.lire(p, "objectifs." + k) is None:
            profil._poser(p, "objectifs." + k, _entier(o[k]))
            bilan.setdefault("objectifs", []).append(k)
    # Formations, certifications, langues : seulement ce qui n'a pas de correspondant dans le profil, quel que soit
    # son nom (« CFC Multimedia Designer | ERACOM » et « CFC de concepteur multimédia | ERACOM » sont une ligne).
    connus, pris = _elements_des_lignes(p), set()
    nouveaux = []
    for e in _elements_du_profil(brut):
        c = correspondant(e, connus, pris)
        if c:
            pris.add(c["id"])
        else:
            nouveaux.append(e)
    if bilan or nouveaux:
        if bilan:
            profil.ecrire(p)
        for genre, n in profil.completer_depuis_cv(nouveaux).items():
            bilan[profil.NOMS_LISTES_CV[genre][1]] = n
    return bilan


# --- Le tout -------------------------------------------------------------------------------------


def reprendre(dossier_export, reg, parcours_mode="rattacher", avec_profil=True):
    """Reprend tout ce que contient le dossier de l'export : annonces, parcours (puis profil, qui s'appuie
    sur le parcours à jour). Rend {"annonces": bilan, "parcours": bilan, "profil": bilan} pour ce qui
    était là."""
    racine = Path(dossier_export)
    if not racine.is_dir():
        raise RepriseInvalide("%s : dossier introuvable" % racine)
    presents = {k: racine / nom for k, nom in FICHIERS.items() if (racine / nom).is_file()}
    if not presents:
        raise RepriseInvalide("%s : ni annonces.json, ni parcours.json, ni profil.json" % racine)
    lus = {k: lire_json(c, {"annonces": FORMAT_ANNONCES, "parcours": parcours.FORMAT_EXPORT,
                            "profil": FORMAT_PROFIL}[k]) for k, c in presents.items()}
    out = {}
    if "annonces" in lus:
        out["annonces"] = importer_annonces(reg, lus["annonces"], racine)
    if "parcours" in lus and parcours_mode != "non":
        out["parcours"] = importer_parcours(reg, lus["parcours"], parcours_mode)
    if "profil" in lus and avec_profil:
        out["profil"] = completer_profil(lus["profil"])
    return out
