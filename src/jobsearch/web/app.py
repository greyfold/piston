"""Le tableau de bord : où la personne tranche et suit, sur le Mac ou le téléphone.

Pages rendues par le serveur, formulaires simples, un peu de JavaScript sans
bibliothèque (`static/*.js`) : un clic écrit directement dans le registre (actions.appliquer), il n'y a plus
de file d'attente à rapprocher au passage suivant.
"""

import datetime as dt
import json
import os
import re
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlencode

import markdown as md
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.concurrency import run_in_threadpool

import jobsearch

from .. import moteur as moteur_mod
from .. import actions, adequation, ajout, ce_qui_compte, cles, comptes, courrier, dossier, doublons, entretiens, evaluation, followups, parcours, preremplissage, retouches
from .. import exigences, hote, postes_proposes, signalement, spontanee, suivi
from .. import statistiques as stats_mod
from .. import profil as profil_mod
from .. import repertoire as repertoire_mod
from ..formatage import annonce_html, nettoyer
from ..config import DATA, criteres, reglages
from ..db import ECARTEES, ENVOYEES, LIBELLES_STATUT, PIPELINE, STATUTS, Registre
from . import etat_distant
from .auth import COOKIE, autorise, depuis_le_mac, jeton, jeton_valide, meme_origine

ICI = Path(__file__).parent


@asynccontextmanager
async def demarrage(app):
    """Le jeton d'accès existe avant que le serveur n'écoute : l'application Mac le lit dans le
    dossier de données dès que le port répond (auth.py)."""
    jeton()
    from ..travailleur import client as travailleur
    if travailleur.distant():
        etat_distant.prechauffer()            # la première page trouve l'état de la VM déjà lu
    reg = Registre()
    try:                                      # retouche morte avec l'ancien serveur, files qui attendaient
        retouches.reprendre(reg)
    except Exception:
        pass
    try:                                      # dossiers en préparation quand l'application a été quittée
        dossier.reprendre(reg)
    except Exception:
        pass
    try:                                      # « dossier à faire » et file laissée : préparés l'un après l'autre
        dossier.remplir_file(reg)
    except Exception:
        pass
    finally:
        reg.fermer()
    yield


app = FastAPI(title="Piston", docs_url=None, redoc_url=None, openapi_url=None, lifespan=demarrage)
app.mount("/static", StaticFiles(directory=ICI / "static"), name="static")
tpl = Jinja2Templates(directory=ICI / "templates")

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def date_fr(v, court=False):
    if not v:
        return ""
    try:
        d = v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return str(v)
    return "%d %s" % (d.day, MOIS[d.month - 1]) if court else "%d %s %d" % (d.day, MOIS[d.month - 1], d.year)


def jour_fr(v):
    """« mardi 3 nov. », ou « aujourd'hui » / « demain » quand c'est le cas."""
    d = v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])
    n = (d - dt.date.today()).days
    return "aujourd'hui" if n == 0 else "demain" if n == 1 else "%s %s" % (JOURS[d.weekday()], date_fr(d, True))


def repere_fr(v, jour=False):
    """Le repère d'une ligne de liste : (« jeu. », « 14 ») pour un jour, (« nov. », « 24 ») sinon."""
    try:
        d = v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return ("", str(v))
    return (JOURS[d.weekday()][:3] + ".", str(d.day)) if jour else (MOIS[d.month - 1], str(d.day))


def il_y_a(v):
    if not v:
        return ""
    n = (dt.date.today() - dt.date.fromisoformat(str(v)[:10])).days
    return "aujourd'hui" if n == 0 else "hier" if n == 1 else "il y a %d j" % n if n > 0 else "dans %d j" % -n


def jours_restants(v):
    if not v:
        return None
    return (dt.date.fromisoformat(str(v)[:10]) - dt.date.today()).days


def priorite(f, note=None):
    """Ordre « à postuler en premier » : délai proche d'abord, puis la note, puis la fraîcheur.
    Un délai dépassé passe en dernier."""
    j = jours_restants(f.get("delai_postulation"))
    pub = -(int((f.get("publiee_le") or f.get("vue_le") or "0")[:10].replace("-", "") or 0))
    if j is not None and j < 0:
        return (3, 0, 0, pub)
    if j is not None and j <= 14:
        return (0, j, -(note or 0), pub)
    return (1 if note is not None else 2, 0, -(note or 0), pub)


class _SansHtmlBrut(md.extensions.Extension):
    """Le Markdown vient de l'IA, qui lit des annonces : le HTML brut qu'il contient est affiché
    comme du texte (échappé), jamais interprété, et un lien ne mène qu'à http(s) ou mailto."""

    def extendMarkdown(self, m):
        m.preprocessors.deregister("html_block")
        m.inlinePatterns.deregister("html")
        m.treeprocessors.register(_LiensSurs(m), "liens_surs", 0)


class _LiensSurs(md.treeprocessors.Treeprocessor):
    SURS = ("http://", "https://", "mailto:", "/", "#")

    def run(self, racine):
        for el in racine.iter():
            if el.tag == "img":
                self._image(el)
                continue
            v = el.get("href")
            if v is not None and not "".join(v.split()).lower().startswith(self.SURS):
                del el.attrib["href"]

    @staticmethod
    def _image(el):
        """Une image ne se charge sans clic que si elle est locale (un seul « / » au début) : une
        image distante, dont l'adresse peut porter des données, devient un lien ou son texte."""
        src = "".join((el.get("src") or "").split())
        alt = el.get("alt") or ""
        if src.startswith("/") and not src.startswith(("//", "/\\")):
            return
        for attr in list(el.attrib):
            del el.attrib[attr]
        if src.lower().startswith(("http://", "https://")):
            el.tag, el.text = "a", alt or src
            el.set("href", src)
        else:
            el.tag, el.text = "span", alt


def texte_html(t):
    return Markup(md.markdown(t or "", extensions=["sane_lists", "tables", _SansHtmlBrut()]))


tpl.env.filters.update(date_fr=date_fr, jour_fr=jour_fr, repere_fr=repere_fr, il_y_a=il_y_a, texte_html=texte_html, annonce_html=annonce_html, nettoyer=nettoyer,
                       jours_restants=jours_restants, statut=lambda s: LIBELLES_STATUT.get(s, s))
tpl.env.globals.update(TYPES=actions.TYPES, STATUTS=STATUTS, libelle_dossier=dossier.libelle,
                       categories_adequation=adequation.lire, libelles_categories=adequation.LIBELLES,
                       bilan_exigences=exigences.bilan, libelles_niveaux=exigences.LIBELLES)
# La feuille de style porte sa date dans son adresse : un navigateur (ou la vue web de
# l'application Mac) ne garde jamais une ancienne version en cache.
tpl.env.globals["version_css"] = lambda: int(max((ICI / "static" / f).stat().st_mtime for f in ("style.css", "champs.js", "compositeur.js", "entretien.js", "tri.js", "signalement.js")))


def _decomposer_tel(numero, defaut):
    from ..telephone import decomposer
    return decomposer(numero, defaut)


def _date_suisse(iso):
    """aaaa-mm-jj → jj.mm.aaaa (ce que le champ date affiche)."""
    p = (iso or "").split("-")
    return "%s.%s.%s" % (p[2], p[1], p[0]) if len(p) == 3 else (iso or "")


tpl.env.globals["decomposer_tel"] = _decomposer_tel
# La vue web de l'application Mac se signale dans son agent utilisateur (PageWeb.swift,
# `applicationNameForUserAgent`). Sa fenêtre n'a pas de barre de titre : la page laisse la place aux boutons
# de la fenêtre (base.html, `fenetre-mac`). Celle de Windows (plateformes/windows) garde la barre de titre du
# système : rien à laisser. Un navigateur ordinaire n'a rien de plus.
tpl.env.globals["dans_fenetre_mac"] = lambda request: "RechercheEmploi" in request.headers.get("user-agent", "")
# Les mots qui nomment l'ordinateur où tourne l'application (« ton Mac », « ton PC »…) : hote.LIBELLES.
tpl.env.globals["ordi"] = hote.LIBELLES
tpl.env.globals["hote_signalements"] = signalement.hote_relais       # conditions, point 7
# Le moteur d'IA choisi (Claude, Codex, Antigravity, Grok) : les textes des pages le nomment.
tpl.env.globals["ia_active"] = lambda: moteur_mod.fournisseur().vue
tpl.env.globals["noms_ia"] = lambda: {f["id"]: f["nom"] for f in moteur_mod.FOURNISSEURS}
tpl.env.filters["date_suisse"] = _date_suisse


def _reg():
    return Registre()


def retour_sur(retour, defaut="/"):
    """Une adresse de retour de ce site seulement : un chemin qui commence par une seule barre, sans
    antislash (que le navigateur lit comme une barre : « /\\ailleurs » = « //ailleurs ») ni caractère
    de contrôle. Sinon `defaut`."""
    r = retour or ""
    if not r.startswith("/") or r.startswith("//") or "\\" in r or any(ord(c) < 32 or ord(c) == 127 for c in r):
        return defaut
    return r


# Les conditions d'utilisation passent avant toute page, pas seulement avant Aujourd'hui : au premier lancement,
# le superviseur mène la fenêtre à /demarrage dès la première étape de la VM, peut-être pendant que la personne
# lit les conditions ; sans cette garde, elle faisait tout l'accueil et les retrouvait à la fin. Restent libres
# les conditions elles-mêmes, la confidentialité (liée depuis « Signaler ») et l'API (superviseur, enveloppes).
LIBRES_AVANT_CONDITIONS = ("/conditions", "/confidentialite")


@app.middleware("http")
async def garde(request: Request, call_next):
    if request.url.path.startswith("/static"):
        reponse = await call_next(request)
        # Feuille et scripts portent leur date dans l'adresse (?v=), les polices ne changent pas : la vue web
        # les garde sans redemander à chaque page.
        if reponse.status_code == 200 and ("v" in request.query_params or request.url.path.startswith("/static/polices/")):
            reponse.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return reponse
    if request.url.path in ("/connexion", "/entree"):
        return await call_next(request)
    if not autorise(request):
        if request.url.path.startswith("/api/") or "x-jobsearch-jeton" in request.headers:
            return JSONResponse({"erreur": "Jeton absent ou refusé."}, status_code=401)    # l'enveloppe Mac attend 401
        return RedirectResponse("/connexion", status_code=303)
    if request.method == "POST" and not meme_origine(request):
        return HTMLResponse("Origine refusée.", status_code=403)
    if request.method == "GET" and not request.url.path.startswith("/api/") \
            and request.url.path not in LIBRES_AVANT_CONDITIONS and profil_mod.conditions_a_accepter():
        return RedirectResponse("/conditions", status_code=303)
    try:
        return await call_next(request)
    except Exception as e:                  # gardée pour un signalement (en mémoire, anonymisée au départ)
        signalement.noter_erreur(request.method, route_de(request.url.path), e)
        raise


def route_de(chemin):
    """La route d'une adresse du tableau de bord (« /annonce/{emp} ») : un signalement nomme la page sans
    l'identifiant de l'annonce ni ce qui suit « ? »."""
    if not isinstance(chemin, str) or not chemin.startswith("/"):
        return "?"
    chemin = chemin.split("#", 1)[0].split("?", 1)[0]
    for r in app.routes:
        rx = getattr(r, "path_regex", None)
        if rx is not None and rx.match(chemin):
            return r.path
    return "(adresse inconnue)"


def page(request, nom, **ctx):
    ctx.setdefault("msg", request.query_params.get("msg"))
    ctx.setdefault("ok", request.query_params.get("ok") == "1")
    ctx["nav"] = request.url.path
    ctx["dans_reglages"] = any(ctx["nav"] == r or ctx["nav"].startswith(r + "/") for r in REGLAGES)
    ctx["reglage"] = next((r for r in PAGES_REGLAGES if ctx["nav"] == r["href"] or ctx["nav"].startswith(r["href"] + "/")), None)
    ctx["groupes_reglages"] = GROUPES_REGLAGES
    ctx["raisons"] = criteres().get("raisons") or {}
    ctx["aujourdhui"] = dt.date.today().isoformat()
    ctx["profil_manquants"] = profil_mod.manquants()
    ctx["accueil"] = (ctx.get("accueil")                                   # sans menu
                      or (request.url.path.startswith("/bienvenue") and profil_mod.en_accueil())
                      or request.url.path == "/demarrage")
    # La VM ne tourne pas encore (démarrage, échec, arrêt) : un bandeau tout en haut, sans croix, et la connexion
    # à l'IA grisée (base.html, _connexion_ia.html). L'écran de démarrage le montre lui-même.
    ctx["etat_vm"] = None if ctx["nav"] in ("/demarrage", "/connexion", "/entree") else _etat_vm()
    ctx["notifs"] = {"liste": [], "nouvelles": 0} if ctx["accueil"] else _notifications(request)
    ctx["stats_ouvertes"] = False if ctx["accueil"] else _stats_ouvertes()
    p = profil_mod.charger()
    ctx["premiers_pas_affiches"] = p.get(profil_mod.PREMIERS_PAS) == "affichee"
    ctx["apparence"] = profil_mod.apparence(p)
    ctx["fonctions"] = profil_mod.fonctions(p, ia_connectee() if profil_mod.progressif(p) else True)
    # La session du moteur d'IA a expiré (reconnexion.py) : un bandeau sur chaque page, qui rouvre la connexion.
    ctx["session_expiree"] = None if ctx["accueil"] else _session_expiree()
    # La modale « Signaler » (base.html) : seulement si un dépôt est configuré ; l'accord, demandé une fois.
    ctx["signalement"] = {"relais": signalement.relais(), "accord": bool(signalement.accord(p))}
    if "a_configurer" not in ctx:            # le bandeau ne paraît que sur ces pages (base.html)
        ctx["a_configurer"] = _a_configurer() if ctx["nav"] in ("/", "/sante") else []
    return tpl.TemplateResponse(request, nom, ctx)


def _session_expiree():
    """{"id", "nom", "depuis"} du moteur de l'application si sa session est à refaire, sinon None."""
    from .. import reconnexion
    f = moteur_mod.fournisseur()
    marque = reconnexion.requise(f.id)
    return {"id": f.id, "nom": f.nom, "depuis": marque.get("depuis") or ""} if marque else None


def _a_configurer():
    """Les connecteurs actifs qu'un passage n'a pas pu utiliser faute de réglage (bandeau commun)."""
    from .. import connecteurs
    try:
        reg = _reg()
        try:
            return connecteurs.a_configurer(reg)
        finally:
            reg.fermer()
    except Exception:
        return []


# --- Santé du système (bandeau commun) ----------------------------------------


def etat_passage(reg):
    r = reg.cx.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    termine = reg.cx.execute("SELECT MAX(fin) FROM runs WHERE statut IN ('complet','partiel')").fetchone()[0]
    seuil = float((reglages().get("surveillance") or {}).get("alerte_apres_heures", 26))
    age = (dt.datetime.now() - dt.datetime.fromisoformat(termine)).total_seconds() / 3600 if termine else None
    niveau = "ok"
    if r is not None and r["statut"] == "demarre" and (age is None or age <= seuil):
        niveau, texte = "attention", "Passage en cours depuis %s." % r["debut"]
    elif r is None or age is None:
        niveau, texte = "alerte", "Aucun passage pour l'instant."
    elif age > seuil:
        niveau, texte = "alerte", "Dernier passage terminé il y a %d h : la chaîne a raté au moins un matin." % age
    elif r["statut"] == "interrompu":
        niveau, texte = "attention", "Le dernier passage a été interrompu (%s) avant la fin." % (r["fin"] or r["debut"])
    elif r["statut"] == "partiel":
        niveau, texte = "attention", "Dernier passage partiel (%s) : une étape a échoué." % r["fin"]
    elif r["statut"] == "demarre":
        niveau, texte = "attention", "Passage en cours depuis %s." % r["debut"]
    else:
        texte = "Dernier passage complet : %s." % r["fin"]
    return {"niveau": niveau, "texte": texte, "run": dict(r) if r else None}


# --- Notifications : les passages, dans le volet du menu latéral --------------

# Le dernier passage que la personne a vu dans les notifications (posé par base.html à l'ouverture du volet).
COOKIE_NOTIFS = "notifs_vues"
DECLENCHEURS = {"application": "lancé par l'application", "manuel": "lancé à la main",
                "accueil": "première recherche"}
_GRAVITE = {"ok": 0, "en-cours": 1, "attention": 2, "alerte": 3}


def moment_fr(v):
    """« aujourd'hui à 06:30 », « hier à 06:30 », « lundi 9 nov. à 06:30 »."""
    if not v:
        return ""
    n = (dt.date.today() - dt.date.fromisoformat(str(v)[:10])).days
    jour = "aujourd'hui" if n == 0 else "hier" if n == 1 else "%s %s" % (
        JOURS[dt.date.fromisoformat(str(v)[:10]).weekday()], date_fr(v, True))
    return "%s à %s" % (jour, str(v)[11:16]) if len(str(v)) >= 16 else jour


tpl.env.filters["moment_fr"] = moment_fr


def jetons_fr(n):
    """« 950 », « 45 300 », « 1,2 M » : un nombre de jetons lisible d'un coup d'œil."""
    n = int(n or 0)
    if n >= 1_000_000:
        return ("%.1f M" % (n / 1_000_000)).replace(".", ",").replace(",0 M", " M").replace(" M", "\u202fM")
    return "{:,}".format(n).replace(",", "\u202f")


tpl.env.filters["jetons"] = jetons_fr


def _decoder_notifs_vues(vu):
    if vu is None:
        return None, None
    if isinstance(vu, int):
        return vu, None
    s = str(vu).strip()
    if ":" in s:
        r, _, t = s.partition(":")
        return (int(r) if r.lstrip("-").isdigit() else 0), (t or None)
    if s.lstrip("-").isdigit():
        return int(s), None
    return None, None


def _notifs_postulations(reg, vu_tache):
    if not reg.cx.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='taches_claude'").fetchone():
        return [], ""
    lignes = [dict(r) for r in reg.cx.execute(
        "SELECT * FROM taches_claude WHERE type IN ('formulaire', 'pre-formulaire') "
        "AND etat IN ('a_envoyer', 'action_requise', 'connexion', 'arret', 'envoi_a_confirmer') "
        "ORDER BY COALESCE(maj, debut) DESC, id DESC LIMIT 15"
    )]
    if not lignes:
        return [], ""
    jetons = ["%s_%06d" % (t["maj"] or t["debut"], t["id"]) for t in lignes]
    max_jeton = max(jetons)
    seuil = None if vu_tache is not None else None
    out = []
    for i, (t, jeton_) in enumerate(zip(lignes, jetons)):
        emp = t.get("empreinte") or ""
        f = reg.get(emp) if emp else None
        sujet = ("%s — %s" % (f["entreprise"], f["titre"])) if f else "Postulation"
        etat = t["etat"]
        msg = (t.get("message") or "").strip()
        if etat == "a_envoyer":
            niveau, titre = "ok", "Formulaire prêt à vérifier"
            lien, lib = ("/postuler/%s" % emp if emp else None), "Vérifier et envoyer"
            details = [sujet] + ([msg] if msg else [])
        elif etat == "envoi_a_confirmer":
            niveau, titre = "ok", "Envoi détecté : à valider"
            lien, lib = ("/postuler/%s" % emp if emp else None), "Valider l'envoi"
            details = [msg or sujet]
        elif etat in ("action_requise", "connexion"):
            niveau, titre = "alerte", "Postulation en pause : action requise"
            lien, lib = ("/postuler/%s" % emp if emp else None), "Voir l'action et reprendre"
            details = [sujet] + ([msg] if msg else [])
        else:
            niveau, titre = "alerte", "Postulation non validée · erreur"
            lien, lib = ("/?ensuite=1&sel=%s" % emp if emp else None), "Voir sur Aujourd'hui"
            details = [sujet] + ([msg] if msg else [])
        nouvelle = (i == 0) if vu_tache is None else (jeton_ > vu_tache)
        out.append({
            "id": "tache-%d" % t["id"], "niveau": niveau, "titre": titre, "lignes": details,
            "etapes": [], "quand": t["maj"] or t["debut"], "detail": "postulation",
            "lien": {"href": lien, "texte": lib} if lien else None, "nouvelle": nouvelle,
        })
    return out, max_jeton


def notifications(reg, vu=None):
    """Les passages et les événements de postulation en notifications, le plus récent d'abord.
    `vu` : marqueur du dernier élément vu (`<run_id>` ou `<run_id>:<jeton_tache>`)."""
    vu_run, vu_tache = _decoder_notifs_vues(vu)
    seuil = float((reglages().get("surveillance") or {}).get("alerte_apres_heures", 26))
    runs = [dict(r) for r in reg.cx.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 20")]
    notifs_post, max_tache = _notifs_postulations(reg, vu_tache)
    if not runs and not notifs_post:
        return {"liste": [], "nouvelles": 0, "niveau": "ok", "dernier": 0}
    dernier_run = runs[0]["id"] if runs else 0
    vu_r = (dernier_run - 1 if vu_run is None else vu_run) if runs else 0
    heures = lambda v: (dt.datetime.now() - dt.datetime.fromisoformat(v)).total_seconds() / 3600 if v else None
    entete = []
    if runs:
        etat = etat_passage(reg)
        if etat["niveau"] == "alerte":
            entete.append({"id": None, "niveau": "alerte", "titre": "Pas de passage depuis plus d'un jour",
                           "lignes": [etat["texte"], "Ouvre l'application le matin, ou lance un passage depuis la "
                                                     "barre des menus."], "quand": "", "detail": "", "etapes": [],
                           "nouvelle": True})
        ia = _ia_non_connectee(reg)
        if ia:
            # Une seule entrée, tant que l'IA n'est pas connectée, au lieu d'un échec à chaque passage ;
            # « nouvelle » seulement jusqu'à ce que la personne l'ait vue.
            entete.append({"id": None, "niveau": "attention", "titre": "Ton IA n'est pas connectée",
                           "lignes": ["Les annonces restent à trancher sans note ni pré-sélection, et les dossiers "
                                      "ne s'écrivent pas."],
                           "lien": {"href": "/ia", "texte": "Connecter ton IA"}, "quand": ia.get("le") or "",
                           "detail": "", "etapes": [], "nouvelle": int(ia.get("passage") or 0) > vu_r})
    corps = []
    for r in runs:
        if r["statut"] == "complet":
            niveau, titre = "ok", "Passage terminé"
        elif r["statut"] == "partiel":
            niveau, titre = "attention", "Passage terminé, une étape a échoué"
        elif r["statut"] == "demarre" and r["id"] == dernier_run and (heures(r["debut"]) or 0) <= seuil:
            niveau, titre = "en-cours", "Passage en cours"
        else:
            niveau, titre = "alerte", "Passage interrompu"
        etapes = [dict(e, compteurs=json.loads(e["compteurs"] or "{}")) for e in reg.cx.execute(
            "SELECT etape, statut, compteurs, erreur FROM run_etapes WHERE run_id=? ORDER BY id", (r["id"],))]
        lignes = [x.lstrip("⚠ ").strip() for x in (r["resume"] or "").splitlines() if x.strip()]
        detail = DECLENCHEURS.get(r["declencheur"] or "", r["declencheur"] or "")
        corps.append({"id": r["id"], "niveau": niveau, "titre": titre, "lignes": lignes, "etapes": etapes,
                      "quand": r["fin"] or r["debut"], "detail": detail, "nouvelle": r["id"] > vu_r})
    if notifs_post:
        corps = sorted(corps + notifs_post, key=lambda n: n.get("quand") or "", reverse=True)
    liste = entete + corps
    nouvelles = [n for n in liste if n["nouvelle"]]
    niveau = max((n["niveau"] for n in nouvelles), key=_GRAVITE.get, default="ok")
    dernier = ("%d:%s" % (dernier_run, max_tache)) if max_tache else dernier_run
    return {"liste": liste, "nouvelles": len(nouvelles), "niveau": niveau, "dernier": dernier}


def _ia_non_connectee(reg):
    """L'IA vue non connectée par un passage, sauf si elle l'est depuis (connexion faite entre deux passages)."""
    from ..pipeline import ia_non_connectee
    ia = ia_non_connectee(reg)
    if not ia:
        return None
    try:
        return None if ia_connectee() else ia
    except Exception:
        return ia


def _notifications(request):
    """Pour le menu latéral de chaque page ; une base illisible ne doit pas empêcher la page de s'ouvrir."""
    vu = request.cookies.get(COOKIE_NOTIFS)
    try:
        reg = _reg()
        try:
            return notifications(reg, vu)
        finally:
            reg.fermer()
    except Exception:
        return {"liste": [], "nouvelles": 0, "niveau": "ok", "dernier": 0}


def _stats_ouvertes():
    """Pour le menu latéral : les statistiques paraissent dès SEUIL candidatures envoyées ; une base illisible les cache."""
    try:
        reg = _reg()
        try:
            return stats_mod.ouvertes(reg)
        finally:
            reg.fermer()
    except Exception:
        return False


# --- Pages --------------------------------------------------------------------


# Le tri passé pour cette ouverture de la fenêtre : un cookie de session. Tant qu'il manque et qu'une annonce
# attend une décision, l'accueil ouvre d'abord le tri (/trier). L'application charge `/?ouverture=1` à chaque
# ouverture de sa fenêtre : le tri repasse alors devant, même si la vue web a gardé le cookie (l'application
# reste dans la barre des menus, fenêtre fermée).
COOKIE_TRI = "tri_passe"


def a_trancher_par_urgence(reg, evals):
    """Les annonces qui attendent une décision, la plus pressée d'abord (délai, puis note, puis fraîcheur).
    Parcours ou critères pas encore renseignés : aucune, la personne n'a rien sur quoi trancher."""
    if not profil_mod.peut_trancher():
        return []
    note = lambda f: evals[f["empreinte"]]["note_globale"] if f["empreinte"] in evals else None
    return sorted(reg.liste(["A", "B", "nouvelle"]), key=lambda f: priorite(f, note(f)))


@app.get("/", response_class=HTMLResponse)
def accueil(request: Request, ensuite: str = "", ouverture: str = ""):
    if profil_mod.en_accueil():                    # premier lancement : les avantages, puis l'assistant
        return RedirectResponse("/bienvenue", status_code=303)
    reg = _reg()
    try:
        evals = evaluation.toutes(reg)
        note = lambda f: evals[f["empreinte"]]["note_globale"] if f["empreinte"] in evals else None
        a_trancher = a_trancher_par_urgence(reg, evals)
        # À l'ouverture, ce qui est à trancher passe avant tout le reste. « Tableau de bord » (ensuite=1)
        # ou un message de retour d'action laissent le tableau de bord s'afficher.
        tri_passe = request.cookies.get(COOKIE_TRI) and not ouverture
        if a_trancher and not ensuite and not tri_passe and "msg" not in request.query_params \
                and "sel" not in request.query_params:
            return RedirectResponse("/trier", status_code=303)
        from .. import agent_claude
        try:
            agent_claude.relever(reg)
        except Exception:
            pass
        # Seules les annonces encore à envoyer : une postulation validée quitte la liste aussitôt (elle est dans Candidatures).
        candidatures_jour = reg.liste(["retenue"])
        dossiers = {f["empreinte"]: infos_dossier(reg, f) for f in candidatures_jour}
        taches_postulation = agent_claude.dernieres_postulations(reg, [f["empreinte"] for f in candidatures_jour])
        statuts_postulation = {
            f["empreinte"]: agent_claude.statut_postulation(
                f, dossiers.get(f["empreinte"]), taches_postulation.get(f["empreinte"])
            )
            for f in candidatures_jour
        }
        tache_jobroom = agent_claude.vue(agent_claude.derniere(reg, "pre-jobroom"))
        retenues = sorted(
            candidatures_jour,
            key=lambda f: (statuts_postulation[f["empreinte"]]["priorite"], *priorite(f, note(f))),
        )
        postules = {f["empreinte"] for f in candidatures_jour if postuler_ouvert(reg, f["empreinte"])}
        p = profil_mod.charger()
        claude = etat_ia()
        premiers = (profil_mod.premiers_pas(p, ia_connectee=bool(claude.get("connecte")))
                    if p.get(profil_mod.PREMIERS_PAS) == "affichee" else [])
        if premiers:                               # une étape faite le reste ; tout fait : « Bien démarrer » s'en va pour de bon
            profil_mod.noter_premiers_pas(premiers)
            if all(t[5] for t in premiers):
                premiers = []
        # L'IA joignable mais plus connectée (hors checklist, qui le dit déjà) : un bandeau à l'ouverture, pas le tutoriel.
        # Session expirée : le bandeau commun (base.html) le dit déjà, avec la reconnexion.
        ia_deconnectee = (bool(claude.get("installe")) and not claude.get("connecte") and not premiers
                          and not claude.get("session_expiree"))
        # Vue liste-détail : la liste à gauche, l'annonce choisie à droite (par défaut le premier dossier à envoyer).
        a_venir = entretiens.a_venir(reg)
        rel = followups.relances(reg)
        sections = ([("retenues", "Dossiers prêts à envoyer", [f["empreinte"] for f in retenues]),
                     ("entretiens", "Entretiens à venir", [e["_annonce"]["empreinte"] for e in a_venir]),
                     ("relances", "Relances dues", [f["empreinte"] for f in rel["dues"]])])
        ordre = [emp for _, _, emps in sections for emp in emps]
        section = lambda emp: next(((a, n) for a, n, emps in sections if emp in emps), None)
        sel = request.query_params.get("sel", "")
        courrier_a_trancher = courrier.pour_le_tableau(reg, reg.liste(["candidature", "entretien", "offre"]))
        courrier_sel = next((c for c in courrier_a_trancher if sel == "courrier-%s" % c["id"]), None)
        detail, explicite = ({}, True) if courrier_sel else detail_liste(reg, request, ordre, lambda emp: lien_sel("/", emp), section)
        reponse = page(request, "accueil.html", a_trancher=a_trancher, evals=evals,
                    premiers_pas=premiers, ia_deconnectee=ia_deconnectee,
                    tache_jobroom=tache_jobroom, etats_taches=agent_claude.ETATS,
                    dossiers=dossiers, taches_postulation=taches_postulation, statuts_postulation=statuts_postulation,
                    courrier_a_trancher=courrier_a_trancher, courrier_sel=courrier_sel,
                    selection_explicite=explicite, **detail,
                    courrier_recent=courrier.recents(reg), ouvertes=reg.liste(["candidature", "entretien", "offre"]),
                    retenues=retenues, postules=postules, relances=rel,
                    jobroom=followups.jobroom(reg),
                    sans_reponse=followups.sans_reponse(reg), stats=reg.stats(),
                    entretiens=a_venir,
                    rythme=followups.rythme(reg))
        if ensuite:
            reponse.set_cookie(COOKIE_TRI, "1", httponly=True, samesite="strict")
        return reponse
    finally:
        reg.fermer()


@app.get("/trier", response_class=HTMLResponse)
def trier(request: Request):
    """Le tri en mode concentré : une annonce à la fois, oui, non ou peut-être, jusqu'à la dernière. Plus rien à
    trancher : droit au tableau de bord (« À faire aujourd'hui »), avec le message de la dernière décision."""
    reg = _reg()
    try:
        evals = evaluation.toutes(reg)
        a_trancher = a_trancher_par_urgence(reg, evals)
        if not a_trancher:
            suite = {"ensuite": "1"}
            if request.query_params.get("msg"):
                suite.update(msg=request.query_params["msg"], ok=request.query_params.get("ok", ""))
            return RedirectResponse("/?" + urlencode(suite), status_code=303)
        return page(request, "trier.html", a_trancher=a_trancher, evals=evals, concentre=True,
                    meme_employeur=doublons.acceptees_meme_employeur(reg, a_trancher))
    finally:
        reg.fermer()


# Les onglets d'une annonce, dans l'ordre ; « dossier », « analyse » et « entretien » seulement s'ils existent. Le
# dossier, quand il y en a un, vient en premier et s'ouvre par défaut : c'est ce qu'il reste à faire de l'annonce.
# L'analyse montre ce que la préparation du dossier a vérifié et écrit : contrôles, Analyse.md, CV, lettre, envoi.
ONGLETS_ANNONCE = ("suivi", "dossier", "adequation", "analyse", "sources", "journal", "entretien")


def contexte_annonce(reg, emp, onglet="", doc="", base=None):
    """Ce que montre le détail d'une annonce (`_annonce_detail.html`), sur sa page ou dans le volet de droite
    d'une vue liste-détail. `base` : l'adresse à laquelle s'ajoute « onglet=… » (la page qui montre le détail).
    None si l'annonce n'existe pas."""
    plein = reg.resoudre(emp) or emp
    f = reg.get(plein)
    if not f:
        return None
    hist = [dict(r) for r in reg.cx.execute(
        "SELECT * FROM actions WHERE empreinte=? ORDER BY id DESC LIMIT 20", (plein,))]
    jr_limite = followups.echeance_jobroom(f["postulee_le"]) if f.get("postulee_le") else None
    ent = entretiens.lire(plein)
    dos = infos_dossier(reg, f)
    from .. import agent_claude
    tache_postulation = agent_claude.vue(agent_claude.derniere_postulation(reg, plein))
    st_postulation = agent_claude.statut_postulation(f, dos, tache_postulation)
    lien_off = f.get("url_postuler") or f.get("url") or ""
    compte_portail = comptes.chercher(reg, lien_off) if lien_off else None
    canal_propose = preremplissage.canal_depuis(lien_off) if lien_off else ""
    # Le suivi (étapes, entretiens et leurs notes) dès le oui ; une fois la candidature partie, il s'ouvre en premier.
    ent_suivi = entretiens.liste(reg, plein, ent)
    prepa = suivi.preparation(f, ent_suivi)
    suivi_ouvert = f["statut"] in suivi.STATUTS_SUIVI or any(e["id"] for e in ent_suivi)
    defaut = "suivi" if suivi_ouvert and f["statut"] in ENVOYEES else "dossier" if dos else "adequation"
    if onglet not in ONGLETS_ANNONCE or (onglet in ("dossier", "analyse") and not dos) \
            or (onglet == "entretien" and not (ent or prepa)) or (onglet == "suivi" and not suivi_ouvert):
        onglet = defaut
    contexte = contexte_dossier(reg, f, dos, doc) if onglet == "dossier" \
        else {"pieces": pieces_dossier(reg, f, dos)} if onglet == "analyse" else {}
    if onglet == "suivi":
        contexte = {"etapes_suivi": suivi.etapes(f, ent_suivi),
                    "accuse": courrier.accuse_recu(reg, plein, f.get("accuse_le")),
                    "chronologie": suivi.chronologie(f, reg.journal(plein), ent_suivi)}
    base = base or "/annonce/%s" % plein
    sep = "&" if "?" in base else "?"
    return dict(f=f, journal=reg.journal(plein), historique=hist,
                ev=evaluation.lire(reg, plein), dos=dos, postule=postuler_ouvert(reg, plein),
                tache_postulation=tache_postulation, statut_postulation=st_postulation,
                avertissement_ia=profil_mod.avertissement_postulation_ia_a_afficher(),
                compte_portail=compte_portail, canal_propose=canal_propose,
                jr_limite=jr_limite, envoyee=f["statut"] in ENVOYEES, ent=ent,
                suivi_ouvert=suivi_ouvert, entretiens_suivi=ent_suivi, prepa=prepa,
                evaluation_en_cours=plein in ajout.EN_COURS, onglet=onglet, onglet_defaut=defaut,
                base_onglets=base, retour_detail=base if onglet == defaut else base + sep + "onglet=" + onglet,
                meme_employeur=doublons.acceptees_meme_employeur(reg, [f]).get(plein, []), **contexte)


def detail_liste(reg, request, emps, base, section=None):
    """Le volet de droite d'une vue liste-détail : l'annonce choisie (`sel`), sinon la première de `emps`.
    Renvoie (contexte du détail ou {}, sélection explicite). `base(emp)` : l'adresse de la page qui la montre ;
    `section(emp)` : (ancre, nom) de la section de la liste où elle se trouve, pour le retour du détail."""
    q = request.query_params
    sel = q.get("sel", "")
    emp = (reg.resoudre(sel) or sel) if sel else (emps[0] if emps else None)
    detail = contexte_annonce(reg, emp, q.get("onglet", ""), q.get("doc", ""), base(emp)) if emp else None
    if not detail:
        return {}, bool(sel)
    detail["retour_volet"] = section(detail["f"]["empreinte"]) if section else None
    return detail, bool(sel)


def lien_sel(base, emp):
    """L'adresse d'une page liste-détail avec `emp` choisie, en gardant ses autres paramètres (filtres)."""
    return base + ("&" if "?" in base else "?") + "sel=" + quote(emp)


@app.get("/annonce/{emp}", response_class=HTMLResponse)
def annonce(request: Request, emp: str, onglet: str = "", doc: str = ""):
    reg = _reg()
    try:
        detail = contexte_annonce(reg, emp, onglet, doc)
        if not detail:
            return HTMLResponse("Annonce introuvable.", status_code=404)
        return page(request, "annonce.html", **detail)
    finally:
        reg.fermer()


def postuler_ouvert(reg, emp):
    """« Postuler sur le site » déjà cliqué pour cette annonce (trace de l'action `postuler`)."""
    return reg.cx.execute("SELECT 1 FROM actions WHERE empreinte=? AND type='postuler' AND resultat='ok' LIMIT 1",
                          (emp,)).fetchone() is not None


def fichiers_dossier(d):
    """Les documents à joindre (Word et PDF) du dossier, par nom."""
    chemin = Path(d["chemin"])
    if not chemin.is_dir():
        return []
    return sorted(p.name for p in chemin.iterdir() if p.suffix in (".docx", ".pdf") and not p.name.startswith(("~", ".")))


def pieces_dossier(reg, f, d):
    """Les pièces écrites du dossier, (nom, texte), dans l'ordre de l'onglet Analyse ; la lettre à la date du jour."""
    chemin = Path(d["chemin"])
    dossier.mettre_a_date(reg, f["empreinte"])
    return [(nom, (chemin / nom).read_text(encoding="utf-8"))
            for nom in ("Analyse.md", "CV.md", "Lettre.md", "Envoi.md") if (chemin / nom).exists()]


def contexte_dossier(reg, f, d, choix=""):
    """Ce que l'onglet Dossier montre : documents (et celui en aperçu), retouches, mots-clés. `pieces` dit
    quelles pièces écrites existent (les retouches portent sur le CV et la lettre) ; elles se lisent dans l'onglet
    Analyse, avec les contrôles."""
    from ..lettre import date_cible
    emp = f["empreinte"]
    chemin = Path(d["chemin"])
    pieces = pieces_dossier(reg, f, d)
    fichiers = fichiers_dossier(d)
    documents = documents_dossier(fichiers, chemin)
    # Document affiché : celui demandé (« cv », « lettre », ou un fichier précis), sinon le CV ; chacun en PDF,
    # plus fidèle, sauf s'il est en retard sur le Word (la machine virtuelle ne l'a pas encore refait).
    document = next((x for x in documents if choix in (x["piece"], *x["formats"].values())), documents[0] if documents else None)
    fichier_demande = choix in fichiers          # un fichier précis : son aperçu, pas l'éditeur
    choix = choix if fichier_demande else (document["apercu"] if document else None)
    from ..motscles import VERSION, analyser
    motscles = None
    if (chemin / "motscles.json").exists():
        motscles = json.loads((chemin / "motscles.json").read_text(encoding="utf-8"))
    autre_langue = dossier.langue_choisie(f)           # un CV dans une autre langue ne se mesure pas contre l'annonce
    if autre_langue:
        motscles = None
    elif (not motscles or motscles.get("version") != VERSION) and (chemin / "CV.md").exists() \
            and (chemin / "Annonce.md").exists():
        # Mesure absente ou d'une version plus ancienne : refaite à la volée, rien n'est écrit.
        motscles = analyser((chemin / "CV.md").read_text(encoding="utf-8"),
                            (chemin / "Annonce.md").read_text(encoding="utf-8"), f.get("entreprise"),
                            lieu=f.get("lieu"))
    # Un PDF s'affiche une page à la fois (_dossier.html) : la taille de chacune, pour réserver sa place.
    # Son texte, ligne par ligne, devient un calque sélectionnable sur chaque page : on y choisit le passage à
    # commenter.
    pages = texte_pages = None
    if choix and choix.endswith(".pdf"):
        from .. import apercu
        try:
            pages = apercu.pages_pdf(chemin / choix)
            texte_pages = apercu.texte_pdf(chemin / choix)
        except Exception:                       # PDF illisible : l'aperçu du navigateur, tel quel
            pages = texte_pages = None
    toutes = retouches.du_dossier(reg, emp)
    return {"pieces": pieces, "fichiers": fichiers, "apercu": choix, "apercu_pages": pages,
            "texte_pages": texte_pages, "motscles": motscles, "date_lettre": date_cible(f),
            "retouches": toutes, "file_retouches": retouches.file_affichee(toutes),
            "cle_retouches": retouches.cle_suivi(toutes), "en_retouche": retouches.en_retouche(d),
            "documents": documents, "document": document,
            "langue_doc": dossier.langue_dossier(f), "langues_dossier": dossier.LANGUES_DOSSIER,
            "piece_apercu": document["piece"] if document and document["piece"] in retouches.PIECES else "cv",
            "modifiable": bool(document and not fichier_demande and document["piece"] in retouches.PIECES
                               and d["etat"] not in dossier.EN_PREPARATION + ("importe",)
                               and (chemin / retouches.PIECES[document["piece"]][0]).exists())}


def piece_du_fichier(nom):
    """« cv » ou « lettre » d'après le nom d'un document du dossier ; None pour un autre."""
    return "lettre" if _est_lettre(nom) else "cv" if "CV" in nom else None


def pdf_perime(chemin, pdf, docx):
    """Le PDF date d'avant son Word : le Word a été refait (date de la lettre, modification) et la machine
    virtuelle n'a pas encore imprimé le PDF. Une seconde d'écart : les deux sont écrits l'un après l'autre."""
    try:
        return (chemin / pdf).stat().st_mtime < (chemin / docx).stat().st_mtime - 1
    except OSError:
        return False


def documents_dossier(fichiers, chemin):
    """Un onglet par document : le CV, puis la lettre, chacun avec ses formats ({"pdf": nom, "docx": nom}) et le
    fichier à montrer (`apercu`) ; un fichier d'un autre genre (dossier repris) a son propre onglet."""
    docs = {}
    for nom in fichiers:
        piece = piece_du_fichier(nom) or nom
        x = docs.setdefault(piece, {"piece": piece, "formats": {},
                                    "libelle": {"cv": "CV", "lettre": "Lettre de motivation"}.get(piece, nom)})
        x["formats"].setdefault(nom.rsplit(".", 1)[1], nom)
    for x in docs.values():
        pdf, docx = x["formats"].get("pdf"), x["formats"].get("docx")
        x["pdf_perime"] = bool(pdf and docx and pdf_perime(chemin, pdf, docx))
        x["apercu"] = pdf if pdf and not x["pdf_perime"] else docx or pdf
    return sorted(docs.values(), key=lambda x: ({"cv": 0, "lettre": 1}.get(x["piece"], 2), x["piece"]))


def _vers(retour, defaut, msg, ok, ancre=""):
    """Redirige vers `retour` (adresse du site, sinon `defaut`) avec le message d'une action."""
    base, _, a = retour_sur(retour, defaut).partition("#")
    a = ancre or a
    return RedirectResponse("%s%smsg=%s&ok=%d%s" % (base, "&" if "?" in base else "?", quote(msg), int(ok),
                                                     "#" + a if a else ""), status_code=303)


@app.post("/annonce/{emp}/original")
def annonce_original(emp: str, retour: str = Form("")):
    from .. import originaux
    from ..pipeline import Passage
    reg = _reg()
    try:
        f = reg.get(emp)
        if not f:
            return HTMLResponse("Annonce introuvable.", status_code=404)
        ok = originaux.recharger(reg, f, Passage(reg).sources())
        msg = "Texte original rechargé." if ok else "Annonce originale introuvable (retirée des plateformes ?)."
        return _vers(retour, "/annonce/%s?onglet=sources" % emp, msg, ok)
    finally:
        reg.fermer()


@app.post("/annonce/{emp}/texte")
def annonce_texte(emp: str, texte: str = Form(""), retour: str = Form("")):
    """Le texte de l'annonce collé à la main (Indeed, LinkedIn, un extrait seulement). L'annonce est notée sur
    ce texte ; retenue sans dossier, son dossier se prépare ensuite."""
    from .. import originaux
    reg = _reg()
    try:
        if not reg.get(emp):
            return HTMLResponse("Annonce introuvable.", status_code=404)
        defaut = "/annonce/%s?onglet=sources" % emp
        try:
            originaux.coller(reg, emp, texte)
        except originaux.TexteRefuse as e:
            return _vers(retour, defaut, "Texte non enregistré : %s." % e, False)
        msg = "Texte de l'annonce enregistré."
        faire_dossier = any(f["empreinte"] == emp for f in dossier.a_produire(reg))
        lancer = (lambda: dossier.produire_en_tache(emp)) if faire_dossier else None
        if ajout.a_evaluer(reg, emp) and emp not in ajout.EN_COURS:
            ajout.evaluer_en_tache(emp, puis=lancer)
            msg += " Évaluation en cours" + (", puis le dossier." if lancer else ".")
        elif lancer:
            try:
                lancer()
                msg += " Le dossier se prépare."
            except evaluation.EvaluationImpossible as e:
                msg += " Dossier impossible : %s." % e
        return _vers(retour, defaut, msg, True)
    finally:
        reg.fermer()


@app.post("/annonce/{emp}/preparation")
def enregistrer_preparation(emp: str, motivation: str = Form(""), exemples: str = Form(""),
                            questions: str = Form(""), faite: str = Form(""), retour: str = Form("")):
    """Notes personnelles, indépendantes de la fiche Markdown et des notes de l'entretien tenu."""
    with _reg() as reg:
        f = reg.get(emp)
        if not f:
            return HTMLResponse("Annonce introuvable.", status_code=404)
        defaut = "/annonce/%s?onglet=entretien" % emp
        prepa = suivi.preparation(f, entretiens.liste(reg, emp, entretiens.lire(emp)))
        if not prepa or not prepa["active"]:
            return _vers(retour, defaut, "Aucun entretien à préparer pour cette candidature.", False)
        notes = {"motivation": motivation.strip(), "exemples": exemples.strip(), "questions": questions.strip()}
        if any(len(v) > 5000 for v in notes.values()):
            return _vers(retour, defaut, "Limite chaque réponse à 5 000 caractères.", False)
        if faite == "1":
            notes["faite_le"] = prepa["notes"]["faite_le"] if prepa["faite"] else dt.date.today().isoformat()
            notes["tour"] = prepa["tour"]
        reg.maj(emp, extra={**(f.get("extra") or {}), "preparation_entretien": notes})
        reg.commit()
        return _vers(retour, defaut, "Préparation enregistrée.", True)


def _champs_entretien(form):
    return {k: form.get(k, "") for k in ("date", "heure", "etape", "avec", "lieu", "notes")}


@app.post("/annonce/{emp}/entretiens")
async def entretien_ajouter(request: Request, emp: str):
    """Ajouter un entretien depuis l'onglet Suivi (ou des notes au rendez-vous de la fiche de préparation). Une
    candidature encore sans entretien passe en « entretien » ; un entretien à venir devient l'échéance."""
    form = await request.form()
    return await run_in_threadpool(_entretien_ajouter, emp, form)


def _entretien_ajouter(emp, form):
    reg = _reg()
    try:
        f = reg.get(emp)
        if not f:
            return HTMLResponse("Annonce introuvable.", status_code=404)
        defaut = "/annonce/%s?onglet=suivi" % emp
        retour = form.get("retour", "")
        champs = _champs_entretien(form)
        try:
            entretiens.ajouter(reg, emp, champs)
            date = champs["date"].strip()                                  # vérifiée par ajouter()
            a_venir = date >= dt.date.today().isoformat()
            if f["statut"] in ("retenue", "candidature"):
                actions.appliquer(reg, emp, "entretien", {"date": date})       # valide aussi l'entretien
            elif f["statut"] == "entretien" and a_venir:
                actions.appliquer(reg, emp, "echeance", {"date": date, "prochaine": "Préparer l'entretien"})
            else:
                reg.commit()
        except (entretiens.EntretienRefuse, actions.ActionRefusee) as e:
            reg.cx.rollback()
            return _vers(retour, defaut, "Entretien non enregistré : %s." % e, False)
        return _vers(retour, defaut, "Entretien enregistré.", True)
    finally:
        reg.fermer()


@app.post("/annonce/{emp}/entretiens/{ident}")
async def entretien_modifier(request: Request, emp: str, ident: int):
    form = await request.form()
    return await run_in_threadpool(_entretien_modifier, emp, ident, form)


def _entretien_modifier(emp, ident, form):
    reg = _reg()
    try:
        if not reg.get(emp):
            return HTMLResponse("Annonce introuvable.", status_code=404)
        defaut = "/annonce/%s?onglet=suivi" % emp
        retour = form.get("retour", "")
        try:
            if form.get("supprimer"):
                entretiens.supprimer(reg, emp, ident)
                msg = "Entretien retiré."
            else:
                avant = entretiens.un(reg, emp, ident)
                champs = _champs_entretien(form)
                entretiens.modifier(reg, emp, ident, champs)
                msg = "Entretien enregistré."
                date = champs["date"].strip()
                # Une date confirmée ou déplacée, à venir : elle devient l'échéance de la candidature.
                if avant and (avant["a_confirmer"] or avant["date"] != date) and date >= dt.date.today().isoformat() \
                        and reg.get(emp)["statut"] == "entretien":
                    actions.appliquer(reg, emp, "echeance", {"date": date, "prochaine": "Préparer l'entretien"})
            reg.commit()
        except (entretiens.EntretienRefuse, actions.ActionRefusee) as e:
            reg.cx.rollback()
            return _vers(retour, defaut, "Entretien non enregistré : %s." % e, False)
        return _vers(retour, defaut, msg, True)
    finally:
        reg.fermer()


@app.post("/annonce/{emp}/evaluer")
def annonce_evaluer(emp: str, retour: str = Form("")):
    reg = _reg()
    try:
        f = reg.get(emp)
        if not f:
            return HTMLResponse("Annonce introuvable.", status_code=404)
        try:
            bilan = evaluation.evaluer_lot(reg, [f])
            ok = bilan["evaluees"] == 1
            msg = "Annonce évaluée." if ok else "Évaluation impossible : %s" % "; ".join(bilan["erreurs"])
        except (evaluation.EvaluationImpossible, FileNotFoundError) as e:
            ok, msg = False, "Évaluation impossible : %s" % e
        return _vers(retour, "/annonce/%s?onglet=adequation" % emp, msg, ok, "evaluation")
    finally:
        reg.fermer()


@app.post("/courrier/{ident}")
def courrier_trancher(ident: str, decision: str = Form("ignore"), empreinte: str = Form(""), classe: str = Form("")):
    reg = _reg()
    try:
        courrier.clore(reg, ident, "applique" if decision == "applique" else "ignore", empreinte or None, classe or None)
        msg, ok = ("Courrier appliqué." if decision == "applique" else "Courrier ignoré."), True
    except actions.ActionRefusee as e:
        msg, ok = "Refusé : %s" % e, False
    finally:
        reg.fermer()
    return RedirectResponse("/?msg=%s&ok=%d#courrier" % (quote(msg), int(ok)), status_code=303)


def infos_dossier(reg, f):
    """Le dossier d'une annonce, produit par la plateforme (data/dossiers). None sinon."""
    return dossier.etat(reg, f["empreinte"])


def adresse_dossier(emp, **params):
    """Le dossier se lit dans l'onglet Dossier de l'annonce."""
    q = urlencode({"onglet": "dossier", **{k: v for k, v in params.items() if v not in (None, "")}})
    return "/annonce/%s?%s" % (quote(emp), q)


@app.get("/dossier/{emp}")
def dossier_page(request: Request, emp: str):
    """Ancienne page du dossier : il est maintenant l'onglet Dossier de l'annonce."""
    q = request.query_params
    return RedirectResponse(adresse_dossier(emp, doc=q.get("doc"), msg=q.get("msg"), ok=q.get("ok")), status_code=303)


@app.get("/dossier/{emp}/tout.zip")
def dossier_tout(emp: str):
    """Tous les documents à joindre (Word et PDF) en une archive, la lettre à la bonne date."""
    import io
    import zipfile
    reg = _reg()
    try:
        _rendu_a_jour(reg, emp)
        f = reg.get(emp)
        d = infos_dossier(reg, f) if f else None
        noms = fichiers_dossier(d) if d else []
    finally:
        reg.fermer()
    if not noms:
        return HTMLResponse("Aucun document dans ce dossier.", status_code=404)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        for nom in noms:
            chemin = _document(f, d, nom)
            if chemin:
                z.write(chemin, nom)
    nom_zip = "Dossier-%s.zip" % re.sub(r"[^\w-]+", "-", f.get("entreprise") or "candidature").strip("-")
    return Response(tampon.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % nom_zip})


def _rendu_a_jour(reg, emp):
    """Avant de servir un Word ou un PDF : refait s'il est en retard sur une modification à la main pas encore
    rendue (sans IA)."""
    try:
        dossier.rendre_si_besoin(reg, emp)
    except Exception:
        reg.cx.rollback()                       # rendu impossible : on sert le fichier tel qu'il est


@app.get("/dossier/{emp}/fichier/{nom}")
def dossier_fichier(emp: str, nom: str):
    from fastapi.responses import FileResponse
    reg = _reg()
    try:
        _rendu_a_jour(reg, emp)
        f = reg.get(emp)
        d = infos_dossier(reg, f) if f else None
    finally:
        reg.fermer()
    if not d or "/" in nom or nom.startswith(".") or not nom.endswith((".docx", ".pdf", ".md")):
        return HTMLResponse("Fichier introuvable.", status_code=404)
    chemin = _document(f, d, nom)
    if not chemin:
        return HTMLResponse("Fichier introuvable.", status_code=404)
    return FileResponse(chemin, filename=nom)


def _est_lettre(nom):
    return any(m in nom for m in ("Cover-Letter", "Lettre", "Letter"))


def _document(f, d, nom):
    """Le fichier à servir. Une lettre est toujours à la bonne date : celle du jour, ou la
    date d'envoi une fois la candidature partie."""
    racine = Path(d["chemin"]).resolve()
    chemin = (racine / nom).resolve()
    if not chemin.is_relative_to(racine) or not chemin.is_file():
        return None
    if _est_lettre(nom) and nom.endswith(".docx"):
        reg = _reg()
        try:
            dossier.mettre_a_date(reg, f["empreinte"])
        finally:
            reg.fermer()
    return chemin


@app.get("/dossier/{emp}/apercu/{nom}")
def dossier_apercu(emp: str, nom: str):
    """Aperçu d'un document : PDF tel quel, Word converti en page A4."""
    from fastapi.responses import FileResponse
    from .. import apercu
    reg = _reg()
    try:
        f = reg.get(emp)
        d = infos_dossier(reg, f) if f else None
    finally:
        reg.fermer()
    if not d or "/" in nom or nom.startswith(".") or not nom.endswith((".docx", ".pdf")):
        return HTMLResponse("Document introuvable.", status_code=404)
    chemin = _document(f, d, nom)
    if not chemin:
        return HTMLResponse("Document introuvable.", status_code=404)
    if nom.endswith(".pdf"):
        return FileResponse(chemin, media_type="application/pdf", filename=nom, content_disposition_type="inline")
    try:
        return HTMLResponse(apercu.docx_en_html(chemin, f.get("langue")))
    except Exception as e:
        return HTMLResponse("Aperçu impossible : %s" % type(e).__name__, status_code=500)


@app.get("/dossier/{emp}/page/{nom}/{n}")
def dossier_page(emp: str, nom: str, n: int):
    """Une page d'un PDF du dossier, en image (l'aperçu page par page de _dossier.html) ; `n` compte depuis 1."""
    from .. import apercu
    reg = _reg()
    try:
        f = reg.get(emp)
        d = infos_dossier(reg, f) if f else None
    finally:
        reg.fermer()
    chemin = _document(f, d, nom) if d and "/" not in nom and not nom.startswith(".") and nom.endswith(".pdf") else None
    png = apercu.page_png(chemin, n - 1) if chemin else None
    if not png:
        return HTMLResponse("Page introuvable.", status_code=404)
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.post("/dossier/{emp}/mots-cles")
async def dossier_mots_cles(request: Request, emp: str):
    form = await request.form()
    return await run_in_threadpool(_dossier_mots_cles, request, emp, form)


def _dossier_mots_cles(request, emp: str, form):
    termes = form.getlist("termes")
    reg = _reg()
    try:
        f = reg.get(emp)
        d = infos_dossier(reg, f) if f else None
    finally:
        reg.fermer()
    if not d:
        msg, ok = "Dossier introuvable.", False
    elif not termes:
        msg, ok = "Coche au moins un mot-clé.", False
    else:
        dossier.reviser_en_tache(emp, termes, form.get("precision") or "")
        msg, ok = "CV en révision avec %d mot(s)-clé(s) (une à deux minutes)." % len(termes), True
    return _vers(form.get("retour"), adresse_dossier(emp), msg, ok, "mots-cles")


RETRAVAILLER = "Retravaille tout ce paragraphe : mêmes faits, meilleure formulation pour cette annonce."


@app.post("/dossier/{emp}/commentaire")
def dossier_commentaire(emp: str, piece: str = Form(""), texte: str = Form(""), passage: str = Form(""),
                        retour: str = Form(""), retravailler: str = Form(""), contenu: str = Form(None),
                        contenu_piece: str = Form("")):
    """Un commentaire sur un passage du CV ou de la lettre (ou sur la pièce entière) : il entre dans la file du
    dossier, que l'IA traite un commentaire après l'autre. « Retravailler » un paragraphe de l'éditeur : sans
    consigne, l'IA le reformule. `contenu` : ce que l'éditeur avait de pas encore enregistré, qui l'est d'abord,
    pour que l'IA parte du texte que la personne a sous les yeux."""
    reg = _reg()
    try:
        if retravailler and passage.strip() and not texte.strip():
            texte = RETRAVAILLER
        if contenu is not None and retouches.modifier(reg, emp, contenu_piece or piece, contenu):
            dossier.rendre_plus_tard(emp)
        retouches.commenter(reg, emp, piece, texte, passage)
        retouches.lancer_file(emp)
        msg, ok = ("Paragraphe confié à l'IA : elle le retravaille après les commentaires d'avant." if retravailler
                   else "Commentaire envoyé : l'IA le traite après ceux d'avant."), True
    except retouches.RetoucheImpossible as e:
        msg, ok = "Commentaire impossible : %s." % e, False
    finally:
        reg.fermer()
    return _vers(retour, adresse_dossier(emp), msg, ok, "apercu" if passage.strip() else "retouches")


@app.get("/dossier/{emp}/edition/{piece}")
def dossier_edition(emp: str, piece: str):
    """L'éditeur du CV ou de la lettre : la pièce sur la page de l'aperçu du Word, chaque paragraphe éditable
    (piloté par edition.js depuis l'onglet Dossier)."""
    from .. import apercu
    reg = _reg()
    try:
        f = reg.get(emp)
        d = infos_dossier(reg, f) if f else None
    finally:
        reg.fermer()
    if not d or piece not in retouches.PIECES or not (Path(d["chemin"]) / retouches.PIECES[piece][0]).is_file():
        return HTMLResponse("Document introuvable.", status_code=404)
    chemin = Path(d["chemin"])
    texte = (chemin / retouches.PIECES[piece][0]).read_text(encoding="utf-8")
    docx = next((chemin / n for n in fichiers_dossier(d) if n.endswith(".docx") and piece_du_fichier(n) == piece), None)
    return HTMLResponse(apercu.page_edition(retouches.blocs(piece, texte), docx, f.get("langue") or "fr",
                                            "Modifier %s" % ("le CV" if piece == "cv" else "la lettre")),
                        headers={"Cache-Control": "no-store"})


@app.post("/dossier/{emp}/modification")
def dossier_modification(request: Request, emp: str, piece: str = Form(""), contenu: str = Form(""),
                         retour: str = Form("")):
    """Le CV ou la lettre modifié à la main dans l'éditeur, enregistré au fil de l'écriture (edition.js, en JSON) ;
    le Word, le PDF et les contrôles suivent quelques secondes après."""
    reg = _reg()
    try:
        retouches.modifier(reg, emp, piece, contenu)
        dossier.rendre_plus_tard(emp)
        msg, ok = "Enregistré.", True
    except retouches.RetoucheImpossible as e:
        msg, ok = "Pas enregistré : %s." % e, False
    finally:
        reg.fermer()
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"ok": ok, "message": msg}, status_code=200 if ok else 409)
    return _vers(retour, adresse_dossier(emp, doc=piece if piece in retouches.PIECES else None), msg, ok, "apercu")


@app.post("/dossier/{emp}/commentaire/{ident}/retirer")
def dossier_commentaire_retirer(emp: str, ident: int, retour: str = Form("")):
    """Retire un commentaire de la file, avant que l'IA ne le prenne."""
    reg = _reg()
    try:
        retouches.retirer(reg, emp, ident)
        msg, ok = "Commentaire retiré.", True
    except retouches.RetoucheImpossible as e:
        msg, ok = "Impossible : %s." % e, False
    finally:
        reg.fermer()
    return _vers(retour, adresse_dossier(emp), msg, ok, "retouches")


@app.post("/dossier/{emp}/retouche/{ident}/lu")
def dossier_retouche_lue(emp: str, ident: int):
    """Le résultat d'une retouche a été ouvert : il n'est plus « non lu » (appelé par la page, sans recharger)."""
    reg = _reg()
    try:
        retouches.marquer_lu(reg, emp, ident)
    finally:
        reg.fermer()
    return Response(status_code=204)


@app.get("/dossier/{emp}/retouches/suivi")
def dossier_retouches_suivi(emp: str):
    """Où en est la file des commentaires, lu par la page toutes les quelques secondes tant qu'elle travaille :
    `cle` change dès qu'une retouche change d'état."""
    reg = _reg()
    try:
        rs = retouches.du_dossier(reg, emp)
    finally:
        reg.fermer()
    return {"cle": retouches.cle_suivi(rs), "actives": sum(r["etat"] in ("en_attente", "en_cours") for r in rs)}


@app.post("/dossier/{emp}/retouche/{ident}")
def dossier_retouche_decider(emp: str, ident: int, decision: str = Form(""), retenir: str = Form(""),
                             lecon: str = Form(None), retour: str = Form("")):
    """Garder la retouche ou revenir à la version d'avant ; retenir sa préférence pour les prochains dossiers."""
    reg = _reg()
    try:
        r = retouches.lire(reg, ident)
        if not r or r["empreinte"] != emp or decision not in ("garder", "annuler"):
            raise retouches.RetoucheImpossible("retouche introuvable")
        fin = retouches.decider(reg, ident, decision == "garder", retenir == "1", lecon)
        msg = ("Retouche gardée." if fin == "gardee" else "Version d'avant rétablie.") + (
            " Préférence retenue pour tes prochains dossiers." if retenir == "1" and (lecon or r["lecon"]) else "")
        ok = True
    except retouches.RetoucheImpossible as e:
        msg, ok = "Impossible : %s." % e, False
    except Exception as e:                        # rendu Word ou PDF impossible : le dossier reste lisible
        msg, ok = "Impossible : %s." % str(e)[:200], False
    finally:
        reg.fermer()
    return _vers(retour, adresse_dossier(emp), msg, ok, "retouches")


@app.post("/annonce/{emp}/preremplir")
def annonce_preremplir(request: Request, emp: str, cible: str = Form("employeur"), retour: str = Form("/")):
    from .. import preremplissage
    retour = retour_sur(retour)
    en_json = "application/json" in request.headers.get("accept", "")
    reg = _reg()
    try:
        if cible == "jobroom":
            preremplissage.jobroom(reg, emp)          # vérifications avant d'ouvrir quoi que ce soit
        else:
            preremplissage.employeur(reg, emp)
        preremplissage.lancer_en_arriere_plan(emp, cible == "jobroom")
        if cible == "jobroom" and not en_json:
            return _vers("/navigateur?site=jobroom", "/", "Job-Room s'ouvre ci-dessous : connecte-toi, la saisie de la "
                         "preuve suit.", True)
        msg, ok = ("Pré-remplissage de %s ouvert dans « Navigateur » (menu de l'application) : relis, puis %s toi-même." % (
            "Job-Room" if cible == "jobroom" else "le formulaire",
            "sauvegarde" if cible == "jobroom" else "envoie")), True
    except preremplissage.PreremplissageImpossible as e:
        msg, ok = "Pré-remplissage impossible : %s" % e, False
    finally:
        reg.fermer()
    if en_json:
        return JSONResponse({"ok": ok, "msg": msg})
    base, _, ancre = retour.partition("#")
    return RedirectResponse("%s%smsg=%s&ok=%d%s" % (base, "&" if "?" in base else "?", quote(msg), int(ok),
                                                     "#" + ancre if ancre else ""), status_code=303)


@app.post("/annonce/{emp}/claude")
def annonce_claude(request: Request, emp: str, type_: str = Form("formulaire", alias="type"),
                   retour: str = Form("/"), ne_plus_afficher: str = Form("")):
    from .. import agent_claude
    retour = retour_sur(retour)
    en_json = "application/json" in request.headers.get("accept", "")
    if ne_plus_afficher == "1":
        profil_mod.masquer_avertissement_postulation_ia()
    reg = _reg()
    try:
        agent_claude.lancer(reg, type_, emp if type_ == "formulaire" else None)
        nom = nom_ia()
        msg, ok = ("%s remplit le formulaire en arrière-plan : tu recevras une notification dès que tu pourras vérifier et envoyer." % nom
                   if type_ == "formulaire" else "%s saisit les preuves Job-Room dans ton Chrome." % nom), True
    except agent_claude.LancementImpossible as e:
        msg, ok = "%s n'a pas pu démarrer : %s" % (nom_ia(), e), False
    finally:
        reg.fermer()
    if en_json:
        return JSONResponse({"ok": ok, "msg": msg})
    base, _, ancre = retour.partition("#")
    return RedirectResponse("%s%smsg=%s&ok=%d%s" % (base, "&" if "?" in base else "?", quote(msg), int(ok),
                                                     "#" + ancre if ancre else ""), status_code=303)


@app.post("/annonce/{emp}/reprendre")
def annonce_reprendre(emp: str, retour: str = Form("/"), note: str = Form("")):
    from .. import agent_claude
    reg = _reg()
    try:
        if not reg.get(emp):
            return HTMLResponse("Annonce introuvable.", status_code=404)
        agent_claude.reprendre(reg, emp, note=note)
        msg, ok = "Action confirmée : la postulation reprend en arrière-plan.", True
    except agent_claude.LancementImpossible as e:
        msg, ok = "Reprise impossible : %s" % e, False
    finally:
        reg.fermer()
    return _vers(retour, "/postuler/%s" % emp, msg, ok)


@app.post("/annonce/{emp}/invalider")
def annonce_invalider(emp: str, retour: str = Form("/?ensuite=1"), motif: str = Form("")):
    from .. import agent_claude
    reg = _reg()
    try:
        if not reg.get(emp):
            return HTMLResponse("Annonce introuvable.", status_code=404)
        agent_claude.invalider(reg, emp, motif=motif)
    finally:
        reg.fermer()
    return _vers(retour, "/?ensuite=1", "Postulation marquée non validée.", True)


@app.get("/tache/{tache}/etat")
def tache_etat(tache: int):
    """Avancement d'une session de l'IA, lu par la page tant que le bouton est bloqué."""
    from .. import agent_claude
    reg = _reg()
    try:
        try:
            agent_claude.relever(reg)
        except Exception:
            pass
        t = agent_claude.vue(agent_claude.lire(reg, tache))
    finally:
        reg.fermer()
    if not t:
        return JSONResponse({"etat": None}, status_code=404)
    return {"etat": t["etat"], "libelle": t["libelle"], "active": t["active"]}


@app.post("/dossier/{emp}/refaire")
def dossier_refaire(emp: str, retour: str = Form(""), langue: str | None = Form(None)):
    """Refait le dossier ; `langue` (liste « Langue » du bandeau) le refait dans la langue choisie : CV, lettre et
    fiche d'envoi. La langue de l'annonce efface le choix."""
    reg = _reg()
    try:
        suite = ""
        if langue is not None:
            try:
                l = dossier.choisir_langue(reg, emp, langue)
            except ValueError as e:
                return _vers(retour, adresse_dossier(emp), "Langue refusée : %s." % e, False)
            if l in dossier.LANGUES_DOSSIER:
                suite = " en %s" % dossier.LANGUES_DOSSIER[l]
        dossier.produire_en_tache(emp, reg)
        msg, ok = ("Dossier%s en file d'attente : il se prépare dès que l'IA est prête (notification à la fin)."
                   % suite), True
    except evaluation.EvaluationImpossible as e:
        msg, ok = "Dossier impossible : %s" % e, False
    finally:
        reg.fermer()
    return _vers(retour, adresse_dossier(emp), msg, ok)


@app.get("/dossier/{emp}/etat")
def dossier_etat(emp: str):
    """Avancement du dossier, lu par la page toutes les quelques secondes pendant la préparation."""
    reg = _reg()
    try:
        d = dossier.etat(reg, emp)
    finally:
        reg.fermer()
    if not d:
        return JSONResponse({"etat": None}, status_code=404)
    return {"etat": d["etat"], "etape": d.get("etape"), "libelle": dossier.libelle(d)}


# --- Anciennes adresses (avant le rangement de la navigation) ---------------------
# Signets, notifications et liens déjà envoyés : la page suit, la recherche aussi.

def _deplacee(nouvelle):
    def rediriger(request: Request):
        q = request.url.query
        return RedirectResponse(nouvelle + ("?" + q if q else ""), status_code=301)
    return rediriger


app.get("/pipeline")(_deplacee("/candidatures"))
app.get("/registre")(_deplacee("/offres"))


@app.get("/candidatures", response_class=HTMLResponse)
def pipeline(request: Request, q: str = "", statut: str = "", tri: str = ""):
    """Les candidatures par section (en cours, à classer, sans réponse, refus). Une recherche ou un statut
    choisi les remplace par une seule liste, refus compris ; l'ordre (`tri`) vaut pour la liste des en cours
    comme pour les résultats."""
    q = q.strip()[:200]
    statut = statut if statut in suivi.STATUTS_SUIVI else ""
    tri = tri if tri in suivi.TRIS else ""
    reg = _reg()
    try:
        par_statut = suivi.compter(reg)
        commun = dict(q=q, statut=statut, tri=tri, par_statut=par_statut, total=sum(par_statut.values()),
                      TRIS=suivi.TRIS, STATUTS_SUIVI=suivi.STATUTS_SUIVI)
        fiches = suivi.chercher(reg, q, statut, tri or "echeance") if q or statut else suivi.trier(
            reg.liste(PIPELINE), tri or "echeance")
        dossiers = {f["empreinte"]: infos_dossier(reg, f) for f in fiches if f["statut"] in PIPELINE}
        for f in fiches:
            if f["statut"] == "entretien":
                emp = f["empreinte"]
                fiche = entretiens.lire(emp)
                f["_preparation"] = bool(fiche or suivi.preparation(f, entretiens.liste(reg, emp)))
        if q or statut:
            return page(request, "pipeline.html", resultats=fiches, dossiers=dossiers, **commun)
        refus = reg.liste(["refus"], ordre="reponse_le DESC, entreprise")
        return page(request, "pipeline.html", en_cours=fiches, refus=refus, resultats=None,
                    sans_reponse=followups.sans_reponse(reg), dossiers=dossiers,
                    a_classer=followups.relances(reg)["a_classer"], **commun)
    finally:
        reg.fermer()


@app.get("/statistiques", response_class=HTMLResponse)
def statistiques_page(request: Request):
    """Les chiffres des candidatures envoyées ; avant SEUIL envois, ce qu'il manque pour les voir."""
    reg = _reg()
    try:
        return page(request, "statistiques.html", etat=stats_mod.etat(reg), s=stats_mod.calculer(reg))
    finally:
        reg.fermer()


@app.get("/offres", response_class=HTMLResponse)
def registre(request: Request, statut: str = "", q: str = "", source: str = ""):
    reg = _reg()
    try:
        # Par défaut, les annonces écartées (non, doublons, expirées) restent hors de la vue : le filtre
        # « Statut » les montre. Une recherche les inclut, pour retrouver n'importe quelle annonce.
        if statut in STATUTS:
            fiches = reg.liste([statut])
        elif statut == "tous" or q:
            fiches = reg.liste(None)
        else:
            fiches = reg.liste([s for s in STATUTS if s not in ECARTEES])
        if q:
            from ..prefilter import plier
            from ..pays import CANTONS
            from ..sources.base import cantons_lieu
            n = plier(q.strip())

            def correspond(f):
                if any(n in plier(f.get(k)) for k in ("entreprise", "titre", "lieu")):
                    return True
                codes = cantons_lieu(f.get("lieu")) + [f.get("canton")]
                return any(c and (n == plier(c) or n == plier(CANTONS.get(c))) for c in codes)

            fiches = [f for f in fiches if correspond(f)]
        if source:
            fiches = [f for f in fiches if source in (f.get("sources") or [])]
        stats = reg.stats()
        return page(request, "registre.html", fiches=fiches[:400], total=len(fiches),
                    statut=statut, q=q, source=source, stats=stats, cantons=profil_mod.lieux_cantons(),
                    ecartees=sum(stats["par_statut"].get(s, 0) for s in ECARTEES))
    finally:
        reg.fermer()


@app.get("/offres/ajouter", response_class=HTMLResponse)
def offres_ajouter(request: Request):
    return page(request, "ajout.html", saisi={}, manque="")


@app.post("/offres/ajouter", response_class=HTMLResponse)
def offres_ajouter_enregistrer(request: Request, url: str = Form(""), texte: str = Form(""), entreprise: str = Form(""),
                               titre: str = Form(""), lieu: str = Form(""), evaluer: str = Form("")):
    """Une annonce trouvée ailleurs : ingérée sans doublon, notée en arrière-plan, à trancher."""
    saisi = {"url": url, "texte": texte, "entreprise": entreprise, "titre": titre, "lieu": lieu,
             "evaluer": evaluer or "0"}
    reg = _reg()
    try:
        r = ajout.ajouter(reg, url, texte, entreprise, titre, lieu)
        msg = r["message"]
        if evaluer and ajout.a_evaluer(reg, r["empreinte"]):
            ajout.evaluer_en_tache(r["empreinte"])
            msg += " Évaluation en cours (une à deux minutes)."
    except ajout.AjoutRefuse as e:
        return page(request, "ajout.html", saisi=saisi, manque=e.manque, msg="Refusé : %s." % e, ok=False)
    finally:
        reg.fermer()
    return RedirectResponse("/annonce/%s?msg=%s&ok=1#evaluation" % (r["empreinte"], quote(msg)), status_code=303)


@app.get("/offres/spontanee", response_class=HTMLResponse)
def offres_spontanee(request: Request):
    return page(request, "spontanee.html", saisi={})


@app.post("/offres/spontanee", response_class=HTMLResponse)
def offres_spontanee_enregistrer(request: Request, entreprise: str = Form(""), poste: str = Form(""),
                                 lieu: str = Form(""), site: str = Form(""), contact: str = Form(""),
                                 envoi: str = Form(""), pourquoi: str = Form(""), langue: str = Form("fr")):
    """Une candidature spontanée : un employeur sans annonce, retenu d'office ; le dossier démarre tout de suite."""
    saisi = {"entreprise": entreprise, "poste": poste, "lieu": lieu, "site": site, "contact": contact,
             "envoi": envoi, "pourquoi": pourquoi, "langue": langue}
    p = profil_mod.charger()
    refus = None
    if not profil_mod.peut_trancher(p):
        refus = "renseigne d'abord ton parcours et ce qui compte pour toi"
    elif profil_mod.progressif(p) and not profil_mod.fonctions(p, ia_connectee())["postuler"]:
        manque = profil_mod.fonctions(p, ia_connectee())["manque"]["postuler"]
        refus = "pour postuler, il reste : %s" % ", ".join(l[:1].lower() + l[1:] for _, l, _ in manque)
    if refus:
        return page(request, "spontanee.html", saisi=saisi, msg="Refusé : %s." % refus, ok=False)
    reg = _reg()
    try:
        r = spontanee.ajouter(reg, entreprise, poste, lieu, site, contact, envoi, pourquoi, langue)
        msg = r["message"]
        if r["nouvelle"] and not r.get("refus"):
            try:
                dossier.produire_en_tache(r["empreinte"], reg)
                msg += " Dossier en file d'attente : il se prépare dès que l'IA est prête (notification à la fin)."
            except evaluation.EvaluationImpossible as e:
                msg += " Dossier impossible : %s." % e
    except spontanee.SpontaneeRefusee as e:
        return page(request, "spontanee.html", saisi=saisi, msg="Refusé : %s." % e, ok=False)
    finally:
        reg.fermer()
    return RedirectResponse("/annonce/%s?msg=%s&ok=%d" % (r["empreinte"], quote(msg), int(not r.get("refus"))),
                            status_code=303)


def _sources_lignes(reg):
    """Les sources du répertoire, puis celles vues seulement dans le registre, avec l'état de leur route
    et ce qu'elles ont donné (une annonce vue par deux sources compte pour les deux)."""
    repertoire = repertoire_mod.lister(reg)
    etats = {r["id"]: dict(r) for r in reg.cx.execute("SELECT * FROM sources")}
    compte = {}
    for srcs, st in reg.cx.execute("SELECT sources, statut FROM annonces"):
        for s in json.loads(srcs or "[]"):
            c = compte.setdefault(s, {"vues": 0, "ab": 0, "go": 0, "envoyees": 0,
                                      "entretiens": 0, "refus": 0})
            c["vues"] += 1
            c["ab"] += st in ("A", "B")
            c["go"] += st in ("retenue", "candidature", "entretien", "offre", "refus")
            c["envoyees"] += st in ENVOYEES
            c["entretiens"] += st in ("entretien", "offre")
            c["refus"] += st == "refus"
    lignes = [{"id": sid, **(repertoire.get(sid) or {"nom": sid, "acces": "non répertoriée"}),
               "etat": etats.get(sid), "n": compte.get(sid, {})}
              for sid in list(repertoire) + [s for s in compte if s not in repertoire]]
    for s in lignes:
        s["statut"] = _statut_source(s)
    return lignes


def _statut_source(s):
    """(classe de .puce, libellé) : l'état d'une source, selon la convention des réglages — en service,
    éteinte par choix ou hors passage (neutre), à faire (nouvelle), bloquée (retard)."""
    from ..sources import examen
    etat = s.get("etat") or {}
    if s["id"] in examen.EN_COURS:
        return "nouvelle", "examen en cours"
    if s.get("actif") is False:
        return "", "désactivée"
    if etat.get("etat") == "à configurer":
        return "nouvelle", "à configurer"
    if s["acces"] == "automatique":
        if not etat:
            return "", "pas encore interrogée"
        return ("B", "en service") if etat.get("dernier_test_ok") else ("retard", etat.get("etat") or "en panne")
    if s["acces"] == "à brancher":
        return "nouvelle", "à brancher"
    if s["acces"] == "interdit à la plateforme":
        return "", "interdite"
    return "", "hors passage"


@app.get("/sources", response_class=HTMLResponse)
def sources(request: Request, essai=None):
    """La liste des sources, une ligne chacune ; le détail et les réglages d'une source ont leur page."""
    from ..sources import examen
    reg = _reg()
    try:
        return page(request, "sources.html", lignes=_sources_lignes(reg), essai=essai,
                    examens_en_cours=examen.EN_COURS)
    finally:
        reg.fermer()


@app.get("/sources/{sid}", response_class=HTMLResponse)
def source_detail(request: Request, sid: str):
    """Une source : accès, état de la route, ce qu'elle a donné, examen par l'IA, et ses actions."""
    from ..sources import examen
    reg = _reg()
    try:
        s = next((l for l in _sources_lignes(reg) if l["id"] == sid), None)
        if s is None:
            return _retour("/sources", "Source inconnue.", False)
        from .. import connecteurs
        return page(request, "source.html", s=s, ex=examen.lire_tous(reg).get(sid),
                    apify=_apify(request) if sid == "linkedin" else None,
                    connecteur=connecteurs.CATALOGUE.get(sid) if s.get("connecteur") else None,
                    moteur=etat_ia("claude") if s.get("connecteur") else None,
                    en_cours=sid in examen.EN_COURS, retour_cadre={"href": "/sources", "nom": "Sources"})
    finally:
        reg.fermer()


@app.post("/sources/essayer", response_class=HTMLResponse)
def sources_essayer(request: Request, url: str = Form(""), entreprise: str = Form("")):
    """Interroge la page collée, sans rien enregistrer : ce qu'elle donnerait chaque matin."""
    from ..sources.ajoutees import essayer
    from ..sources.base import Client
    url, entreprise = url.strip(), entreprise.strip()
    if not url.startswith(("http://", "https://")) or not entreprise:
        return _retour("/sources", "Il faut l'adresse de la page (https://…) et le nom de l'employeur.", False)
    return sources(request, essai=essayer(Client(pause=0.3), url, entreprise))


@app.post("/sources/brancher")
def sources_brancher(url: str = Form(""), entreprise: str = Form(""), rendu: str = Form("")):
    from ..sources import ajoutees
    from ..sources.logiciels import reconnaitre
    reg = _reg()
    try:
        if not url.strip().startswith(("http://", "https://")):
            raise ValueError("adresse illisible")
        conn = reconnaitre(url)
        if conn["type"] == "page-ia" and rendu == "1":
            conn["rendu"] = True                     # liste construite en JavaScript (constaté à l'essai)
        sid = ajoutees.brancher(reg, entreprise, url.strip(), conn)
        return _retour("/sources/%s" % sid, "Page carrière de %s branchée : interrogée dès le prochain passage."
                       % entreprise.strip(), True)
    except (repertoire_mod.SourceRefusee, ValueError, KeyError) as e:
        return _retour("/sources", "Refusé : %s" % e, False)
    finally:
        reg.fermer()


def _apify(request):
    """La page de LinkedIn : le jeton Apify (trousseau du Mac) et ce que le compte Apify permet,
    lu à l'ouverture de la page (lecture seule, gratuite) : offre, crédit du mois, coût des
    dernières recherches, et le plafond par recherche que l'application propose d'après eux."""
    from ..sources import linkedin
    from ..sources.base import Client, RouteCassee
    r = reglages().get("linkedin") or {}
    e = {"cle": cles.etat("apify"), "depuis_le_mac": depuis_le_mac(request), "actif": bool(r.get("actif")),
         "plafond": float(r.get("plafond_usd_par_run", 1.0)),
         "requetes": list(criteres()["sourcing"].get("linkedin_requetes") or []), "compte": None, "conseil": None,
         "erreur": None}
    if e["cle"]["presente"]:
        client = Client(pause=0, timeout=10)
        try:
            e["compte"] = linkedin.compte(client, r.get("acteur") or "crawlworks~linkedin-jobs-scraper")
            e["conseil"] = linkedin.conseil(e["compte"], len(e["requetes"]), e["plafond"])
        except (RouteCassee, OSError) as ex:
            e["erreur"] = str(ex)[:200]
        finally:
            client.fermer()
    return e


def _source_linkedin(action, plafond):
    """LinkedIn depuis sa page : l'activer (jeton Apify exigé), la désactiver, poser le plafond par recherche."""
    if action == "plafond":
        try:
            profil_mod.regler_linkedin(plafond_usd=float((plafond or "").replace(",", ".")))
        except (ValueError, profil_mod.ProfilInvalide) as e:
            return _retour("/sources/linkedin#compte-apify", "Refusé : %s." % str(e).rstrip("."), False)
        return _retour("/sources/linkedin#compte-apify", "Plafond par recherche : %s $." % plafond, True)
    if action not in ("activer", "desactiver"):
        return HTMLResponse("Action inconnue.", status_code=404)
    if action == "activer" and not cles.etat("apify")["presente"]:
        return _retour("/sources/linkedin#jeton", "Ajoute d'abord ton jeton Apify.", False)
    profil_mod.regler_linkedin(actif=action == "activer")
    return _retour("/sources/linkedin", "LinkedIn %s." % ("activé : interrogé à chaque passage" if action == "activer"
                                                       else "désactivé"), True)


@app.post("/sources/{sid}/{action}")
def sources_activer(sid: str, action: str, plafond: str = Form("")):
    from .. import connecteurs
    from ..sources import ajoutees
    if sid == "linkedin":
        return _source_linkedin(action, plafond)
    if sid in connecteurs.CATALOGUE and connecteurs.CATALOGUE[sid]["role"] == "source":
        return _source_connecteur(sid, action)
    if action not in ("activer", "desactiver"):
        return HTMLResponse("Action inconnue.", status_code=404)
    reg = _reg()
    try:
        ajoutees.activer(reg, sid, action == "activer")
        return _retour("/sources/%s" % sid, "Source %s." % ("réactivée" if action == "activer" else "désactivée"), True)
    except repertoire_mod.SourceRefusee as e:
        return _retour("/sources", "Refusé : %s" % e, False)
    finally:
        reg.fermer()


def _source_connecteur(sid, action):
    """Une source lue par un connecteur du compte Claude (Indeed) : l'activer, la désactiver ou
    tester le connecteur, depuis sa page de source. Un test réussi lève l'état « à configurer »."""
    from .. import connecteurs
    if action not in ("activer", "desactiver", "tester"):
        return HTMLResponse("Action inconnue.", status_code=404)
    nom = connecteurs.CATALOGUE[sid]["nom"]
    if action == "tester":
        ok, msg = connecteurs.tester(sid)
        reg = _reg()
        try:
            connecteurs.noter_test(reg, sid, ok)
        finally:
            reg.fermer()
        return _retour("/sources/%s" % sid, "%s : %s" % (nom, msg), bool(ok))
    connecteurs.activer(sid, action == "activer")
    return _retour("/sources/%s" % sid, "%s %s." % (nom, "activé : interrogé à chaque passage" if action == "activer"
                                                    else "désactivé"), True)


def _retour(url, msg, ok):
    url, _, ancre = url.partition("#")
    return RedirectResponse("%s?msg=%s&ok=%d%s" % (url, quote(msg), int(ok), "#" + ancre if ancre else ""),
                            status_code=303)


@app.post("/sources/ajouter")
def sources_ajouter(nom: str = Form(""), url: str = Form(""), nature: str = Form(""),
                    acces: str = Form("en session"), remarques: str = Form(""), examiner: str = Form("")):
    reg = _reg()
    try:
        sid = repertoire_mod.ajouter(reg, nom, url, nature, acces, remarques)
        if examiner:
            from ..sources import examen
            examen.examiner_en_tache(sid)
            return _retour("/sources/%s" % sid, "Source ajoutée : %s. L'IA examine ses conditions." % nom.strip(), True)
        return _retour("/sources/%s" % sid, "Source ajoutée : %s" % nom.strip(), True)
    except repertoire_mod.SourceRefusee as e:
        return _retour("/sources", "Refusé : %s" % e, False)
    finally:
        reg.fermer()


@app.post("/sources/examiner")
def sources_examiner(id: str = Form("")):
    """L'IA examine la source : conditions générales, API publique, serveur MCP (en arrière-plan)."""
    from ..sources import examen
    reg = _reg()
    try:
        source = repertoire_mod.lister(reg).get(id)
    finally:
        reg.fermer()
    if not source:
        return _retour("/sources", "Source inconnue.", False)
    examen.examiner_en_tache(id)
    return _retour("/sources/%s" % id, "L'IA examine %s : le résultat s'affichera ici." % source["nom"], True)


@app.post("/sources/appliquer")
def sources_appliquer(id: str = Form(""), acces: str = Form("")):
    """Note l'accès que l'examen conseille, pour une source ajoutée à la main."""
    reg = _reg()
    try:
        repertoire_mod.changer_acces(reg, id, acces)
        return _retour("/sources/%s" % id, "Accès noté : « %s »." % acces, True)
    except repertoire_mod.SourceRefusee as e:
        return _retour("/sources", "Refusé : %s" % e, False)
    finally:
        reg.fermer()


@app.post("/sources/retirer")
def sources_retirer(id: str = Form("")):
    reg = _reg()
    try:
        repertoire_mod.retirer(reg, id)
        return _retour("/sources", "Source retirée du répertoire.", True)
    except repertoire_mod.SourceRefusee as e:
        return _retour("/sources", "Refusé : %s" % e, False)
    finally:
        reg.fermer()


def _adresse_ecran_vm(request):
    from .. import vm
    from ..travailleur import client as travailleur
    if not depuis_le_mac(request):           # le mot de passe de l'écran ne sort pas du Mac
        return None, "L'écran de la machine virtuelle ne s'ouvre que %s." % hote.libelle("sur")
    try:
        if travailleur.distant():            # la copie en mémoire, sans attendre `limactl`
            etat_vm = etat_distant.lire()["vm"]
            if "erreur" in etat_vm:
                raise vm.VMImpossible(etat_vm["erreur"])
        else:
            etat_vm = {"statut": (vm.instance() or {}).get("status")}
        if etat_vm.get("statut") == "Running":
            return vm.adresse_ecran(), None
    except Exception as e:
        return None, "Machine virtuelle injoignable : %s" % e
    return None, None


@app.get("/navigateur", response_class=HTMLResponse)
def navigateur_vm(request: Request, compte: int = 0, site: str = ""):
    """L'écran de la machine virtuelle (noVNC), où tourne le Chrome des sessions. `site=jobroom` : la saisie
    des preuves y attend la connexion de la personne à Job-Room, et la page suit son avancement."""
    from .. import agent_claude
    adresse, erreur = _adresse_ecran_vm(request)
    c, tache = None, None
    if compte or site == "jobroom":
        reg = _reg()
        try:
            if compte:
                c = comptes.lire(reg, compte)
            else:
                tache = agent_claude.vue(agent_claude.derniere(reg, "pre-jobroom"))
        finally:
            reg.fermer()
    return page(request, "navigateur.html", adresse=adresse, erreur=erreur, compte=c,
                site="jobroom" if site == "jobroom" else "", tache_jobroom=tache)


# --- Preuves Job-Room : réglage, connexion dans « Navigateur », saisie ---------------------------


@app.get("/jobroom", response_class=HTMLResponse)
def jobroom_page(request: Request):
    """Réglages › Job-Room : l'option, la dernière connexion constatée, les preuves à saisir et la saisie."""
    from .. import agent_claude
    reg = _reg()
    try:
        try:
            agent_claude.relever(reg)                    # la saisie en arrière-plan a pu finir
        except Exception:
            pass
        a_saisir = followups.jobroom(reg)["a_saisir"] if profil_mod.option("jobroom") else []
        a_controler = followups.jobroom_a_controler(reg)
        tache = agent_claude.vue(agent_claude.derniere(reg, "pre-jobroom"))
        connecte_le = reg.meta(agent_claude.META_JOBROOM_CONNECTE)
    finally:
        reg.fermer()
    return page(request, "jobroom.html", actif=profil_mod.option("jobroom"), a_saisir=a_saisir,
                tache_jobroom=tache, connecte_le=connecte_le, a_controler=a_controler,
                objectif=profil_mod.option(profil_mod.OPTION_OBJECTIFS))


@app.post("/jobroom/option")
def jobroom_option(actif: str = Form("")):
    try:
        profil_mod.poser_option("jobroom", actif == "1")
    except profil_mod.ProfilInvalide as e:
        return _retour("/jobroom", "Impossible d'activer : %s." % e, False)
    return _retour("/jobroom", "Preuves Job-Room activées : à chaque candidature marquée envoyée, Job-Room s'ouvre "
                   "dans le navigateur intégré." if actif == "1" else "Preuves Job-Room désactivées.", True)


@app.post("/jobroom/controle")
def jobroom_controle(empreinte: str = Form("")):
    """La personne a comparé la ligne de Job-Room avec le détail de l'application."""
    from .. import preremplissage
    reg = _reg()
    try:
        f = preremplissage.preuve_controlee(reg, reg.resoudre(empreinte) or empreinte) if empreinte else None
    finally:
        reg.fermer()
    if not f:
        return _retour("/jobroom", "Cette preuve n'attend pas de contrôle.", False)
    return _retour("/jobroom#controle", "Preuve contrôlée : %s." % f["entreprise"], True)


@app.post("/jobroom/saisir")
def jobroom_saisir(request: Request, empreinte: str = Form(""), retour: str = Form("/jobroom")):
    """Ouvre Job-Room dans le Chrome de la machine virtuelle et mène à « Navigateur » : la personne s'y
    connecte, puis l'application saisit les preuves en attente (ou la seule preuve `empreinte`)."""
    from .. import preremplissage
    try:
        preremplissage.lancer_jobroom(empreinte or None)
    except preremplissage.PreremplissageImpossible as e:
        return _vers(retour, "/jobroom", "Saisie Job-Room impossible : %s" % e, False)
    return _vers("/navigateur?site=jobroom", "/", "Job-Room s'ouvre ci-dessous sur sa page de connexion : connecte-toi, "
                 "la saisie continue ensuite en arrière-plan et un message t'avertit à la fin.", True)


@app.get("/postuler/{emp}", response_class=HTMLResponse)
def postuler_page(request: Request, emp: str):
    """Vue pleine largeur dans l'application pour vérifier le formulaire rempli par l'IA et cliquer soi-même sur Envoyer."""
    from .. import agent_claude
    reg = _reg()
    try:
        try:
            agent_claude.relever(reg)
        except Exception:
            pass
        plein = reg.resoudre(emp) or emp
        f = reg.get(plein)
        if not f:
            return HTMLResponse("Annonce introuvable.", status_code=404)
        dos = infos_dossier(reg, f)
        tache_post = agent_claude.vue(agent_claude.derniere_postulation(reg, plein))
        st_post = agent_claude.statut_postulation(f, dos, tache_post)
        lien_off = f.get("url_postuler") or f.get("url") or ""
        compte_portail = comptes.chercher(reg, lien_off) if lien_off else None
        canal_propose = preremplissage.canal_depuis(lien_off) if lien_off else ""
    finally:
        reg.fermer()
    adresse, erreur = _adresse_ecran_vm(request)
    return page(
        request, "postuler.html", f=f, tache_postulation=tache_post, statut_postulation=st_post,
        compte_portail=compte_portail, canal_propose=canal_propose, depuis_mac=depuis_le_mac(request),
        avertissement_ia=profil_mod.avertissement_postulation_ia_a_afficher(),
        adresse=adresse, erreur=erreur,
    )


@app.get("/api/etat")
def api_etat():
    """Ce que l'application Mac montre dans la barre des menus : passage, IA, machine virtuelle. La
    clé « claude » garde son nom (l'application Mac la lit) : c'est l'état du moteur choisi."""
    from ..travailleur import client as travailleur
    distant = travailleur.distant()
    reg = _reg()
    try:
        if distant:
            from .. import agent_claude
            try:
                agent_claude.relever(reg)        # ce que les sessions de la VM ont noté depuis la dernière fois
            except Exception:
                pass
        p = etat_passage(reg)
        a_trancher = reg.cx.execute(
            "SELECT COUNT(*) FROM annonces WHERE statut IN ('A', 'B', 'nouvelle')").fetchone()[0] \
            if profil_mod.peut_trancher() else None     # tri fermé : la barre des menus n'en parle pas
    finally:
        reg.fermer()
    etat_vm, etats_vm = None, None
    if distant:
        e = etat_distant.lire()                   # la copie en mémoire : la barre des menus n'attend pas la VM
        etat_vm = e["vm"]
        tr = e["travailleur"]
        if isinstance(tr, dict) and "erreur" not in tr:
            etats_vm = dict(tr.get("moteurs") or {})
            etats_vm.setdefault("claude", tr.get("moteur") or {})
        elif "erreur" not in etat_vm and etat_vm.get("statut") != "Running":
            msg = "machine virtuelle arrêtée" if etat_vm.get("existe") else "machine virtuelle absente"
            etats_vm = {f["id"]: {"installe": False, "connecte": False, "abonnement": None, "message": msg}
                        for f in moteur_mod.FOURNISSEURS}
    c = etat_ia(etats_vm=etats_vm)
    return {"passage": {"niveau": p["niveau"], "texte": p["texte"]}, "a_trancher": a_trancher,
            "claude": {"connecte": bool(c.get("connecte")), "message": c.get("message", ""),
                       "id": moteur_mod.fournisseur_actif(), "nom": nom_ia()},
            "mode": "distant" if distant else "local", "vm": etat_vm, "donnees": str(DATA),
            # pour que l'application Mac reconnaisse un serveur périmé (autre processus, autre copie du code)
            "pid": os.getpid(), "racine": str(Path(jobsearch.__file__).resolve().parent)}


@app.get("/connecteurs", response_class=HTMLResponse)
def connecteurs_page(request: Request):
    from .. import connecteurs, icloud
    from ..travailleur import client as travailleur
    a_faire = _a_configurer()
    mac = depuis_le_mac(request)
    # Gmail et Indeed : connecteurs du compte Claude
    return page(request, "connecteurs.html", connecteurs=connecteurs.liste(), roles=connecteurs.ROLES,
                moteur=etat_ia("claude"), distant=travailleur.distant(), a_configurer=a_faire,
                etats={c["id"]: c for c in a_faire}, comptes_mail=profil_mod.comptes_courrier(),
                icloud=icloud.etat(avec_coffre=mac), depuis_le_mac=mac)


@app.post("/connecteurs/icloud/ajouter")
def connecteurs_icloud_ajouter(request: Request, adresse: str = Form(""), mot_de_passe: str = Form("")):
    """La boîte iCloud : essayée chez Apple, puis rangée (mot de passe au coffre, adresse au profil) et activée.
    Seulement depuis l'ordinateur : depuis le téléphone, le mot de passe traverserait le réseau local en clair."""
    from .. import connecteurs, icloud
    if not depuis_le_mac(request):
        return _retour("/connecteurs#icloud", "Le mot de passe pour app se saisit %s uniquement." % hote.libelle("sur"), False)
    try:
        msg = icloud.enregistrer(adresse, mot_de_passe)
    except icloud.IcloudImpossible as e:
        return _retour("/connecteurs#icloud", "iCloud Mail : %s." % e, False)
    connecteurs.activer("icloud", True)
    reg = _reg()
    try:
        connecteurs.noter_test(reg, "icloud", True)
    finally:
        reg.fermer()
    return _retour("/connecteurs#icloud", "iCloud Mail : %s." % msg, True)


@app.post("/connecteurs/icloud/retirer")
def connecteurs_icloud_retirer(request: Request):
    from .. import connecteurs, icloud
    if not depuis_le_mac(request):
        return _retour("/connecteurs#icloud", "La boîte iCloud se retire %s uniquement." % hote.libelle("sur"), False)
    msg = icloud.retirer()
    connecteurs.activer("icloud", False)
    return _retour("/connecteurs#icloud", "iCloud Mail : %s." % msg, True)


@app.post("/connecteurs/outlook/comptes")
async def connecteurs_comptes_mail(request: Request):
    form = await request.form()
    return await run_in_threadpool(_connecteurs_comptes_mail, request, form)


def _connecteurs_comptes_mail(request, form):
    """Les comptes d'Outlook où chercher les réponses des employeurs."""
    comptes = profil_mod.poser_comptes_courrier("\n".join(form.getlist("comptes")))
    msg = "Outlook : %s." % ("comptes enregistrés" if comptes else "aucun compte choisi")
    return RedirectResponse("/connecteurs?msg=%s&ok=1#outlook" % quote(msg), status_code=303)


_ETAT_IA = {"t": 0.0, "v": None}


def oublier_etat_ia():
    """Un moteur vient d'être connecté ou déconnecté : la page suivante relit son état."""
    _ETAT_IA["v"] = None
    etat_distant.oublier()


def ia_connectee():
    """Pour l'interface (fonctions débloquées) : l'état du moteur d'IA, relu au plus toutes les 15 s."""
    import time
    if _ETAT_IA["v"] is None or time.monotonic() - _ETAT_IA["t"] > 15:
        _ETAT_IA.update(t=time.monotonic(), v=bool(etat_ia().get("connecte")))
    return _ETAT_IA["v"]


def _etats_vm():
    """{fournisseur: état} tel que le travailleur de la VM le voit (copie en mémoire, `etat_distant`) ;
    une erreur pour tous s'il ne répond pas."""
    e = etat_distant.lire()["travailleur"]
    if "erreur" in e:
        return {f["id"]: {"installe": False, "connecte": False, "abonnement": None, "message": e["erreur"]}
                for f in moteur_mod.FOURNISSEURS}
    out = dict(e.get("moteurs") or {})
    out.setdefault("claude", e.get("moteur") or {})
    return out


def etat_ia(fid=None, etats_vm=None):
    """La connexion d'un moteur d'IA (par défaut celui de l'application) là où il tourne : dans la
    machine virtuelle, ou sur ce Mac. `etats_vm` : l'état déjà lu du travailleur."""
    from .. import reconnexion
    from ..travailleur import client as travailleur
    f = moteur_mod.fournisseur(fid)
    if not travailleur.distant():
        return reconnexion.appliquer(f.id, moteur_mod.etat() if f.id == "claude" else f.etat())
    e = dict((etats_vm if etats_vm is not None else _etats_vm()).get(f.id) or {"installe": False, "connecte": False, "message": "état inconnu"})
    # Connecté d'après la VM, mais le fournisseur a refusé la dernière session : à refaire dans le navigateur.
    e = reconnexion.appliquer(f.id, e)
    if e.get("session_expiree"):
        return e
    if e.get("connecte"):
        e["message"] = (e.get("message") or "Connecté") + " (machine virtuelle)"
    elif e.get("abonnement_insuffisant"):
        e["message"] = e.get("message") or f.abonnement_insuffisant()
    elif e.get("installe", True):
        e["message"] = "%s n'est pas connecté dans la machine virtuelle : « Se connecter » sur la page IA" % f.nom
    return e


def nom_ia():
    """Le nom du moteur d'IA de l'application (Claude, Codex, Antigravity, Grok), pour les textes des pages."""
    return moteur_mod.fournisseur().nom


@app.get("/ia", response_class=HTMLResponse)
def ia_page(request: Request):
    """Le fournisseur d'IA (abonnement de la personne), à part des connecteurs."""
    from ..travailleur import client as travailleur
    fournisseurs = etats_fournisseurs()
    actif = next((f for f in fournisseurs if f["etat"].get("connecte")), None)
    return page(request, "ia.html", fournisseurs=fournisseurs, actif=actif, distant=travailleur.distant())


def etats_fournisseurs():
    """Chaque fournisseur d'IA avec l'état de sa connexion. Un seul peut être connecté à la fois."""
    from ..moteur.fournisseurs import TOUS
    from ..travailleur import client as travailleur
    vus = _etats_vm() if travailleur.distant() else None          # un seul appel au travailleur
    return [dict(f, etat=etat_ia(f["id"], vus) if f["id"] in TOUS else {}) for f in moteur_mod.FOURNISSEURS]


@app.post("/ia/{fournisseur}/deconnecter")
def ia_deconnecter(fournisseur: str):
    """Déconnecte le fournisseur : l'application n'utilise plus l'abonnement (rien n'est résilié)."""
    from .. import reconnexion, vm
    from ..travailleur import client as travailleur
    f = next((f for f in moteur_mod.FOURNISSEURS if f["id"] == fournisseur), None)
    if f is None:
        return RedirectResponse("/ia?msg=%s&ok=0" % quote("Fournisseur inconnu."), status_code=303)
    try:
        if not travailleur.distant():
            raise vm.VMImpossible("%s ne tourne que dans la machine virtuelle" % f["nom"])
        vm.deconnexion(f["id"])
        reconnexion.effacer(f["id"])
        msg, ok = "%s est déconnecté. Tu peux te reconnecter quand tu veux." % f["nom"], 1
    except (vm.VMImpossible, subprocess.TimeoutExpired) as e:
        msg, ok = "La déconnexion n'a pas abouti : %s." % str(e).rstrip("."), 0
    oublier_etat_ia()
    return RedirectResponse("/ia?msg=%s&ok=%d" % (quote(msg), ok), status_code=303)


@app.post("/connecteurs/{nom}/{action}")
def connecteurs_action(nom: str, action: str):
    from .. import connecteurs
    if nom not in connecteurs.CATALOGUE or action not in ("activer", "desactiver", "tester"):
        return HTMLResponse("Connecteur ou action inconnus.", status_code=404)
    c = connecteurs.CATALOGUE[nom]
    if action == "tester":
        ok, msg = connecteurs.tester(nom)
        msg = "%s : %s" % (c["nom"], msg)
        reg = _reg()
        try:
            connecteurs.noter_test(reg, nom, ok)
        finally:
            reg.fermer()
    else:
        connecteurs.activer(nom, action == "activer")
        ok, msg = True, "%s %s." % (c["nom"], "activé" if action == "activer" else "désactivé")
    return RedirectResponse("/connecteurs?msg=%s&ok=%d#%s" % (quote(msg), int(bool(ok)), nom), status_code=303)


@app.get("/sante", response_class=HTMLResponse)
def sante(request: Request):
    reg = _reg()
    try:
        veilles = [r[0] for r in reg.cx.execute("SELECT date FROM veilles ORDER BY date DESC LIMIT 45")]
        jours = []
        for i in range(30):
            d = (dt.date.today() - dt.timedelta(days=i)).isoformat()
            jours.append({"date": d, "fait": d in veilles})
        sauvegardes = sorted((DATA / "sauvegardes").glob("jobsearch-*.db"))
        return page(request, "sante.html", jours=jours,
                    derniere_sauvegarde=_moment_sauvegarde(sauvegardes[-1].name) if sauvegardes else None,
                    nb_sauvegardes=len(sauvegardes), moteur=etat_ia())
    finally:
        reg.fermer()


def _moment_sauvegarde(nom):
    """« jobsearch-20261122-040012.db » → « 2026-11-22T04:00 » (pour moment_fr) ; None si le nom ne suit pas ce format."""
    try:
        return dt.datetime.strptime(nom[10:25], "%Y%m%d-%H%M%S").strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


@app.get("/confidentialite", response_class=HTMLResponse)
def confidentialite_page(request: Request):
    """Ce que l'IA reçoit : l'en-tête du CV tel qu'il part (balises), les lignes masquées du
    profil réel, et la table des balises (visible ici seulement, sur l'ordinateur)."""
    from .. import confidentialite
    try:
        texte = dossier.contexte_fixe()             # méthode et profil, comme pour un dossier
    except Exception:
        texte = ""
    m = confidentialite.construire(documents=texte)
    vu = m.copie()
    masque = vu.masquer(texte, contexte=True)
    i = profil_mod.identite()
    entete = " · ".join(x for x in (
        " ".join(y for y in (i.get("prenom"), i.get("nom")) if y),
        ", ".join(y for y in (i.get("adresse"), " ".join(z for z in (i.get("npa"), i.get("ville")) if z)) if y),
        i.get("telephone"), i.get("email"), i.get("site"), i.get("linkedin")) if x)
    return page(request, "confidentialite.html", entete=entete, entete_masque=m.masquer(entete),
                extrait=[l for l in masque.splitlines() if confidentialite.BALISE.search(l)][:16],
                balises=[(b, confidentialite.LIBELLES[b], m.valeurs[b]) for b in confidentialite.ORDRE if b in m.valeurs],
                tiers=sum(1 for b in vu.valeurs if "_" in b and b.rsplit("_", 1)[-1].isdigit()),
                profil_present=bool(texte), accord_signalements=signalement.accord())


# Pages de réglage : listées par la page Réglages, hors du menu latéral (elles gardent leur adresse) ;
# chacune a un retour vers /reglages, et le lien « Réglages » du menu reste actif.
# Une seule liste (adresse, nom, icône, description) : la page Réglages en fait ses lignes, et chaque page de
# réglage en tire son titre d'onglet et son h1 (macro entete_reglage), pour que le nom ne diverge plus.
GROUPES_REGLAGES = (
    ("Toi", (
        ("/profil", "Ma recherche", "identite", "Identité, poste recherché, pré-tri, critères, formation, langues et objectifs."),
        ("/reglages/parcours", "Ton parcours", "base", "Expériences, formations et compétences ; export et import d'un fichier."),
        ("/reglages/cv", "Personnalisation du CV", "dossier", "Le modèle de mise en page de tes CV, ou ton propre modèle Word."),
        ("/reglages/preferences", "Préférences d'écriture", "modele", "Ce que l'IA a retenu de tes retouches de CV et de lettres."),
    )),
    ("Services connectés", (
        ("/sources", "Sources", "globe", "Les sites et pages carrière interrogés à chaque passage."),
        ("/ia", "Fournisseur d'IA", "ia", "L'IA qui note les annonces et écrit tes dossiers."),
        ("/reglages/consommation", "Consommation de l'IA", "consommation", "Les jetons que l'IA a utilisés pour toi, par tâche et par modèle."),
        ("/connecteurs", "Connecteurs", "prise", "Ce que l'application peut lire pour toi : courrier et navigateur."),
        ("/comptes", "Comptes des plateformes", "cle", "Identifiants créés ou enregistrés sur les portails des employeurs."),
        ("/jobroom", "Job-Room", "candidatures", "Tes preuves de recherche d'emploi pour l'ORP, saisies dans Job-Room."),
    )),
    ("Application", (
        ("/apparence", "Apparence", "contraste", "Clair, sombre, ou comme ton ordinateur."),
        ("/confidentialite", "Confidentialité", "cadenas", "Ce que l'IA voit de toi, et ce qui lui est masqué."),
        ("/sante", "Système", "systeme", "Les 30 derniers matins, les sauvegardes et les clés d'accès."),
        ("/conditions", "Conditions d'utilisation", "info", "Ce que l'application fait et ne fait pas, et les limites de responsabilité."),
        ("/reglages/effacer", "Effacer mes données", "corbeille", "Tout effacer de l'application pour repartir de zéro."),
    )),
)
# Textes écrits ici, sans rien de saisi : Markup, pour que l'apostrophe sorte telle quelle comme dans un gabarit.
GROUPES_REGLAGES = tuple((t, tuple((h, Markup(n), i, Markup(d)) for h, n, i, d in lignes)) for t, lignes in GROUPES_REGLAGES)
PAGES_REGLAGES = tuple({"href": h, "nom": n, "icone": i, "description": d} for _, lignes in GROUPES_REGLAGES for h, n, i, d in lignes)
REGLAGES = ("/reglages",) + tuple(r["href"] for r in PAGES_REGLAGES)


@app.get("/conditions", response_class=HTMLResponse)
def conditions(request: Request, langue: str = "fr"):
    """Les conditions d'utilisation, en français (le texte qui fait foi), en anglais ou en allemand ; tant
    qu'elles ne sont pas acceptées, la page n'a que la marque et le bouton « J'accepte » (toute page y renvoie)."""
    a_accepter = profil_mod.conditions_a_accepter()
    return page(request, "conditions.html", a_accepter=a_accepter, accueil=a_accepter,
                langue=langue if langue in ("fr", "en", "de") else "fr",
                version_conditions=profil_mod.VERSION_CONDITIONS)


@app.post("/conditions/accepter")
def conditions_accepter():
    profil_mod.accepter_conditions()
    return RedirectResponse("/", status_code=303)


# --- Signalements : une erreur, une idée ou une question, publiée en issue GitHub par le relais du projet ----


@app.post("/signalement/accord")
def signalement_accord():
    """L'accord de la modale « Signaler », donné une fois pour tous les signalements suivants."""
    if not signalement.relais():
        return JSONResponse({"erreur": "Les signalements ne sont pas ouverts dans cette installation."}, status_code=404)
    signalement.consentir()
    return JSONResponse({"accord": True})


@app.post("/signalement/accord/retirer")
def signalement_retirer():
    signalement.retirer_accord()
    msg = "Accord retiré : l'application te le redemandera avant ton prochain signalement."
    return RedirectResponse("/confidentialite?msg=%s&ok=1#signalements" % quote(msg), status_code=303)


def _refus_signalement():
    """Le refus d'une demande de la modale « Signaler » (pas de relais configuré, pas d'accord), ou None."""
    if not signalement.relais():
        return JSONResponse({"erreur": "Les signalements ne sont pas ouverts dans cette installation."}, status_code=404)
    if not signalement.accord():
        return JSONResponse({"erreur": "Accepte d'abord la transmission d'informations anonymisées."}, status_code=403)
    return None


async def _json_signalement(request, maximum):
    """Le corps JSON (un objet) d'une demande du volet, ou la réponse qui la refuse."""
    corps = await request.body()
    if len(corps) > maximum:
        return JSONResponse({"erreur": "Signalement trop long."}, status_code=413)
    try:
        donnees = json.loads(corps or b"null")
    except ValueError:
        donnees = None
    if not isinstance(donnees, dict):
        return JSONResponse({"erreur": "Demande illisible."}, status_code=400)
    return donnees


def _preparer_signalement(donnees, ia):
    """Le signalement anonymisé ({"titre", "corps", "etiquette"}) : à lancer hors de la boucle (base, profil)."""
    reg = _reg()
    try:
        anonymiser = signalement.Anonymiseur(registre=reg)
        contexte = signalement.contexte_application(reg, ia=ia)
    finally:
        reg.fermer()
    return signalement.preparer(donnees, route_de(donnees.get("chemin")), route_de, anonymiser, contexte,
                                signalement.erreurs_serveur())


def _ia_active():
    try:
        return moteur_mod.fournisseur().nom
    except Exception:
        return ""


@app.post("/signalement/preparer")
async def signalement_preparer(request: Request):
    """Ce qui partira, déjà anonymisé (titre et texte de l'issue) : l'aperçu « Voir ce qui part » du volet.
    Rien ne part d'ici."""
    refus = _refus_signalement()
    if refus:
        return refus
    donnees = await _json_signalement(request, 64 * 1024)
    if isinstance(donnees, JSONResponse):
        return donnees
    ia = _ia_active()
    try:
        return JSONResponse(await run_in_threadpool(_preparer_signalement, donnees, ia))
    except signalement.SignalementRefuse as e:
        return JSONResponse({"erreur": "Impossible : %s." % e}, status_code=400)


@app.post("/signalement/envoyer")
async def signalement_envoyer(request: Request):
    """Envoie le signalement anonymisé, et la capture gardée si elle est jointe ({"capture": identifiant}), au
    relais du projet, qui le publie en issue sur GitHub : {"numero", "url"}."""
    refus = _refus_signalement()
    if refus:
        return refus
    donnees = await _json_signalement(request, 64 * 1024)
    if isinstance(donnees, JSONResponse):
        return donnees
    png = signalement.capture(donnees.get("capture")) if donnees.get("capture") else None
    if donnees.get("capture") and png is None:
        return JSONResponse({"erreur": "Capture introuvable : refais le signalement depuis la page."}, status_code=400)
    donnees["capture"] = png is not None
    ia = _ia_active()

    def envoyer():
        return signalement.envoyer(_preparer_signalement(donnees, ia), png)
    try:
        publie = await run_in_threadpool(envoyer)
    except signalement.RelaisIndisponible as e:
        return JSONResponse({"erreur": "Pas envoyé : %s." % e}, status_code=502)
    except signalement.SignalementRefuse as e:
        return JSONResponse({"erreur": "Impossible : %s." % e}, status_code=400)
    signalement.oublier_capture()
    return JSONResponse(publie)


@app.post("/signalement/anonymiser")
async def signalement_anonymiser(request: Request):
    """Les libellés lisibles d'une capture ({"textes": […]}), anonymisés dans le même ordre. Le navigateur ne
    dessine que ce qu'il reçoit d'ici ; le reste de la page devient des barres."""
    refus = _refus_signalement()
    if refus:
        return refus
    donnees = await _json_signalement(request, 256 * 1024)
    if isinstance(donnees, JSONResponse):
        return donnees

    def anonymiser():
        reg = _reg()
        try:
            return signalement.anonymiser_textes(donnees.get("textes"), signalement.Anonymiseur(registre=reg))
        finally:
            reg.fermer()
    try:
        return JSONResponse({"textes": await run_in_threadpool(anonymiser)})
    except signalement.SignalementRefuse as e:
        return JSONResponse({"erreur": "Impossible : %s." % e}, status_code=400)


@app.post("/signalement/capture")
async def signalement_capture(request: Request):
    """Garde la capture anonymisée (image PNG) jusqu'à l'envoi du signalement : {"capture": identifiant}."""
    refus = _refus_signalement()
    if refus:
        return refus
    corps = await request.body()
    try:
        ident = signalement.garder_capture(corps)
    except signalement.SignalementRefuse as e:
        return JSONResponse({"erreur": "Impossible : %s." % e}, status_code=413 if len(corps) > signalement.MAX_CAPTURE else 400)
    return JSONResponse({"capture": ident})


@app.get("/reglages", response_class=HTMLResponse)
def reglages_page(request: Request):
    """La page Réglages : les sections, chacune ouvrant sa page."""
    return page(request, "reglages.html")


@app.get("/apparence", response_class=HTMLResponse)
def apparence_page(request: Request):
    """Clair, sombre ou auto (le réglage du système) : trois cartes, chacune avec l'aperçu de l'écran."""
    return page(request, "apparence.html", apparences=profil_mod.APPARENCES)


@app.post("/apparence")
def apparence_post(apparence: str = Form("auto")):
    try:
        profil_mod.poser_apparence(apparence)
    except profil_mod.ProfilInvalide:
        return RedirectResponse("/apparence?msg=%s&ok=0" % quote("Apparence inconnue."), status_code=303)
    return RedirectResponse("/apparence", status_code=303)


@app.get("/reglages/cv", response_class=HTMLResponse)
def reglages_cv_page(request: Request):
    """Personnalisation du CV : le modèle de mise en page (cinq, tous lisibles par les logiciels de tri),
    avec l'aperçu d'un CV d'exemple."""
    from .. import modeles
    photo = profil_mod.fichier_photo_cv()
    return page(request, "reglages_cv.html", modeles_cv=list(modeles.MODELES_CV.items()),
                modele_choisi=profil_mod.modele_cv(), modele_defaut=modeles.DEFAUT_CV, regles_ats=modeles.REGLES_ATS,
                photo=photo, photo_version=photo.stat().st_mtime_ns if photo else 0,
                photo_affichee=profil_mod.photo_cv_affichee(), personnel=modeles.etat_personnel(),
                ident_personnel=modeles.PERSONNEL, styles_attendus=modeles.STYLES_ATTENDUS,
                taille_max_modele=modeles.TAILLE_MAX // (1024 * 1024))


@app.get("/reglages/preferences", response_class=HTMLResponse)
def reglages_preferences(request: Request):
    """Les préférences apprises des retouches, par pièce : chacune se retient ou s'écarte d'un interrupteur."""
    reg = _reg()
    try:
        prefs = retouches.preferences(reg, actives=False)
    finally:
        reg.fermer()
    return page(request, "reglages_preferences.html",
                groupes=[(cle, "CV" if cle == "cv" else "Lettre", [x for x in prefs if x["piece"] == cle])
                         for cle in retouches.PIECES])


@app.get("/reglages/consommation", response_class=HTMLResponse)
def reglages_consommation(request: Request):
    """Les jetons de chaque appel à l'IA : aujourd'hui, sur 7 et 30 jours, par tâche et par modèle."""
    from .. import consommation
    reg = _reg()
    try:
        conso = consommation.resume(reg)
    finally:
        reg.fermer()
    return page(request, "reglages_consommation.html", conso=conso)


@app.post("/reglages/preferences/{ident}")
def reglages_preferences_activer(ident: int, actif: str = Form("")):
    reg = _reg()
    try:
        retouches.activer(reg, ident, actif == "1")
        msg, ok = ("Préférence retenue pour tes prochains dossiers." if actif == "1" else "Préférence écartée."), True
    except retouches.RetoucheImpossible as e:
        msg, ok = "Impossible : %s." % e, False
    finally:
        reg.fermer()
    return RedirectResponse("/reglages/preferences?msg=%s&ok=%d#preference-%d" % (quote(msg), int(ok), ident),
                            status_code=303)


@app.post("/reglages/cv")
def reglages_cv_post(modele: str = Form("")):
    avant = profil_mod.modele_cv()
    try:
        profil_mod.poser_modele_cv(modele)
    except profil_mod.ProfilInvalide:
        return RedirectResponse("/reglages/cv?msg=%s&ok=0" % quote("Modèle de CV inconnu."), status_code=303)
    if profil_mod.modele_cv() == avant:
        return _retour_cv("Modèle enregistré.")
    return _retour_cv("Modèle enregistré : il s'applique aux prochains CV" + _remise_en_page() + ".")


def _retour_cv(msg, ok=True):
    return RedirectResponse("/reglages/cv?msg=%s&ok=%d" % (quote(msg), 1 if ok else 0), status_code=303)


def _remise_en_page():
    """Le modèle de CV a changé : les dossiers pas encore envoyés sont remis en page en arrière-plan, sans IA.
    Rend la suite du message qui le dit (vide s'il n'y en a aucun)."""
    reg = _reg()
    try:
        n = dossier.remettre_en_page_en_tache(reg)
    except Exception:
        n = 0
    finally:
        reg.fermer()
    if not n:
        return ""
    return (" et à ton dossier pas encore envoyé, remis en page sans toucher au texte" if n == 1 else
            " et à tes %d dossiers pas encore envoyés, remis en page sans toucher au texte (une notification "
            "dit quand c'est fait)" % n)


@app.post("/reglages/cv/photo")
async def reglages_cv_photo(request: Request):
    """Dépose la photo du CV (JPEG ou PNG) et la met sur les prochains CV."""
    form = await request.form()
    fichier = form.get("fichier")
    if fichier is None or not getattr(fichier, "filename", ""):
        return _retour_cv("Choisis une photo (JPEG ou PNG).", False)
    contenu = await fichier.read(profil_mod.PHOTO_MAX + 1)
    try:
        await run_in_threadpool(profil_mod.poser_photo_cv, contenu)
    except profil_mod.ProfilInvalide as e:
        return _retour_cv("Photo refusée : %s." % e, False)
    return _retour_cv("Photo enregistrée : elle figure sur les prochains CV.")


@app.get("/reglages/cv/photo")
def reglages_cv_photo_fichier():
    """La photo déposée, pour sa vignette ; rien ne la sert ailleurs."""
    from fastapi.responses import FileResponse
    photo = profil_mod.fichier_photo_cv()
    if not photo:
        return Response(status_code=404)
    return FileResponse(photo, headers={"Cache-Control": "no-store"})


@app.post("/reglages/cv/photo/affichee")
def reglages_cv_photo_affichee(actif: str = Form("0")):
    profil_mod.poser_photo_cv_affichee(actif == "1" and profil_mod.fichier_photo_cv() is not None)
    return RedirectResponse("/reglages/cv", status_code=303)


@app.post("/reglages/cv/photo/retirer")
def reglages_cv_photo_retirer():
    profil_mod.retirer_photo_cv()
    return _retour_cv("Photo retirée : les prochains CV n'en ont plus.")


@app.get("/reglages/cv/apercu/{ident}", response_class=HTMLResponse)
def reglages_cv_apercu(ident: str):
    """Un CV d'exemple (le nom et les coordonnées de la personne, le reste en exemple) rendu dans le modèle
    `ident`, comme l'est le PDF d'un dossier. Rien n'est écrit dans les données."""
    import tempfile
    from .. import apercu, modeles
    if modeles.choix_cv(ident) != ident:
        return HTMLResponse("Modèle introuvable.", status_code=404)
    with tempfile.TemporaryDirectory() as tmp:
        cible = Path(tmp) / "CV-exemple.docx"
        dossier.rendre_docx(modeles.exemple_cv(profil_mod.identite()), cible, "cv", modele=ident)
        return HTMLResponse(apercu.docx_en_html(cible, "fr", modele=ident))


# --- Modèle personnel : exporter un modèle vers Word, importer le Word retouché, le supprimer -------------


@app.get("/reglages/cv/exporter/{ident}")
def reglages_cv_exporter(ident: str):
    """Le modèle `ident` (l'un des cinq, ou le modèle personnel) rempli d'un CV d'exemple qui montre chaque style,
    à retoucher dans Word puis à importer. Sans photo : elle se règle à part."""
    import tempfile
    from .. import modeles
    if modeles.choix_cv(ident) != ident:
        return HTMLResponse("Modèle introuvable.", status_code=404)
    exemple = modeles.exemple_cv(profil_mod.identite()) + "\n" + "\n".join(modeles.NOTE_EXPORT)
    with tempfile.TemporaryDirectory() as tmp:
        cible = Path(tmp) / "Modele-CV.docx"
        dossier.rendre_docx(exemple, cible, "cv", modele=ident, photo=False)
        contenu = cible.read_bytes()
    nom = "Modele-CV-%s.docx" % ident
    return Response(contenu, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % nom})


@app.post("/reglages/cv/importer")
async def reglages_cv_importer(request: Request):
    """Garde le Word reçu comme modèle personnel et le met en service pour les prochains CV."""
    from .. import modeles
    form = await request.form()
    fichier = form.get("fichier")
    if fichier is None or not getattr(fichier, "filename", ""):
        return _retour_cv("Choisis un document Word (.docx).", False)
    contenu = await fichier.read(modeles.TAILLE_MAX + 1)
    try:
        absents = await run_in_threadpool(modeles.importer, contenu)
    except modeles.ModeleInvalide as e:
        return _retour_cv("Modèle non importé : %s." % e, False)
    profil_mod.poser_modele_cv(modeles.PERSONNEL)
    suite = _remise_en_page()
    if absents:
        return _retour_cv("Modèle importé et mis en service%s. Il lui manque %s : un style voisin %s." % (
            ": il s'applique aux prochains CV" + suite if suite else "",
            ", ".join("« %s »" % st for st in absents), "les remplace" if len(absents) > 1 else "le remplace"))
    return _retour_cv("Modèle importé et mis en service : il s'applique aux prochains CV%s." % suite)


@app.post("/reglages/cv/supprimer-modele")
def reglages_cv_supprimer_modele():
    """Efface le modèle personnel ; s'il était en service, les CV reviennent au modèle par défaut."""
    from .. import modeles
    en_service = profil_mod.modele_cv() == modeles.PERSONNEL
    modeles.supprimer_personnel()
    if en_service:
        profil_mod.poser_modele_cv(modeles.DEFAUT_CV)
        return _retour_cv("Ton modèle est supprimé : tes prochains CV prennent le modèle %s%s."
                          % (modeles.MODELES_CV[modeles.DEFAUT_CV]["nom"], _remise_en_page()))
    return _retour_cv("Ton modèle est supprimé.")


@app.get("/reglages/parcours", response_class=HTMLResponse)
def reglages_parcours_page(request: Request):
    """Ton parcours, côté réglages : ce que contient la base, l'export et l'import d'un fichier."""
    reg = parcours.ouvrir()
    try:
        tous = parcours.elements(reg)
    finally:
        reg.cx.close()
    comptes = [(parcours.GENRES[g], sum(1 for e in tous if e["genre"] == g)) for g in parcours.GENRES]
    return page(request, "reglages_parcours.html", parcours_total=len(tous),
                parcours_comptes=[(g, n) for g, n in comptes if n])


@app.get("/reglages/parcours/exporter")
def reglages_parcours_exporter():
    reg = parcours.ouvrir()
    try:
        contenu = parcours.exporter_json(reg)
    finally:
        reg.cx.close()
    nom = "parcours-%s.json" % dt.date.today().isoformat()
    return Response(contenu, media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % nom})


@app.post("/reglages/parcours/importer")
async def reglages_parcours_importer(request: Request):
    form = await request.form()
    fichier, remplacer = form.get("fichier"), form.get("mode") == "remplacer"
    if fichier is None or not getattr(fichier, "filename", ""):
        return _retour_parcours("Choisis un fichier exporté (parcours-….json).", False)
    contenu = await fichier.read(parcours.EXPORT_MAX + 1)
    return await run_in_threadpool(_reglages_parcours_importer, contenu, remplacer)


def _reglages_parcours_importer(contenu, remplacer):
    reg = parcours.ouvrir()
    try:
        export = parcours.lire_export(contenu)
        b = parcours.importer_export(reg, export, remplacer=remplacer)
    except parcours.ParcoursInvalide as e:
        return _retour_parcours("Rien n'a été importé : %s." % e, False)
    finally:
        reg.cx.close()
    s = lambda n: "s" if n > 1 else ""
    morceaux = ["%d élément%s importé%s" % (b["ajoutes"], s(b["ajoutes"]), s(b["ajoutes"]))]
    if b["doublons"]:
        morceaux.append("%d déjà dans ta base" % b["doublons"])
    if b["documents"]:
        morceaux.append("%d CV d'origine" % b["documents"])
    if b["ecartes"]:
        morceaux.append("%d écarté%s (rangement impossible) : %s" % (
            len(b["ecartes"]), s(len(b["ecartes"])), ", ".join(b["ecartes"][:5])))
    return _retour_parcours(("Base remplacée : " if remplacer else "Import terminé : ") + " · ".join(morceaux) + ".", True)


@app.get("/reglages/effacer", response_class=HTMLResponse)
def reglages_effacer_page(request: Request):
    """Effacer mes données : ce qui part, ce qui reste, et le bouton (confirmé dans une modale)."""
    return page(request, "reglages_effacer.html", depuis_le_mac=depuis_le_mac(request))


@app.post("/reglages/effacer")
def reglages_effacer(request: Request, confirmer: str = Form("")):
    # Seulement depuis l'ordinateur : un téléphone du réseau local ne vide pas l'application.
    if not depuis_le_mac(request):
        return _retour("/reglages/effacer", "Tes données s'effacent %s uniquement." % hote.libelle("sur"), False)
    if confirmer != "tout":
        return _retour("/reglages/effacer", "Rien n'a été effacé : confirme dans la fenêtre qui s'ouvre.", False)
    from .. import effacement
    try:
        restes = effacement.effacer()
    except effacement.EffacementRefuse as e:
        return _retour("/reglages/effacer", "Rien n'a été effacé : %s." % e, False)
    if restes:
        return _retour("/reglages/effacer", "Effacement incomplet, reste : %s. Ferme l'application, rouvre-la et recommence."
                       % ", ".join(restes), False)
    return _retour("/", "Tes données sont effacées. L'application repart de zéro.", True)


def _retour_parcours(msg, ok):
    return RedirectResponse("/reglages/parcours?msg=%s&ok=%d" % (quote(msg), int(ok)), status_code=303)


@app.post("/cles/{nom}/{action}")
def cles_action(request: Request, nom: str, action: str, cle: str = Form("")):
    # Une clé ne se saisit que sur le Mac : depuis le téléphone, elle traverserait le
    # réseau local en clair (le tableau de bord n'est pas en HTTPS).
    # La clé Apify sert à LinkedIn : elle se règle sur la page de la source.
    if not depuis_le_mac(request):
        return _retour("/sources/linkedin#jeton", "Les clés se saisissent %s uniquement." % hote.libelle("sur"), False)
    try:
        if action == "enregistrer":
            msg = cles.enregistrer(nom, cle)
        elif action == "retirer":
            msg = cles.retirer(nom)
        else:
            raise cles.CleRefusee("action inconnue")
        ok = True
    except cles.CleRefusee as e:
        msg, ok = "Refusé : %s" % e, False
    return _retour("/sources/linkedin#jeton", msg, ok)


@app.get("/comptes", response_class=HTMLResponse)
def comptes_page(request: Request):
    mac = depuis_le_mac(request)
    reg = _reg()
    try:
        liste = comptes.lister(reg, avec_etat_trousseau=mac)
    finally:
        reg.fermer()
    return page(request, "comptes.html", comptes=liste, depuis_le_mac=mac,
                email_defaut=profil_mod.identite().get("email", ""))


@app.post("/comptes/ajouter")
def comptes_ajouter(request: Request, url: str = Form(""), identifiant: str = Form(""),
                    mot_de_passe: str = Form(""), nom: str = Form("")):
    if not depuis_le_mac(request):
        return _retour("/comptes", "Les comptes se gèrent sur ton Mac uniquement.", False)
    reg = _reg()
    try:
        c = comptes.enregistrer(reg, url, identifiant, mot_de_passe=mot_de_passe, nom=nom)
        msg, ok = "Compte %s enregistré dans le %s." % (c["nom"] or c["hote"], hote.libelle("coffre")), True
    except comptes.CompteRefuse as e:
        msg, ok = "Refusé : %s." % e, False
    finally:
        reg.fermer()
    return _retour("/comptes", msg, ok)


@app.post("/comptes/{ident}/mot-de-passe")
def comptes_mot_de_passe(request: Request, ident: int):
    if not depuis_le_mac(request):
        return JSONResponse({"erreur": "Accès réservé au Mac."}, status_code=403)
    reg = _reg()
    try:
        c = comptes.lire(reg, ident)
    finally:
        reg.fermer()
    if not c:
        return JSONResponse({"erreur": "Compte introuvable."}, status_code=404)
    mdp = comptes.lire_mot_de_passe(c["hote"])
    if not mdp:
        return JSONResponse({"erreur": "Mot de passe absent du trousseau."}, status_code=404)
    return JSONResponse({"mot_de_passe": mdp})


@app.post("/comptes/{ident}/connecter")
def comptes_connecter(request: Request, ident: int):
    from .. import agent_claude
    if not depuis_le_mac(request):
        return _retour("/comptes", "La reconnexion ne s'ouvre que sur ton Mac.", False)
    reg = _reg()
    try:
        agent_claude.lancer_reconnexion(reg, ident)
    except agent_claude.LancementImpossible as e:
        return _retour("/comptes", "Reconnexion impossible : %s." % e, False)
    finally:
        reg.fermer()
    return RedirectResponse("/navigateur?compte=%d&msg=%s&ok=1" % (
        ident, quote("Connexion au portail lancée dans le navigateur intégré.")
    ), status_code=303)


@app.post("/comptes/{ident}/retirer")
def comptes_retirer(request: Request, ident: int, confirmer: str = Form("")):
    if not depuis_le_mac(request):
        return _retour("/comptes", "Les comptes se gèrent sur ton Mac uniquement.", False)
    if confirmer != "1":
        return RedirectResponse("/comptes", status_code=303)
    reg = _reg()
    try:
        c = comptes.retirer(reg, ident)
        msg, ok = "Compte %s retiré du trousseau." % (c["nom"] or c["hote"]), True
    except comptes.CompteRefuse as e:
        msg, ok = "Refusé : %s." % e, False
    finally:
        reg.fermer()
    return _retour("/comptes", msg, ok)


# --- Profil : l'assistant de configuration ----------------------------------------


def _en_texte(v):
    return "\n".join(map(str, v)) if isinstance(v, list) else "" if v is None else str(v)


def _champs(etapes, p, saisi=None):
    """Les champs d'une ou plusieurs étapes, prêts pour _champs_profil.html."""
    champs = []
    for e in etapes:
        for c in e["champs"]:
            if c["type"] == "criteres":                 # un dictionnaire : un champ par critère
                valeur = (profil_mod.criteres_du_formulaire(saisi) if saisi is not None
                          else profil_mod.criteres_structures(p))
            elif c["type"] == "postes":                  # une ligne par poste : intitulé, autres intitulés
                valeur = (profil_mod.postes_du_formulaire(saisi, c["cle"]) if saisi is not None
                          else profil_mod.postes(p))
            elif c["type"] == "lignes":                  # une ligne par élément, une case par colonne
                if saisi is not None:                    # saisie refusée : rendue telle quelle, une case par colonne
                    cols = [str(saisi.get(c["cle"] + "." + sous, "")).split("\n") for sous, *_ in c["colonnes"]]
                    valeur = [[col[i] if i < len(col) else "" for col in cols] for i in range(max(map(len, cols)))]
                    valeur = [x for x in valeur if any(v.strip() for v in x)]
                else:
                    valeur = [profil_mod.colonnes_de_ligne(c, l) for l in profil_mod.effectif(c["cle"], p) or []]
                valeur = [[profil_mod.choix_de_colonne(col, v) for col, v in zip(c["colonnes"], x)] for x in valeur]
            elif c["type"] == "cantons":                 # les codes cochés
                valeur = ([x.upper() for x in profil_mod.valeurs_formulaire(saisi, c["cle"])] if saisi is not None
                          else list(profil_mod.effectif(c["cle"], p) or []))
            elif c["type"] == "liste" and saisi is not None:          # un champ par valeur, rendus tels quels
                valeur = "\n".join(profil_mod.valeurs_formulaire(saisi, c["cle"]))
            elif c["type"] == "liste_choix" and saisi is not None:    # cochées et ajoutées, gardées telles quelles
                valeur = "\n".join(profil_mod.valeurs_formulaire(saisi, c["cle"])
                                   + profil_mod.ajouts_formulaire(saisi, c["cle"], c["virgules"]))
            else:
                valeur = saisi.get(c["cle"], "") if saisi is not None \
                    else profil_mod.en_saisie(c, _en_texte(profil_mod.effectif(c["cle"], p)))
            champs.append(dict(c, valeur=valeur,
                               par_defaut=c["cle"] in profil_mod.SUPERPOSES and profil_mod.lire(p, c["cle"]) is None))
            if c["type"] == "postes":                  # ce que le pré-tri en tire, et ce que l'IA propose
                champs[-1]["mots"] = profil_mod.mots_postes(valeur)
                champs[-1].update(proposes=_postes_proposes(p), ia=ia_connectee())
    return champs


def _postes_proposes(p=None):
    """Sous le champ « Postes recherchés » : les postes que l'IA a proposés d'après le parcours."""
    reg = parcours.ouvrir()
    try:
        return postes_proposes.etat(reg, p)
    finally:
        reg.cx.close()


@app.post("/profil/postes/proposer")
def profil_postes_proposer():
    """L'IA propose des postes d'après le parcours ; rend le bloc à mettre sous le champ (rien n'est enregistré
    dans le profil : la personne reprend ceux qu'elle veut)."""
    reg = parcours.ouvrir()
    try:
        postes_proposes.proposer(reg)
        pp = postes_proposes.etat(reg)
    except postes_proposes.ParcoursVide as e:
        return _refus_ia(e)
    except moteur_mod.MoteurImpossible as e:
        return _refus_ia(e)
    finally:
        reg.cx.close()
    return JSONResponse({"ok": True, "html": tpl.get_template("_postes_proposes.html").render(pp=pp, ia=True)})


def _ctx_champs():
    from .. import pays as pays_mod, telephone
    return {"indicatifs": telephone.INDICATIFS, "code_tel_defaut": pays_mod.code_telephone_defaut(),
            "liste_cantons": sorted(pays_mod.CANTONS.items(), key=lambda x: x[1])}


_GENRE_ONGLET = {"formation": "formation", "certifications": "certification", "langues": "langue"}


def _elements_cv(genre):
    reg = parcours.ouvrir()
    try:
        return [e for e in parcours.elements(reg) if e["genre"] == genre]
    finally:
        reg.cx.close()


def _page_profil(request, ident, saisi=None, **ctx):
    p = profil_mod.charger()
    e = profil_mod.etape(ident)
    champs = _champs([e] if e else [], p, saisi)
    ids = [x["id"] for x in profil_mod.etapes()]
    i = ids.index(ident)
    for k, v in _ctx_champs().items():
        ctx.setdefault(k, v)
    if ident == "criteres":                      # les exemples du questionnaire, à cocher en plus
        reg = parcours.ouvrir()
        try:
            contexte = ce_qui_compte.reponses(reg).get(ce_qui_compte.CONTEXTE) or {}
            contenu = ce_qui_compte.resolue(ce_qui_compte.PAR_CLE["contenu"], contexte)
            ctx["options_listes"] = {"evaluation.activites": [v for v, _ in contenu.get("choix", [])],
                                     "evaluation.angles": contexte.get("angles") or []}
        finally:
            reg.cx.close()
    genre = _GENRE_ONGLET.get(ident)
    if genre:                                    # ce que le parcours (CV importé) a de plus que l'onglet
        n = len(profil_mod.absents_du_cv(_elements_cv(genre), p).get(genre, []))
        ctx["a_reprendre"] = "%d %s" % (n, profil_mod.NOMS_LISTES_CV[genre][n > 1]) if n else ""
    ctx.setdefault("criteres_def", profil_mod.CRITERES)
    ctx.setdefault("retour_cadre", {"href": "/profil", "nom": "Ma recherche"})     # le retour mène à la liste des étapes
    return page(request, "profil.html", etapes=profil_mod.etapes(), etape=e, ident=ident, champs=champs,
                regles=profil_mod.regles_au_choix(),
                manquants=profil_mod.manquants(p), **ctx)


# --- Démarrage de la machine virtuelle : écran d'ouverture, bandeau, avancement ---------

def _demarrage_vm():
    """L'avancement du démarrage de la VM (`vm.avancement`), ou None hors du mode distant."""
    from .. import vm
    from ..travailleur import client as travailleur
    if not travailleur.distant():
        return None
    try:
        return vm.avancement()
    except Exception:
        return None


_VM_ETEINTE = {"lu": 0.0, "valeur": False}


def _vm_eteinte(frais=False):
    """Vrai si, en mode distant, la VM existe mais est arrêtée et que rien ne la démarre. Chaque page le
    demande (bandeau) et l'hyperviseur met un moment à répondre : relu au plus toutes les 10 s, sauf `frais`."""
    import time
    from .. import vm
    from ..travailleur import client as travailleur
    if not travailleur.distant():
        return False
    if frais or time.monotonic() - _VM_ETEINTE["lu"] > 10:
        try:
            _VM_ETEINTE["valeur"] = bool(vm.eteinte())
        except Exception:
            _VM_ETEINTE["valeur"] = False
        _VM_ETEINTE["lu"] = time.monotonic()
    return _VM_ETEINTE["valeur"]


def _etat_vm(frais=False):
    """Ce qui empêche l'IA et le navigateur de marcher, ou None si la VM tourne (ou hors du mode distant) :
    l'avancement de `vm.avancement` avec `etat` « demarre » (en cours), « echec » (le dernier démarrage a
    échoué) ou « arretee » (arrêtée depuis, rien ne la démarre). Bandeau des pages et connexion à l'IA."""
    a = _demarrage_vm()
    if a and a["en_cours"]:
        return dict(a, etat="demarre")
    if a and a["erreur"]:
        return dict(a, etat="echec")
    if _vm_eteinte(frais=True) if frais else _vm_eteinte():
        return dict(a or {}, etat="arretee")
    return None


def message_vm(e):
    """Pourquoi la connexion à l'IA attend (modale, bouton grisé) : la VM n'est pas prête."""
    if e["etat"] == "demarre":
        return ("la machine virtuelle démarre encore (%d %%) : tu pourras te connecter dans environ %d min"
                % (e["pourcentage"], e["reste_min"]))
    return ("ton IA se connecte dans la machine virtuelle, qui ne tourne pas : relance-la depuis le bandeau en "
            "haut de la page, puis reviens ici")


tpl.env.globals["message_vm"] = message_vm


@app.get("/api/demarrage")
def api_demarrage():
    """Lu toutes les quelques secondes par l'écran de démarrage et le bandeau des pages ; `etat_vm` : ce qui
    empêche encore l'IA de marcher (`_etat_vm`), ou None."""
    a = _demarrage_vm()
    e = _etat_vm()
    return dict(a or {"en_cours": False, "fini": True, "erreur": None, "pourcentage": 100, "etapes": [],
                      "detail": None, "reste_min": 0, "premiere": False}, etat_vm=e["etat"] if e else None)


@app.get("/demarrage", response_class=HTMLResponse)
def demarrage(request: Request):
    """L'écran d'ouverture. La toute première fois (assistant pas encore fait) : ce que fait
    l'application et comment elle protège la personne, avant de commencer, avec l'avancement de la
    machine virtuelle qui se crée pendant ce temps. Aux ouvertures suivantes, quand la VM met un moment
    à démarrer : l'avancement seul, et « Continuer sans attendre »."""
    a = _demarrage_vm()
    decouverte = profil_mod.en_accueil()
    if not decouverte and not (a and (a["en_cours"] or a["erreur"])):
        return RedirectResponse("/", status_code=303)
    return page(request, "demarrage.html", decouverte=decouverte, avancement=a, ia=nom_ia())


@app.post("/demarrage/relancer")
async def demarrage_relancer(request: Request):
    """« Relancer le démarrage » : après un échec, ou une étape bloquée (`forcer` : le démarrage en cours est
    arrêté d'abord). Le profil, la base et les dossiers restent sur l'hôte : rien n'est perdu."""
    from .. import vm
    from ..travailleur import client as travailleur
    if not travailleur.distant():
        return RedirectResponse("/", status_code=303)
    form = await request.form()
    try:
        lance = await run_in_threadpool(vm.relancer, forcer=form.get("forcer") == "1")
    except Exception as e:
        return RedirectResponse("/demarrage?msg=" + quote("Relance impossible : %s" % e), status_code=303)
    if not lance:
        return RedirectResponse("/demarrage?msg=" + quote("Le démarrage est déjà en cours."), status_code=303)
    return RedirectResponse("/demarrage", status_code=303)


@app.post("/demarrage/preparer")
async def demarrage_preparer():
    """« Préparer l'ordinateur » : le système doit d'abord activer sa machine virtuelle (Windows : WSL). Windows
    demande l'accord de la personne ; l'écran de démarrage suit l'activation, puis propose le redémarrage."""
    from .. import vm
    try:
        await run_in_threadpool(vm.preparer)
    except Exception as e:
        return RedirectResponse("/demarrage?msg=" + quote("Préparation impossible : %s" % e), status_code=303)
    return RedirectResponse("/demarrage", status_code=303)


@app.post("/demarrage/redemarrer-ordinateur")
async def demarrage_redemarrer_ordinateur():
    """« Redémarrer maintenant » : finit la préparation du système ; Piston se rouvre à la session suivante."""
    from .. import vm
    try:
        fait = await run_in_threadpool(vm.redemarrer_ordinateur)
    except Exception as e:
        return RedirectResponse("/demarrage?msg=" + quote("Redémarrage impossible : %s" % e), status_code=303)
    if not fait:
        return RedirectResponse("/demarrage", status_code=303)
    return RedirectResponse("/demarrage?msg=" + quote("%s redémarre. Piston se rouvrira ensuite ; sinon, ouvre-le comme d'habitude." % hote.libelle("le").capitalize()),
                            status_code=303)


# --- Accueil (spec Nexus « 03 Onboarding ») : IA, recherche, premières offres ----------

# La recherche d'abord, l'IA ensuite : on ne commence pas par confier ses informations à une IA.
ORDRE_ACCUEIL = ["recherche", "sources", "ia", "offres"]


# « Civilité » : le même champ que le profil (identite.civilite), avec les mêmes choix.
CIVILITES_ACCUEIL = tuple((c, c) for c in profil_mod.CIVILITES) + (("", "Ne pas préciser"),)


def _recherche_faite(p=None):
    p = profil_mod.charger() if p is None else p
    return bool(profil_mod.postes_saisis(p)) and bool(profil_mod.lire(p, "recherche.cantons"))


def _sources_faites(p=None):
    p = profil_mod.charger() if p is None else p
    return profil_mod.lire(p, "sources.socle") is not None


def _page_accueil(request, ecran, **ctx):
    """Les trois étapes, toujours montrées en entier ; une étape passée sans être faite reste à faire."""
    claude = ctx.pop("claude", None) or etat_ia()
    faites = {"recherche": _recherche_faite() and ecran != "recherche",
              "sources": _sources_faites() and ecran not in ("recherche", "sources"),
              "ia": bool(claude.get("connecte")), "offres": ctx.pop("offres_vues", False)}
    libelles = {"recherche": "Ta recherche", "sources": "Tes sources", "ia": "Ton IA", "offres": "Premières offres"}
    etapes = [{"label": libelles[e], "etat": "faite" if faites[e] else ("en_cours" if e == ecran else "a_faire")}
              for e in ORDRE_ACCUEIL]
    ctx.setdefault("heure_passage", (reglages().get("passage") or {}).get("heure", "6:30"))
    return page(request, "bienvenue.html", ecran=ecran, etapes_accueil=etapes, claude=claude, **ctx)


@app.get("/bienvenue")
def bienvenue():
    if not profil_mod.en_accueil():
        return RedirectResponse("/", status_code=303)
    suite = ("/demarrage" if not _recherche_faite() and not _sources_faites() else
             "/bienvenue/recherche" if not _recherche_faite() else
             "/bienvenue/sources" if not _sources_faites() else "/bienvenue/ia")
    return RedirectResponse(suite, status_code=303)


@app.get("/bienvenue/ia", response_class=HTMLResponse)
def bienvenue_ia(request: Request):
    if not profil_mod.en_accueil():
        return RedirectResponse("/", status_code=303)
    if not _recherche_faite() or not _sources_faites():
        return RedirectResponse("/bienvenue", status_code=303)
    claude = etat_ia()
    if claude.get("connecte") and request.query_params.get("etape") != "ia":
        return RedirectResponse("/bienvenue/offres", status_code=303)          # étape déjà faite
    a = _demarrage_vm()
    return _page_accueil(request, "ia", claude=claude, fournisseurs=moteur_mod.FOURNISSEURS,
                         avancement=a if a and a["en_cours"] else None)


@app.get("/bienvenue/recherche", response_class=HTMLResponse)
def bienvenue_recherche(request: Request):
    if not profil_mod.en_accueil():
        return RedirectResponse("/", status_code=303)
    from .. import pays
    p = profil_mod.charger()
    o = profil_mod.objectifs_rythme()
    return _page_accueil(request, "recherche", objectifs=profil_mod.OBJECTIFS, objectif=profil_mod.objectif(p),
                         civilite=profil_mod.identite(p).get("civilite") or "", civilites=CIVILITES_ACCUEIL, aide_civilite=profil_mod.AIDE_CIVILITE,
                         rythme="oui" if any(o.values()) else "non", semaine=o["semaine"] or "", mois=o["mois"] or "",
                         jobroom=profil_mod.option("jobroom", p),
                         poste=next((x["intitule"] for x in profil_mod.postes_saisis(p)), ""),
                         cantons_choisis=profil_mod.lire(p, "recherche.cantons") or [],
                         cantons=pays.CANTONS, romands=pays.CANTONS_ROMANDS)


@app.post("/bienvenue/recherche", response_class=HTMLResponse)
async def bienvenue_recherche_enregistrer(request: Request):
    form = await request.form()
    return await run_in_threadpool(_bienvenue_recherche_enregistrer, request, form)


def _bienvenue_recherche_enregistrer(request, form):
    from .. import pays
    # « As-tu un nombre de postulations à atteindre ? » : non, aucun objectif ; oui, au moins un nombre.
    semaine, mois = (str(form.get(c) or "").strip() for c in profil_mod.OBJECTIFS_RYTHME)
    choix = form.get("rythme")
    rythme = None if choix is None else (semaine, mois) if choix == "oui" else ("", "")
    # La case Job-Room n'existe qu'avec l'objectif : « non » l'éteint, quelle que soit la case.
    jobroom = None if choix is None else choix == "oui" and form.get("jobroom") == "1"
    try:
        if choix == "oui" and not (semaine.strip("0") or mois.strip("0")):
            raise profil_mod.ProfilInvalide("un nombre de postulations par semaine ou par mois")
        profil_mod.enregistrer_recherche(form.get("objectif"), form.get("poste"), form.getlist("cantons"), rythme,
                                         form.get("civilite"), jobroom)
    except profil_mod.ProfilInvalide as e:
        return _page_accueil(request, "recherche", objectifs=profil_mod.OBJECTIFS, objectif=form.get("objectif") or "fixe",
                             civilite=form.get("civilite") or "", civilites=CIVILITES_ACCUEIL, aide_civilite=profil_mod.AIDE_CIVILITE,
                             rythme=choix or "non", semaine=semaine, mois=mois, jobroom=bool(jobroom),
                             poste=form.get("poste") or "", cantons_choisis=form.getlist("cantons"),
                             cantons=pays.CANTONS, romands=pays.CANTONS_ROMANDS,
                             msg="À compléter : %s." % str(e).removeprefix("à choisir : "), ok=False)
    return RedirectResponse("/bienvenue/sources", status_code=303)


@app.get("/bienvenue/sources", response_class=HTMLResponse)
def bienvenue_sources(request: Request):
    from ..sources.catalogue import SOCLE, socle_choisi
    if not profil_mod.en_accueil():
        return RedirectResponse("/", status_code=303)
    if not _recherche_faite():
        return RedirectResponse("/bienvenue/recherche", status_code=303)
    return _page_accueil(request, "sources", socle=SOCLE, choisis=socle_choisi())


@app.post("/bienvenue/sources", response_class=HTMLResponse)
async def bienvenue_sources_enregistrer(request: Request):
    form = await request.form()
    return await run_in_threadpool(_bienvenue_sources_enregistrer, request, form)


def _bienvenue_sources_enregistrer(request, form):
    from .. import premiere
    from ..sources.catalogue import SOCLE
    try:
        profil_mod.enregistrer_sources(form.getlist("sources"))
    except profil_mod.ProfilInvalide:
        return _page_accueil(request, "sources", socle=SOCLE, choisis=[], msg="Choisis au moins un site.", ok=False)
    premiere.lancer()                       # sans IA : elle tourne pendant l'étape suivante
    return RedirectResponse("/bienvenue/ia", status_code=303)


@app.get("/bienvenue/offres", response_class=HTMLResponse)
def bienvenue_offres(request: Request):
    from .. import premiere
    if not profil_mod.en_accueil():
        return RedirectResponse("/", status_code=303)
    from ..sources.catalogue import SOCLE, socle_choisi
    p = profil_mod.charger()
    if not _recherche_faite(p) or not _sources_faites(p):
        return RedirectResponse("/bienvenue", status_code=303)
    if premiere.etat()["etat"] == "aucune":
        premiere.lancer()
    e = premiere.etat()
    noms = [s["nom"] for s in SOCLE if s["id"] in socle_choisi()]
    return _page_accueil(request, "offres", premiere=e, offres_vues=e["etat"] == "finie",
                         sites=" et ".join([", ".join(noms[:-1]), noms[-1]]) if len(noms) > 1 else "".join(noms),
                         poste=profil_mod.postes_saisis(p)[0]["intitule"],
                         lieux=", ".join(profil_mod.lieux_cantons(p)))


@app.get("/bienvenue/offres/etat")
def bienvenue_offres_etat():
    from .. import premiere
    return {"etat": premiere.etat()["etat"]}


@app.post("/bienvenue/offres/relancer")
def bienvenue_offres_relancer():
    from .. import premiere
    premiere.lancer()
    return RedirectResponse("/bienvenue/offres", status_code=303)


@app.post("/bienvenue/terminer")
async def bienvenue_terminer(request: Request):
    form = await request.form()
    return await run_in_threadpool(_bienvenue_terminer, request, form)


def _bienvenue_terminer(request, form):
    suite = retour_sur(form.get("suite"))
    profil_mod.terminer_accueil()
    return RedirectResponse(suite, status_code=303)


# --- Connexion à l'IA dans une modale de la page --------------------------------------

@app.post("/ia/connexion/{fournisseur}/demarrer")
def ia_connexion_demarrer(fournisseur: str, nouvelle: bool = False):
    from .. import connexion_ia
    if fournisseur not in {f["id"] for f in moteur_mod.FOURNISSEURS}:
        return JSONResponse({"etat": "echec", "message": "fournisseur inconnu"}, status_code=404)
    e = _etat_vm(frais=True)                      # la connexion se fait dans la VM : elle doit tourner
    if e and e["etat"] != "arretee":              # (le bouton est grisé : ceci couvre une page restée ouverte)
        return JSONResponse({"etat": "echec", "message": message_vm(e)}, status_code=409)
    if e:                                         # arrêtée entre-temps : l'application la rallume elle-même
        from .. import vm
        vm.demarrer_en_arriere_plan()
        return JSONResponse({"etat": "echec", "message": "la machine virtuelle était arrêtée : elle redémarre "
                             "(une à deux minutes), puis « Réessayer »"}, status_code=409)
    autre = next((f for f in etats_fournisseurs() if f["id"] != fournisseur and f["etat"].get("connecte")), None)
    if autre:                                     # un seul fournisseur actif à la fois
        return JSONResponse({"etat": "echec", "message": "déconnecte d'abord %s : un seul fournisseur à la fois"
                             % autre["nom"]}, status_code=409)
    return connexion_ia.demarrer(fournisseur, nouvelle=nouvelle)       # nouvelle : « Réessayer »


@app.get("/ia/connexion/etat")
def ia_connexion_etat():
    from .. import connexion_ia
    e = connexion_ia.etat()
    if e.get("etat") == "connecte":
        oublier_etat_ia()                         # l'interface se rouvre tout de suite
        # Connecté, mais l'offre du compte n'ouvre pas la commande (offre gratuite) : la modale le dit.
        try:
            ia = etat_ia(e.get("fournisseur"))
        except Exception:
            ia = {}
        if ia.get("abonnement_insuffisant"):
            return dict(e, etat="echec", message=ia.get("message"))
    return e


@app.post("/ia/connexion/code")
def ia_connexion_code(code: str = Form(""), tentative: str = Form("")):
    from .. import connexion_ia
    return {"accepte": connexion_ia.envoyer_code(code, tentative or None), **connexion_ia.etat()}


@app.post("/ia/connexion/annuler")
def ia_connexion_annuler(tentative: str = Form("")):
    from .. import connexion_ia
    connexion_ia.annuler(tentative or None)
    return {"etat": "annulee", "tentative": tentative or None}


# La page « Fonctions » (fonctions.html) n'est pas dans la version 1 : son adresse, et celle de l'ancienne
# page « Interface et objectifs », mènent aux réglages. Sa seule option (preuves Job-Room) a sa page, /jobroom.
@app.get("/fonctions")
@app.get("/interface")
def fonctions_page():
    return RedirectResponse("/reglages", status_code=303)


@app.post("/premiers-pas/masquer")
def premiers_pas_masquer():
    profil_mod.masquer_premiers_pas()
    return RedirectResponse("/", status_code=303)


def _page_tache(request, tache, saisi=None, **ctx):
    t = profil_mod.TACHES[tache]
    p = profil_mod.charger()
    etapes = [profil_mod.etape(e) for e in t["etapes"]]
    pas = profil_mod.premiers_pas(p, ia_connectee=bool(etat_ia().get("connecte"))) if p.get(profil_mod.PREMIERS_PAS) else []
    rang = next((i for i, x in enumerate(pas) if x[0] == tache), None)
    return page(request, "premiers_pas.html", tache=tache, t=t, champs=_champs(etapes, p, saisi),
                regles=profil_mod.regles_au_choix(), rang=rang, total=len(pas), **_ctx_champs(), **ctx)


@app.get("/premiers-pas/{tache}", response_class=HTMLResponse)
def premiers_pas_tache(request: Request, tache: str):
    if tache not in profil_mod.TACHES:
        return RedirectResponse("/", status_code=303)
    if tache == "dossier":                       # Ton parcours : toujours l'entretien, sans formulaire
        return page_parcours(request)
    if profil_mod.TACHES[tache].get("entretien") and request.query_params.get("formulaire") != "1":
        return page_criteres(request)
    return _page_tache(request, tache)


# --- Ton parcours et ce qui compte : entretiens guidés par l'IA (parcours.py) ----------------


def _rang_tache(tache):
    p = profil_mod.charger()
    pas = profil_mod.premiers_pas(p, ia_connectee=ia_connectee()) if p.get(profil_mod.PREMIERS_PAS) else []
    return next((i for i, x in enumerate(pas) if x[0] == tache), None), len(pas)


def _refus_ia(e):
    return JSONResponse({"ok": False, "erreur": str(e)}, status_code=200)


def _venu_de(request):
    """D'où l'on est arrivé sur Ton parcours (`?de=`), parmi les pages connues : le lien de retour y ramène."""
    de = request.query_params.get("de", "")
    return de if de in RETOURS_PARCOURS else ""


# Le retour en haut de Ton parcours nomme la page d'où l'on vient ; sans indication, le tableau de bord.
RETOURS_PARCOURS = {"": {"href": "/#premiers-pas", "nom": "Tableau de bord"},
                    "reglages": {"href": "/reglages/parcours", "nom": "Réglages"}}


@app.get("/parcours", response_class=HTMLResponse)
def page_parcours(request: Request):
    reg = parcours.ouvrir()
    try:
        rang, total = _rang_tache("dossier")
        de = _venu_de(request)
        return page(request, "parcours.html", arbre=parcours.arbre(reg), entretien=parcours.etat_entretien(reg),
                    nb_elements=len(parcours.elements(reg)),
                    vide=parcours.vide(reg), cv=parcours.documents(reg), genres=parcours.GENRES,
                    cadres=parcours.CADRES, ia=ia_connectee(), rang=rang, total=total,
                    t=profil_mod.TACHES["dossier"], de=de, retour=RETOURS_PARCOURS[de],
                    suite="?de=" + de if de else "")
    finally:
        reg.cx.close()


@app.post("/parcours/importer")
async def parcours_importer(request: Request):
    form = await request.form()
    fichier, colle = form.get("fichier"), (form.get("texte") or "").strip()
    try:
        if fichier is not None and getattr(fichier, "filename", ""):
            contenu = await fichier.read()
            texte, nom = await run_in_threadpool(parcours.texte_du_fichier, fichier.filename, contenu), fichier.filename
        elif colle:
            texte, nom = await run_in_threadpool(parcours.texte_du_fichier, "", colle), "CV collé"
        else:
            raise parcours.ParcoursInvalide("choisis ton CV ou colle son texte")
    except parcours.ParcoursInvalide as e:
        return _refus_ia(e)

    def importer():
        reg = parcours.ouvrir()
        try:
            return parcours.importer_cv(reg, texte, nom)
        finally:
            reg.cx.close()
    try:
        bilan = await run_in_threadpool(importer)
    except (parcours.ParcoursInvalide, moteur_mod.MoteurImpossible) as e:
        return _refus_ia(e)
    return JSONResponse({"ok": True, **bilan})


@app.post("/parcours/repondre")
def parcours_repondre(reponse: str = Form("")):
    reg = parcours.ouvrir()
    try:
        return JSONResponse({"ok": True, **parcours.repondre(reg, reponse)})
    except (parcours.ParcoursInvalide, moteur_mod.MoteurImpossible) as e:
        return _refus_ia(e)
    finally:
        reg.cx.close()


def _sur_parcours(request, action, msg=None, ancre="#base"):
    """Une action sur le parcours, puis retour à la page : #base revient à la base (sur la page, ou dans son
    volet pendant l'entretien), #element-N à l'élément qu'on vient de corriger ou d'ajouter, #entretien à
    l'entretien. `ancre` peut être une fonction du résultat de l'action (l'identifiant d'un ajout)."""
    reg = parcours.ouvrir()
    try:
        resultat = action(reg)
    except parcours.ParcoursInvalide as e:
        return RedirectResponse(_adresse_parcours(request, msg="À corriger : %s." % e), status_code=303)
    finally:
        reg.cx.close()
    if callable(ancre):
        ancre = ancre(resultat)
    return RedirectResponse(_adresse_parcours(request, msg=msg, ok=bool(msg)) + ancre, status_code=303)


def _adresse_parcours(request, msg=None, ok=False):
    """/parcours, en gardant la page d'où l'on vient (`de`) pour le lien de retour."""
    de = _venu_de(request)
    q = (["de=" + de] if de else []) + (["msg=" + quote(msg)] if msg else []) + (["ok=1"] if ok else [])
    return "/parcours" + ("?" + "&".join(q) if q else "")


@app.post("/parcours/passer")
def parcours_passer(request: Request):
    return _sur_parcours(request, parcours.passer, ancre="#entretien")


@app.post("/parcours/ajouter")
async def parcours_ajouter(request: Request):
    f = await request.form()
    return await run_in_threadpool(_parcours_ajouter, request, f)


def _parcours_ajouter(request, f):
    """L'ajout fait dans la salle (/parcours/ajout). Un poste ou un engagement enchaîne sur son entretien, sauf
    si la case « Ajouter sans entretien » est cochée ; le reste revient à la base, sur l'élément ajouté. Un refus
    ramène à la question, avec le genre choisi."""
    genre = f.get("genre", "")
    entretien = not f.get("sans_entretien")
    parent = int(f["parent"]) if (f.get("parent") or "").isdigit() else None
    champs = {k: f.get(k, "") for k in parcours.CHAMPS if k != "titre"}
    reg = parcours.ouvrir()
    try:
        ident = parcours.ajouter_en_entretien(reg, genre, f.get("titre", ""), parent=parent, entretien=entretien,
                                              **champs)
    except parcours.ParcoursInvalide as e:
        de = _venu_de(request)
        q = ["genre=" + quote(genre)] + (["de=" + de] if de else []) + ["msg=" + quote("À corriger : %s." % e)]
        return RedirectResponse("/parcours/ajout?" + "&".join(q) + "#entretien", status_code=303)
    finally:
        reg.cx.close()
    if genre in parcours.CADRES and entretien:
        return RedirectResponse(_adresse_parcours(request) + "#entretien", status_code=303)
    return RedirectResponse(_adresse_parcours(request, msg="Ajouté à ta base.", ok=True) + "#element-%d" % ident,
                            status_code=303)


@app.get("/parcours/ajout", response_class=HTMLResponse)
def page_parcours_ajout(request: Request):
    """Ajouter un élément dans la salle de l'entretien : le genre à cliquer, puis ses champs, dans le fil."""
    reg = parcours.ouvrir()
    try:
        genre = request.query_params.get("genre", "")
        genre = genre if genre in parcours.GENRES else ""
        de = _venu_de(request)
        # Base vide : pas de CV importé, la base se construit ici en conversation (question de départ à part).
        vide = parcours.vide(reg)
        return page(request, "parcours_ajout.html", genre=genre, genres=parcours.GENRES, cadres=parcours.CADRES,
                    sous=parcours.SOUS, champs=parcours.champs_ajout(genre), arbre=parcours.arbre(reg), vide=vide,
                    question=parcours.QUESTION_SANS_CV if vide else parcours.QUESTION_AJOUT,
                    question_champs=parcours.QUESTIONS_CHAMPS.get(genre, ""),
                    de=de, suite="?de=" + de if de else "")
    finally:
        reg.cx.close()


@app.post("/parcours/{ident}/modifier")
async def parcours_modifier(request: Request, ident: int):
    f = await request.form()
    return await run_in_threadpool(_parcours_modifier, request, ident, f)


def _parcours_modifier(request, ident: int, f):
    return _sur_parcours(request, lambda reg: parcours.modifier(reg, ident, **{k: f[k] for k in parcours.CHAMPS if k in f}),
                         "Enregistré.", ancre="#element-%d" % ident)


@app.post("/parcours/{ident}/retirer")
def parcours_retirer(request: Request, ident: int):
    return _sur_parcours(request, lambda reg: parcours.retirer(reg, ident), "Retiré.")


@app.post("/parcours/{ident}/reprendre")
def parcours_reprendre(request: Request, ident: int):
    return _sur_parcours(request, lambda reg: parcours.reprendre(reg, ident), ancre="#entretien")


@app.post("/parcours/vider")
def parcours_vider(request: Request, confirmer: str = Form("")):
    if confirmer != "oui":
        return RedirectResponse(_adresse_parcours(request), status_code=303)
    return _sur_parcours(request, parcours.vider, "Parcours vidé : tu peux importer un CV.", ancre="")


def _defauts_criteres(p):
    """Ce que les champs du questionnaire reprennent du profil quand ils n'ont pas encore de réponse."""
    o = profil_mod.objectifs_rythme()
    return {"ville": profil_mod.identite(p).get("ville", ""), "semaine": o["semaine"] or "", "mois": o["mois"] or ""}


def _union(*listes):
    return list(dict.fromkeys(x for liste in listes for x in liste or [] if x))


def page_criteres(request: Request, msg=None, ok=None):
    """Ce qui compte pour toi : le questionnaire (ce_qui_compte.py), une question à la fois dans le fil,
    et la proposition entière dans le volet, à relire avant d'enregistrer."""
    reg = parcours.ouvrir()
    try:
        p = profil_mod.charger()
        etat = ce_qui_compte.etat(reg, modifier=request.query_params.get("modifier"), p=p)
        actuel = {"criteres": profil_mod.criteres_structures(p),
                  "activites": profil_mod.lire(p, "evaluation.activites") or [],
                  "interet": profil_mod.lire(p, "evaluation.interet") or "",
                  "regles": profil_mod.effectif("exclusions.regles", p),
                  "mots_titre": profil_mod.lire(p, "exclusions.mots_titre") or [], **profil_mod.objectifs_rythme()}
        # Déjà enregistrées : les réponses sont celles du profil (etat) et le pré-tri reste le sien.
        prop = ce_qui_compte.proposition(etat["reponses"], p, regles=not etat["enregistre"]) if etat["commence"] else None
        ctx = etat["contexte"] or {}
        criteres = prop["criteres"] if prop and prop["lignes"] else actuel["criteres"]
        activites = prop["activites"] if prop and prop["activites"] is not None else actuel["activites"]
        angles = profil_mod.lire(p, "evaluation.angles") or ctx.get("angles") or []
        mots = prop["mots_titre"] if prop else actuel["mots_titre"]
        contenu = ce_qui_compte.resolue(ce_qui_compte.PAR_CLE["contenu"], ctx)
        valeurs = {
            "criteres": criteres, "lignes": profil_mod.lignes_criteres(criteres),
            "activites": activites, "interet": prop["interet_texte"] if prop and prop["interet_texte"] is not None
            else actuel["interet"],
            "angles": angles,
            "differenciateur": ctx.get("differenciateur") or profil_mod.lire(p, "dossier.differenciateur") or "",
            "regles": prop["regles"] if prop else actuel["regles"],
            "mots_titre": mots,
            "semaine": prop["semaine"] if prop else actuel["semaine"],
            "mois": prop["mois"] if prop else actuel["mois"],
        }
        # Les options des listes à pilules : ce qui est retenu, plus ce qu'on peut cocher en plus (exemples des
        # questions, angles du profil et de l'IA, mots que le profil écartait jusqu'ici).
        options = {
            "activites": _union(activites, [v for v, _ in contenu.get("choix", [])]),
            "angles": _union(angles, ctx.get("angles") or [], profil_mod.lire(p, "evaluation.angles") or []),
            "mots_titre": _union(mots, actuel["mots_titre"]),
        }
        # Ce que les réponses changent par rapport au profil : signalé dans le volet et résumé en fin de fil.
        changes = {
            "gardees": [i for i in actuel["regles"] if i not in valeurs["regles"]],
            "ecartees": [i for i in valeurs["regles"] if i not in actuel["regles"]],
            "mots_titre": valeurs["mots_titre"] != actuel["mots_titre"],
            "semaine": valeurs["semaine"] != actuel["semaine"], "mois": valeurs["mois"] != actuel["mois"],
        }
        defauts = _defauts_criteres(p)
        rang, total = _rang_tache("criteres")
        extra = {k: v for k, v in (("msg", msg), ("ok", ok)) if v is not None}
        ia = ia_connectee()
        return page(request, "criteres_entretien.html", etat=etat, valeurs=valeurs, options=options, changes=changes,
                    ia=ia, prop=prop, criteres_def=profil_mod.CRITERES,
                    defauts=defauts, preparer=ia and etat["contexte"] is None,
                    enregistre=request.query_params.get("enregistre") == "1" or (prop is not None and etat["termine"]
                               and prop["criteres"] == actuel["criteres"]),
                    regles=profil_mod.regles_au_choix(), parcours_vide=parcours.vide(reg),
                    rang=rang, total=total, t=profil_mod.TACHES["criteres"], **extra)
    finally:
        reg.cx.close()


@app.post("/criteres/repondre")
async def criteres_repondre(request: Request):
    form = await request.form()
    return await run_in_threadpool(_criteres_repondre, request, form)


def _criteres_repondre(request, form):
    cle = form.get("cle", "")
    champs = {k[len("champ."):]: v for k, v in form.items() if k.startswith("champ.")}
    reg = parcours.ouvrir()
    try:
        deja_enregistre = bool(ce_qui_compte.reponses(reg).get(ce_qui_compte.ENREGISTRE))
        ce_qui_compte.repondre(reg, cle, form.getlist("choix"), champs, passer=form.get("passer") == "1")
        if not ce_qui_compte.etat(reg)["termine"]:
            return RedirectResponse("/premiers-pas/criteres#entretien", status_code=303)
        # Dernière réponse : tout est enregistré. Une réponse modifiée une fois les réponses enregistrées :
        # seulement ce qu'elle commande (le reste a pu changer depuis, dans les réglages). Avant l'écran de succès.
        try:
            ce_qui_compte.enregistrer(reg, cle if deja_enregistre else None)
        except profil_mod.ProfilInvalide as e:
            return RedirectResponse("/premiers-pas/criteres?msg=%s" % quote("Pas encore enregistré : %s." % e), status_code=303)
        return RedirectResponse("/premiers-pas/criteres?ok=1&enregistre=1", status_code=303)
    except ce_qui_compte.ReponseInvalide as e:
        return RedirectResponse("/premiers-pas/criteres?modifier=%s&msg=%s#entretien" % (quote(cle), quote("À compléter : %s." % e)),
                                status_code=303)
    finally:
        reg.cx.close()


@app.post("/criteres/preparer")
def criteres_preparer():
    """Le seul appel à l'IA du questionnaire : des exemples adaptés au poste, les angles, le différenciateur."""
    reg = parcours.ouvrir()
    try:
        ce_qui_compte.preparer(reg)
        return JSONResponse({"ok": True})
    except moteur_mod.MoteurImpossible as e:
        return _refus_ia(e)
    finally:
        reg.cx.close()


@app.post("/criteres/recommencer")
def criteres_recommencer():
    reg = parcours.ouvrir()
    try:
        ce_qui_compte.recommencer(reg)
    finally:
        reg.cx.close()
    return RedirectResponse("/premiers-pas/criteres", status_code=303)


@app.post("/premiers-pas/{tache}", response_class=HTMLResponse)
async def premiers_pas_enregistrer(request: Request, tache: str):
    form = await request.form()
    return await run_in_threadpool(_premiers_pas_enregistrer, request, tache, form)


def _premiers_pas_enregistrer(request, tache: str, form):
    if tache not in profil_mod.TACHES:
        return RedirectResponse("/", status_code=303)
    try:
        for e in profil_mod.TACHES[tache]["etapes"]:
            profil_mod.enregistrer(e, form)
        if "dossier.differenciateur" in form:            # proposé par l'entretien « Ce qui compte pour toi »
            profil_mod.poser_valeur("dossier.differenciateur", form.get("dossier.differenciateur"))
        # L'entretien nourrit aussi le pré-tri et les objectifs : seulement si le volet les a envoyés
        # (sans eux, une absence de cases cochées désactiverait toutes les règles).
        if form.get("pretri") == "1":
            profil_mod.enregistrer("pretri", form)
        if form.get("objectifs") == "1":
            profil_mod.enregistrer_objectifs(form.get("objectifs.semaine_min", ""), form.get("objectifs.mois_min", ""))
    except profil_mod.ProfilInvalide as e:
        if form.get("entretien") == "1":
            return page_criteres(request, msg="À corriger : %s." % e, ok=False)
        saisi = {k: "\n".join(form.getlist(k)) for k in form.keys()}
        return _page_tache(request, tache, saisi=saisi, msg="À corriger : %s." % e, ok=False)
    return RedirectResponse("/?msg=%s&ok=1#premiers-pas" % quote("%s : enregistré." % profil_mod.TACHES[tache]["titre"]),
                            status_code=303)




@app.get("/profil", response_class=HTMLResponse)
def profil_debut(request: Request):
    """Ma recherche : la liste de ses étapes, chacune ouvrant sa page (comme la page Réglages)."""
    return page(request, "profil_etapes.html", etapes=profil_mod.etapes())


@app.get("/profil/{ident}", response_class=HTMLResponse)
def profil_page(request: Request, ident: str):
    if profil_mod.etape(ident) is None:
        return RedirectResponse("/profil", status_code=303)
    return _page_profil(request, ident)


@app.post("/profil/terminer")
def profil_terminer(request: Request):
    try:
        profil_mod.terminer_accueil()
    except profil_mod.ProfilInvalide as e:
        return RedirectResponse("/profil?msg=%s" % quote("À compléter avant de commencer : %s." % e), status_code=303)
    return RedirectResponse("/?msg=%s&ok=1" % quote("Profil enregistré. Bienvenue !"), status_code=303)


@app.post("/profil/{ident}/reprendre")
def profil_reprendre(ident: str):
    """Formation, certifications ou langues : ajoute celles du parcours qui manquent (CV importé avant l'onglet)."""
    genre = _GENRE_ONGLET.get(ident)
    if genre is None:
        return RedirectResponse("/profil", status_code=303)
    n = profil_mod.completer_depuis_cv(_elements_cv(genre)).get(genre, 0)
    msg = "%d %s ajoutée%s depuis ton parcours." % (n, profil_mod.NOMS_LISTES_CV[genre][n > 1], "s" if n > 1 else "") \
        if n else "Rien à ajouter."
    return RedirectResponse("/profil/%s?msg=%s&ok=1" % (ident, quote(msg)), status_code=303)


@app.post("/profil/{ident}", response_class=HTMLResponse)
async def profil_enregistrer(request: Request, ident: str):
    form = await request.form()
    return await run_in_threadpool(_profil_enregistrer, request, ident, form)


def _profil_enregistrer(request, ident: str, form):
    avant = profil_mod.criteres_structures() if ident == "criteres" else None
    try:
        profil_mod.enregistrer(ident, form)
    except profil_mod.ProfilInvalide as e:
        if profil_mod.etape(ident) is None:
            return RedirectResponse("/profil", status_code=303)
        saisi = {k: "\n".join(form.getlist(k)) for k in form.keys()}      # cases cochées : une par ligne
        return _page_profil(request, ident, saisi=saisi, msg="À corriger : %s." % e, ok=False)
    msg = "Enregistré."
    if ident == "criteres" and _pretri_selon_criteres(avant):
        msg = "Enregistré ; le tri du matin suit tes critères."
    return RedirectResponse("/profil/%s?msg=%s&ok=1" % (ident, quote(msg)), status_code=303)   # l'onglet reste ouvert


def _pretri_selon_criteres(avant):
    """Après Réglages › Critères : le taux, les contrats et les langues qui ont changé commandent les règles du
    pré-tri, comme dans le questionnaire. Rend vrai si une règle a changé."""
    p = profil_mod.charger()
    actives = profil_mod.effectif("exclusions.regles", p)
    regles = ce_qui_compte.critere_vers_pretri(avant, profil_mod.criteres_structures(p), actives)
    if regles == list(actives):
        return False
    profil_mod.enregistrer("pretri", {"exclusions.regles": " ".join(regles),
                                      "exclusions.mots_titre": "\n".join(profil_mod.lire(p, "exclusions.mots_titre") or [])})
    return True


# --- Actions --------------------------------------------------------------------


@app.post("/relances/reporter")
async def relances_reporter(request: Request):
    form = await request.form()
    return await run_in_threadpool(_relances_reporter, form)


def _relances_reporter(form):
    """Toutes les relances dues reviennent plus tard d'un coup (une action « reporter » chacune, tracée),
    pour repartir de zéro quand on ne sait plus où on en est."""
    reg = _reg()
    n, refus, au = 0, [], ""
    try:
        for f in followups.relances(reg)["dues"]:
            try:
                msg = actions.appliquer(reg, f["empreinte"], "reporter", {"jours": form.get("jours") or "7"})
                n, au = n + 1, msg.rpartition(" au ")[2]
            except actions.ActionRefusee as e:
                refus.append("%s : %s" % (f.get("entreprise"), e))
    finally:
        reg.fermer()
    fait = ("1 relance reportée" if n == 1 else "%d relances reportées" % n) + (" au %s" % au if n else "")
    if refus:
        return _vers("/?ensuite=1", "/", "%s ; refusées : %s" % (fait, "; ".join(refus)), False, "relances")
    return _vers("/?ensuite=1", "/", fait if n else "Aucune relance due", True, "relances")


@app.post("/action")
async def action(request: Request):
    form = await request.form()
    return await run_in_threadpool(_action, request, form)


def _action(request, form):
    emp, type_ = form.get("empreinte", ""), form.get("type", "")
    retour = retour_sur(form.get("retour"))
    donnees = {k: form.get(k) for k in ("note", "date", "canal", "motif", "prochaine", "jours", "entreprise", "rue",
                                     "numero", "npa", "ville") if form.get(k)}
    donnees["raisons"] = form.getlist("raisons")
    en_json = "application/json" in request.headers.get("accept", "")
    p = profil_mod.charger()
    if type_ in ("go", "pasgo", "attendre") and not profil_mod.peut_trancher(p):
        msg = "Renseigne d'abord ton parcours et ce qui compte pour toi."
        if en_json:
            return JSONResponse({"ok": False, "msg": msg})
        return _vers(retour.split("#")[0], "/", msg, False)
    if type_ in ("go", "candidature") and profil_mod.progressif(p) and \
            not profil_mod.fonctions(p, ia_connectee())["postuler"]:
        manque = profil_mod.fonctions(p, ia_connectee())["manque"]["postuler"]
        msg = "Pour postuler, il reste : %s." % ", ".join(l[:1].lower() + l[1:] for _, l, _ in manque)
        if en_json:
            return JSONResponse({"ok": False, "msg": msg})
        return _vers(retour.split("#")[0], "/", msg, False)
    reg, jobroom_ouvert = _reg(), False
    try:
        msg, ok = actions.appliquer(reg, emp, type_, donnees), True
        if type_ == "postuler":
            msg = ("Formulaire officiel ouvert dans ton navigateur : télécharge les fichiers du dossier, "
                   "relis-les, joins-les, puis « Marquer envoyée » ici.")
        if type_ == "candidature":
            dossier.mettre_a_date(reg, emp)        # la lettre prend la date d'envoi, et la garde
            from .. import agent_claude
            tache = agent_claude.apres_envoi(reg, emp)
            etat = (agent_claude.lire(reg, tache) or {}).get("etat") if tache else None
            if etat == "en_file":
                msg += " · preuve Job-Room : la saisie attend que le navigateur se libère"
            elif etat in ("en_cours", "connexion"):
                msg += (" · Job-Room s'ouvre ci-dessous sur sa page de connexion : connecte-toi, la saisie continue "
                        "en arrière-plan et un message t'avertit à la fin")
                jobroom_ouvert = True
            elif profil_mod.option("jobroom"):
                msg += " · preuve Job-Room à saisir : « Saisir dans Job-Room » sur Aujourd'hui"
        produit = False
        if type_ == "go" and not (reg.get(emp) or {}).get("cv_genere"):
            try:
                dossier.produire_en_tache(emp, reg)     # le dossier démarre tout de suite (et cherche l'adresse)
                msg += " · dossier en file d'attente : il se prépare dès que l'IA est prête (notification à la fin)"
                produit = True
            except evaluation.EvaluationImpossible as e:
                msg += " · dossier impossible : %s" % e        # le Go, lui, est enregistré
        if type_ == "go" and not produit:
            from .. import adresses
            adresses.renseigner_en_tache(emp)           # l'adresse de l'employeur, pour la lettre
    except actions.ActionRefusee as e:
        msg, ok = "Refusé : %s" % e, False
    finally:
        reg.fermer()
    if en_json:
        return JSONResponse({"ok": ok, "msg": msg})
    if jobroom_ouvert:                          # la connexion à Job-Room se fait tout de suite, dans « Navigateur »
        return _vers("/navigateur?site=jobroom", "/", msg, True)
    base, _, ancre = retour.partition("#")
    sep = "&" if "?" in base else "?"
    return RedirectResponse("%s%smsg=%s&ok=%d%s" % (base, sep, quote(msg), int(ok),
                                                     "#" + ancre if ancre else ""), status_code=303)


# --- Connexion depuis le téléphone ---------------------------------------------


def page_connexion(request, erreur):
    """Hors authentification : ni menu, ni notifications, ni bandeau, aucune donnée de la base ou du
    profil ; seulement la marque (gabarit de l'accueil) et le formulaire. Ne passe pas par `page()`."""
    return tpl.TemplateResponse(request, "connexion.html", {
        "erreur": erreur, "accueil": True, "nav": "/connexion", "msg": None, "ok": False, "dans_reglages": False,
        "profil_manquants": [], "a_configurer": [], "notifs": {"liste": [], "nouvelles": 0, "dernier": 0}})


@app.get("/connexion", response_class=HTMLResponse)
def connexion(request: Request):
    return page_connexion(request, erreur=False)


@app.post("/connexion")
def connexion_post(request: Request, jeton_saisi: str = Form("")):
    if not jeton_valide(jeton_saisi):
        return page_connexion(request, erreur=True)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(COOKIE, jeton(), max_age=90 * 86400, httponly=True, samesite="strict")
    return r


# L'entrée de l'enveloppe (superviseur.py) : elle demande, avec le jeton, un code à usage unique valable deux
# minutes, puis ouvre /entree?code=… dans sa vue web, qui reçoit le cookie du jeton sans que l'enveloppe ait à
# poser de cookie elle-même (WebView2, WebKitGTK). Le code ne sert qu'une fois ; il ne vaut jamais le jeton.
_CODES_ENTREE = {}
DUREE_CODE_ENTREE = 120


@app.post("/api/entree")
def api_entree():
    import secrets
    import time
    maintenant_s = time.monotonic()
    for c, fin in list(_CODES_ENTREE.items()):
        if fin < maintenant_s:
            _CODES_ENTREE.pop(c, None)
    code = secrets.token_urlsafe(24)
    _CODES_ENTREE[code] = maintenant_s + DUREE_CODE_ENTREE
    return {"code": code}


@app.get("/entree")
def entree(request: Request, code: str = "", suivant: str = "/"):
    import time
    fin = _CODES_ENTREE.pop(code, None) if code else None
    if fin is None or fin < time.monotonic():
        return RedirectResponse("/connexion", status_code=303)
    r = RedirectResponse(retour_sur(suivant), status_code=303)
    r.set_cookie(COOKIE, jeton(), httponly=True, samesite="strict")     # le temps de la session de la vue web
    return r
