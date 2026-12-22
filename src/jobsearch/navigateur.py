"""Pré-remplissage dans Chrome : formulaire de l'employeur, preuve Job-Room.

Tourne dans la machine virtuelle (preremplir_vm.py), dans son Chrome, celui que la personne
voit dans la fenêtre « Navigateur » de l'application : elle s'y connecte une fois à Job-Room
et aux portails des employeurs, les sessions restent dans le profil de la VM (le même que
celui des sessions Claude). La plateforme ouvre son propre onglet, remplit ce qu'elle
reconnaît et affiche en haut de la page ce qui est fait et ce qui reste. Elle continue à
remplir au fil des étapes (portails en plusieurs pages) jusqu'à ce que la personne ferme
l'onglet, que l'envoi soit constaté ou que le temps imparti soit écoulé.

Une tâche terminée ferme toujours ses onglets : celui qu'elle a ouvert, ceux que ses pages ont
ouverts et tout onglet apparu pendant qu'elle tenait Chrome (une connexion faite dans un autre
onglet). Chrome reste ouvert, sur un onglet vide s'il n'en reste aucun : sous Linux, il quitte
avec sa dernière fenêtre. Seule exception : une saisie Job-Room qui a sauvegardé des preuves laisse
la liste de Job-Room ouverte, pour que la personne les contrôle. Les sessions d'IA ont la même règle, appliquée par mcp_vm.py à la fin
de la session (`onglets_ouverts`, `fermer_onglets_depuis`).

Ce qu'elle ne fait jamais : cliquer Envoyer, Soumettre ou Postuler (seule exception, choisie par la
personne : « Sauvegarder » sur une preuve Job-Room complète, une fois, avec les gardes contre les
doublons de saisir_lot, puis la liste à contrôler ; l'envoi du formulaire du mois à l'ORP reste à elle) ; cocher un consentement ou une case ; toucher un champ de mot de
passe ; créer un compte ; résoudre un captcha. Les champs se remplissent sans
recevoir le focus (le gestionnaire de mots de passe ouvre sinon une
fenêtre qui bloque la page, constat de la fiche « Envoi assisté »). Le seul
bouton cliqué est le refus des cookies non essentiels.
"""

import datetime as dt
import re
import time
import unicodedata
from pathlib import Path

from . import hote
from .config import DATA

PORT_DEVTOOLS = 9222                # le Chrome de la VM (vm.py), sur 127.0.0.1 de la VM
DUREE_MAX_S = 45 * 60
FERMETURE_APRES_S = 8              # le temps de lire le dernier bandeau, puis les onglets de la tâche se ferment
JOBROOM = "https://www.job-room.ch/"

# Clé de valeur → motif cherché dans l'étiquette, le nom, l'identifiant, le placeholder…
# L'ordre compte : la première règle qui correspond l'emporte.
REGLES = [
    ("email", r"e-?mail|courriel|mail address"),
    ("telephone", r"phone|t[ée]l[ée]phone|mobile|portable|natel|telefon"),
    ("linkedin", r"linkedin"),
    ("site", r"website|site web|site internet|portfolio|homepage|url personnelle"),
    ("prenom", r"first.?name|given.?name|pr[ée]nom|vorname|forename"),
    ("nom", r"last.?name|family.?name|surname|nom de famille|nachname|^nom\b|\bnom$"),
    ("nom_complet", r"full.?name|nom complet|^name$|^your name"),
    ("adresse", r"street|\brue\b|adresse|address(?! e-?mail)|strasse|stra[ßs]e"),
    ("npa", r"zip|postal|post.?code|\bnpa\b|code postal|\bplz\b"),
    ("ville", r"\bcity\b|ville|localit[ée]|\bort\b|town"),
    ("pays", r"country|pays|\bland\b"),
    ("nationalite", r"nationalit|citizenship|staatsangeh"),
    ("disponibilite", r"availab|disponibilit|notice period|pr[ée]avis|start.?date|entr[ée]e en fonction|k[üu]ndigungsfrist"),
    ("salaire", r"salary|salaire|pr[ée]tention|r[ée]mun[ée]ration|compensation|lohn|gehalt"),
    ("lettre", r"cover.?letter|lettre de motivation|anschreiben|motivationsschreiben"),
    ("motivation", r"motivation|why .*(us|join|role|apply)|pourquoi|message"),
]
PAYS = ["Suisse", "Switzerland", "Schweiz", "Svizzera", "CH"]

_JS_REMPLIR = r"""
([valeurs, regles, pays]) => {
  const rapport = {remplis: [], restants: [], mdp: false, captcha: false, fichiers: []};
  const norm = t => (t || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\s+/g, " ").trim();
  const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
  const description = el => {
    const morceaux = [];
    if (el.labels) for (const l of el.labels) morceaux.push(l.innerText);
    const lb = el.getAttribute("aria-labelledby");
    if (lb) for (const id of lb.split(/\s+/)) { const x = document.getElementById(id); if (x) morceaux.push(x.innerText); }
    for (const a of ["aria-label", "name", "id", "placeholder", "autocomplete", "data-automation-id", "title"])
      if (el.getAttribute(a)) morceaux.push(el.getAttribute(a));
    const bloc = el.closest("[class*=field], [class*=Field], [class*=form-group], [class*=question], fieldset, li, td");
    if (bloc && morceaux.join("").length < 3) morceaux.push((bloc.innerText || "").slice(0, 120));
    return norm(morceaux.join(" | "));
  };
  // Titre de la section où se trouve le champ (« Ajouter votre CV », « Autres documents ») :
  // le titre le plus proche qui le précède, en remontant les conteneurs.
  const section = el => {
    let n = el;
    for (let i = 0; i < 8 && n; i++) {
      n = n.parentElement;
      if (!n) break;
      const titres = [...n.querySelectorAll("h1,h2,h3,h4,h5,legend,[class*=title],[class*=Title],[class*=heading],[class*=Heading]")]
        .filter(h => h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING);
      if (titres.length) return norm(titres[titres.length - 1].innerText).slice(0, 80);
    }
    return "";
  };
  if (document.querySelector("input[type=password]")) rapport.mdp = true;
  if (document.querySelector("iframe[src*=recaptcha], iframe[src*=hcaptcha], .g-recaptcha, .h-captcha, iframe[title*=captcha i]")) rapport.captcha = true;
  const poser = (el, v) => {
    if (el.tagName === "SELECT") {
      const voulus = (Array.isArray(v) ? v : [v]).map(norm);
      const opt = [...el.options].find(o => voulus.some(x => x && (norm(o.text) === x || norm(o.value) === x)))
               || [...el.options].find(o => voulus.some(x => x && x.length > 2 && norm(o.text).includes(x)));
      if (!opt) return false;
      el.value = opt.value;
    } else {
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
    }
    for (const t of ["input", "change", "blur"]) el.dispatchEvent(new Event(t, {bubbles: true}));
    return true;
  };
  // Lettre trop longue pour le champ : salutation, demande d'entretien, formule finale et nom gardés, les
  // paragraphes du milieu retirés en partant de la fin ; à défaut, coupée à la dernière phrase entière.
  const raccourcir = (v, max) => {
    const p = v.split(/\n\n+/);
    while (p.length > 4 && p.join("\n\n").length > max) p.splice(p.length - 4, 1);
    let t = p.join("\n\n");
    if (t.length > max) { t = t.slice(0, max); const f = Math.max(t.lastIndexOf(". "), t.lastIndexOf(".\n")); if (f > max / 2) t = t.slice(0, f + 1); }
    return t;
  };
  const champs = document.querySelectorAll("input:not([type=hidden]):not([type=password]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=submit]):not([type=button]):not([type=image]):not([type=search]), textarea, select");
  for (const el of champs) {
    if (el.disabled || el.readOnly || !visible(el) || el.dataset.jobsearch) continue;
    const d = description(el);
    const deja = el.tagName === "SELECT" ? (el.selectedIndex > 0 && norm(el.options[el.selectedIndex].text) !== "") : el.value;
    let cle = null;
    for (const [k, motif] of regles) { if (new RegExp(motif, "i").test(d)) { cle = k; break; } }
    if (el.type === "email") cle = "email";
    if (el.type === "tel") cle = "telephone";
    if (cle === "lettre" && el.tagName !== "TEXTAREA") cle = null;
    if (cle === "motivation" && el.tagName !== "TEXTAREA") cle = null;
    if (!cle || deja) {
      if (!deja && (el.required || el.getAttribute("aria-required") === "true")) rapport.restants.push(d.slice(0, 60) || el.tagName.toLowerCase());
      continue;
    }
    let v = cle === "pays" ? pays : valeurs[cle];
    if (!v) { if (el.required) rapport.restants.push(d.slice(0, 60)); continue; }
    if (cle === "motivation" && el.maxLength > 0 && v.length > el.maxLength) v = v.slice(0, el.maxLength);
    if (cle === "lettre" && el.maxLength > 0 && v.length > el.maxLength) {
      v = raccourcir(v, el.maxLength);
      rapport.restants.push("lettre raccourcie à " + el.maxLength + " caractères : à relire");
    }
    if (poser(el, v)) { el.dataset.jobsearch = cle; el.style.outline = "2px solid #008254"; rapport.remplis.push(cle); }
  }
  const fichiers = document.querySelectorAll("input[type=file]");
  fichiers.forEach((el, i) => {
    rapport.fichiers.push({index: i, section: section(el), description: description(el), seul: fichiers.length === 1,
                           accepte: el.accept || "", fait: !!el.dataset.jobsearch, rempli: el.files && el.files.length > 0});
  });
  return rapport;
}
"""

_JS_BANDEAU = r"""
([titre, lignes, couleur]) => {
  let b = document.getElementById("jobsearch-bandeau");
  if (!b) {
    b = document.createElement("div"); b.id = "jobsearch-bandeau";
    // En bas à droite, compact, repliable d'un clic : il ne doit pas gêner la navigation.
    b.style.cssText = "position:fixed;bottom:12px;right:12px;z-index:2147483647;max-width:320px;max-height:45vh;overflow:auto;" +
      "font:12px/1.4 -apple-system,sans-serif;background:rgba(255,255,255,.97);color:#1c2326;border:2px solid #008254;" +
      "border-radius:10px;padding:8px 10px;box-shadow:0 4px 18px rgba(0,0,0,.18);cursor:pointer";
    b.title = "Cliquer pour replier ou déplier";
    b.addEventListener("click", () => { b.dataset.replie = b.dataset.replie ? "" : "1"; b.dataset.majForcee = "1"; });
    document.documentElement.appendChild(b);
  }
  b.style.borderColor = couleur;
  const contenu = "<b style='color:" + couleur + "'>" + titre + "</b>";
  if (b.dataset.replie) { b.innerHTML = contenu + " <span style='color:#7b878d'>▴</span>"; return; }
  b.innerHTML = contenu + " <span style='color:#7b878d;float:right'>▾</span><ul style='margin:6px 0 0;padding-left:16px'>" +
    lignes.map(l => "<li>" + l.replace(/</g, "&lt;") + "</li>").join("") + "</ul>" +
    "<div style='margin-top:6px;color:#7b878d;font-size:11px'>Piston · rien n'est envoyé sans toi</div>";
}
"""

_NOMS_CHAMPS = {"email": "e-mail", "telephone": "téléphone", "linkedin": "LinkedIn", "site": "site web",
                "prenom": "prénom", "nom": "nom", "nom_complet": "nom complet", "adresse": "adresse",
                "npa": "NPA", "ville": "ville", "pays": "pays", "nationalite": "nationalité",
                "disponibilite": "disponibilité", "salaire": "prétentions", "lettre": "lettre (texte)",
                "motivation": "motivation"}


def _plier(t):
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


class NavigateurOccupe(Exception):
    pass


def _verrou():
    DATA.mkdir(parents=True, exist_ok=True)
    v = open(DATA / "navigateur.lock", "a+")
    if not hote.prendre(v):                       # libéré par close(), ou à la mort du processus
        v.close()
        raise NavigateurOccupe("une fenêtre de pré-remplissage est déjà ouverte : ferme-la d'abord")
    return v


def occupe():
    try:
        _verrou().close()
        return False
    except NavigateurOccupe:
        return True


class Onglets:
    """Les onglets de ce pré-remplissage dans le Chrome partagé de la VM : celui qu'il ouvre et
    ceux que ses pages ouvrent. Fermer ces onglets termine le pré-remplissage ; Chrome reste."""

    def __init__(self, ctx):
        self.ctx, self._pages = ctx, []
        self._avant = list(ctx.pages)              # les onglets d'avant la tâche, qu'elle ne ferme pas
        ctx.on("page", self._nouvelle)

    def _nouvelle(self, page):
        try:
            if page.opener() in self._pages:
                self._pages.append(page)
        except Exception:
            pass

    @property
    def pages(self):
        return [pg for pg in self._pages if not pg.is_closed()]

    def new_page(self):
        pg = self.ctx.new_page()
        self._pages.append(pg)
        return pg

    def close(self):
        """Ferme les onglets de la tâche : les siens, ceux que ses pages ont ouverts et tout onglet
        apparu depuis son début. S'il n'en restait aucun autre, un onglet vide garde Chrome ouvert."""
        try:
            restants = [pg for pg in self._avant if not pg.is_closed()]
            a_fermer = [pg for pg in self.ctx.pages if pg not in restants]
        except Exception:
            restants, a_fermer = [], self.pages
        if a_fermer and not restants:
            try:
                self.ctx.new_page()
            except Exception:
                pass
        for pg in a_fermer:
            try:
                pg.close()
            except Exception:
                pass


def _cdp(adresse, chemin, methode="GET"):
    """Un appel à l'interface HTTP de DevTools du Chrome de la VM ; sa réponse JSON, ou None."""
    import json
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(adresse + chemin, method=methode), timeout=5) as r:
        corps = r.read()
    try:
        return json.loads(corps)
    except ValueError:
        return None


def onglets_ouverts(adresse=None):
    """Les identifiants des onglets ouverts dans le Chrome de la VM."""
    if adresse is None:
        from .vm.invite import adresse_devtools
        adresse = adresse_devtools()
    return {c["id"] for c in (_cdp(adresse, "/json/list") or []) if c.get("type") == "page" and c.get("id")}


def fermer_onglets_depuis(avant, adresse=None):
    """Ferme les onglets ouverts depuis le relevé `avant` (onglets_ouverts). S'il n'en restait aucun
    autre, un onglet vide garde Chrome ouvert. Renvoie le nombre d'onglets fermés."""
    if adresse is None:
        from .vm.invite import adresse_devtools
        adresse = adresse_devtools()
    actuels = onglets_ouverts(adresse)
    a_fermer = actuels - set(avant)
    if not a_fermer:
        return 0
    if not actuels - a_fermer:
        try:
            _cdp(adresse, "/json/new?about:blank", "PUT")
        except Exception:
            pass
    fermes = 0
    for ident in sorted(a_fermer):
        try:
            _cdp(adresse, "/json/close/" + ident)
            fermes += 1
        except Exception:
            pass
    return fermes


def _ouvrir(p):
    """Le contexte du profil de Chrome de la VM (ses connexions aux sites), par DevTools."""
    from .vm.invite import adresse_devtools
    b = p.chromium.connect_over_cdp(adresse_devtools())
    return Onglets(b.contexts[0] if b.contexts else b.new_context())


def _refuser_cookies(page):
    for frame in page.frames:
        for motif in (r"refuser|tout refuser|decline|reject all|reject|ablehnen|nur notwendige|only necessary|nécessaires uniquement"):
            try:
                b = frame.get_by_role("button", name=re.compile(motif, re.I)).first
                if b.is_visible(timeout=300):
                    b.click(timeout=1000)
                    return True
            except Exception:
                pass
    return False


_AUTRE = r"autres? documents?|other documents?|additional|suppl[ée]mentaire|weitere|certificat|zeugnis|dipl[oô]me|" \
         r"portfolio|recommandation|reference|transcript|relev[ée]|attestation"


def _classer_fichier(section, desc):
    """Le titre de section décide d'abord (c'est ce que la personne voit), puis l'étiquette du champ."""
    for texte in (_plier(section), _plier(desc)):
        if not texte:
            continue
        if re.search(r"photo|picture|image|avatar|portrait", texte):
            return None
        if re.search(_AUTRE, texte):
            return None                     # jamais le CV ni la lettre dans « autres documents »
        if re.search(r"cover|lettre|motivation|anschreiben|letter", texte):
            return "lettre"
        if re.search(r"\bcv\b|resume|curriculum|lebenslauf", texte):
            return "cv"
    return "inconnu"


# Vérifications de sécurité comprises (LinkedIn /checkpoint/challenge, 27.10 : le téléphone de la personne
# y avait été inscrit) : rien ne s'y remplit.
_CONNEXION = re.compile(r"/(login|log-in|signin|sign-in|auth|connexion|anmelden|identifier|password|register|signup|"
                       r"checkpoint|challenges?(v2)?|verify|verification|two-step|2fa|mfa|otp)\b|"
                       r"^https?://(auth|login|accounts?|id|sso)\.", re.I)


def _page_de_connexion(page):
    """Page de connexion ou de création de compte : on n'y remplit rien, pas même l'e-mail."""
    try:
        return bool(_CONNEXION.search(page.url)) or page.locator("input[type=password]").count() > 0
    except Exception:
        return True


def choisir_format(formats, accepte):
    """Le Word si le champ l'accepte (mieux lu par les logiciels de tri), sinon le PDF.
    `formats` : {"docx": chemin, "pdf": chemin} ou un chemin seul."""
    if not isinstance(formats, dict):
        return formats
    a = (accepte or "").lower()
    word_ok = not a or any(x in a for x in (".docx", "word", "officedocument", "*/*", "application/*"))
    pdf_ok = not a or any(x in a for x in (".pdf", "pdf", "*/*", "application/*"))
    if word_ok and formats.get("docx"):
        return formats["docx"]
    if pdf_ok and formats.get("pdf"):
        return formats["pdf"]
    return formats.get("docx") or formats.get("pdf")


def _remplir_page(page, valeurs, docs, deja_fichiers):
    """Une passe sur tous les cadres de la page. Renvoie le rapport cumulé."""
    total = {"remplis": [], "restants": [], "mdp": False, "captcha": False, "fichiers": []}
    if _page_de_connexion(page):
        total["mdp"] = True
        return total
    regles = [[k, m] for k, m in REGLES]
    for frame in page.frames:
        try:
            r = frame.evaluate(_JS_REMPLIR, [valeurs, regles, PAYS])
        except Exception:
            continue
        for k in ("remplis", "restants"):
            total[k] += r[k]
        total["mdp"] |= r["mdp"]
        total["captcha"] |= r["captcha"]
        for fi in r["fichiers"]:
            if fi["fait"] or fi["rempli"]:
                continue
            genre = _classer_fichier(fi["section"], fi["description"])
            if genre == "inconnu":
                # Champ sans indication : le CV seulement s'il est l'unique champ fichier de la page.
                genre = "cv" if fi["seul"] and "cv" not in deja_fichiers else None
            chemin = choisir_format(docs.get(genre), fi["accepte"]) if genre else None
            if not chemin or genre in deja_fichiers:
                continue
            try:
                loc = frame.locator("input[type=file]").nth(fi["index"])
                loc.set_input_files(str(chemin), timeout=3000)
                loc.evaluate("el => el.dataset.jobsearch = 'fichier'")
                deja_fichiers.add(genre)
                total["remplis"].append("fichier " + ("CV" if genre == "cv" else "lettre"))
            except Exception:
                pass
    return total


def _bandeau(page, titre, lignes, couleur="#008254"):
    try:
        page.evaluate(_JS_BANDEAU, [titre, lignes, couleur])
    except Exception:
        pass


# Page « candidature envoyée ». L'adresse suffit chez jobup (/application/ok/<id>/<annonce>/) ;
# ailleurs, l'adresse ou le titre principal de la page, et plus aucun formulaire à l'écran.
_URL_ENVOYEE = re.compile(r"/application/ok/|/applications?/(success|confirm|thank)|thank-?you|merci|/confirmation|"
                          r"/success\b|application-?submitted|candidature-?envoyee|/done\b|bewerbung-?(gesendet|erfolgreich)", re.I)
_TEXTE_ENVOYEE = re.compile(
    r"(votre candidature (a bien )?[ée]t[ée] (envoy|transmis|enregistr|soumis)|candidature (envoy|transmis)[ée]e|"
    r"merci (pour|de) votre candidature|nous avons bien re[çc]u votre candidature|"
    r"your application (has been|was) (sent|submitted|received)|application (submitted|sent|received)|"
    r"thank you for (your application|applying)|ihre bewerbung (wurde|ist) (versendet|gesendet|eingegangen)|"
    r"vielen dank f[üu]r ihre bewerbung)", re.I)


def candidature_envoyee(url, titres, formulaire_visible):
    """Vrai si la page confirme l'envoi. `titres` : texte des titres principaux de la page."""
    if _URL_ENVOYEE.search(url or ""):
        return True
    return bool(_TEXTE_ENVOYEE.search(_plier(titres or ""))) and not formulaire_visible


def _etat_envoi(page):
    try:
        titres = page.evaluate("""() => [...document.querySelectorAll('h1, h2, [role=heading], [role=alert], .alert, [class*=success], [class*=confirm]')]
                                   .slice(0, 12).map(e => e.innerText).join(' | ')""")
        formulaire = page.evaluate("""() => [...document.querySelectorAll('input[type=file], textarea, button[type=submit]')]
                                       .some(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })""")
    except Exception:
        return False
    return candidature_envoyee(page.url, titres, formulaire)


def _journal(texte):
    print(texte, flush=True)


def preremplir_employeur(url, valeurs, docs, journal=_journal, a_l_envoi=None):
    """Ouvre le formulaire de l'employeur et le pré-remplit jusqu'à la fin de la tâche : onglets fermés par
    la personne, envoi constaté ou DUREE_MAX_S écoulée. Les onglets de la tâche se ferment alors, quoi qu'il arrive.
    `a_l_envoi(url)` est appelé une fois quand une page semble confirmer l'envoi ; il ne note rien : la personne confirme."""
    from playwright.sync_api import sync_playwright
    verrou = _verrou()
    try:
        with sync_playwright() as p:
            ctx = _ouvrir(p)
            try:
                remplis = _remplir_jusqu_a_la_fin(ctx, url, valeurs, docs, journal, a_l_envoi)
                journal("Pré-remplissage terminé : %s" % ", ".join(sorted(remplis)))
            finally:
                ctx.close()
                journal("Onglets de la tâche fermés")
    finally:
        verrou.close()


def _remplir_jusqu_a_la_fin(ctx, url, valeurs, docs, journal, a_l_envoi):
    """La boucle du pré-remplissage ; renvoie les champs remplis."""
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    debut, fichiers, remplis = time.monotonic(), set(), set()
    cookies_faits, envoyee, message_envoi = False, None, ""
    while time.monotonic() - debut < DUREE_MAX_S:
        if not ctx.pages:
            break
        page = ctx.pages[-1]
        if not envoyee and _etat_envoi(page):
            envoyee = time.monotonic()
            journal("%s | candidature envoyée : %s" % (dt.datetime.now().strftime("%H:%M:%S"), page.url[:120]))
            try:
                message_envoi = a_l_envoi(page.url) if a_l_envoi else ""
            except Exception as e:
                message_envoi = "Mise à jour du tableau de bord impossible : %s" % e
        if envoyee:
            # La tâche est terminée : le bandeau le temps de le lire, puis ses onglets se ferment.
            if time.monotonic() - envoyee >= FERMETURE_APRES_S:
                break
            _bandeau(page, "La candidature semble envoyée", [message_envoi or "Confirme dans l'application : « Marquer envoyée ».",
                     "Ensuite : la preuve Job-Room (bouton « Pré-remplir » dans le tableau de bord).",
                     "Cet onglet se ferme dans quelques secondes."])
            time.sleep(1)
            continue
        try:
            if not cookies_faits:
                cookies_faits = _refuser_cookies(page)
            r = _remplir_page(page, valeurs, docs, fichiers)
        except Exception:
            time.sleep(2)
            continue
        nouveaux = set(r["remplis"]) - remplis
        remplis.update(r["remplis"])
        etat_page = (page.url, tuple(sorted(set(r["restants"]))), r["mdp"], r["captcha"])
        if nouveaux or etat_page != getattr(preremplir_employeur, "_dernier", None):
            preremplir_employeur._dernier = etat_page
            journal("%s | page %s | nouveaux : %s | mot de passe : %s | captcha : %s | restants : %s" % (
                dt.datetime.now().strftime("%H:%M:%S"), page.url[:90], ", ".join(sorted(nouveaux)) or "-",
                r["mdp"], r["captcha"], "; ".join(sorted(set(r["restants"])))[:200] or "-"))
        lignes = ["Rempli : " + (", ".join(sorted(_NOMS_CHAMPS.get(x, x) for x in remplis)) or "rien encore")]
        if r["mdp"]:
            lignes.insert(0, "Connexion demandée : connecte-toi (le mot de passe reste à toi), le remplissage reprend ensuite.")
        if r["captcha"]:
            lignes.append("Captcha présent : à toi.")
        if r["restants"]:
            lignes.append("Champs obligatoires à remplir : " + "; ".join(sorted(set(r["restants"])))[:300])
        joints = {k: Path(choisir_format(x, "")).name for k, x in docs.items() if x}
        if "fichier CV" not in remplis and joints.get("cv"):
            lignes.append("CV pas encore joint : si le portail propose le CV de ton profil, clique "
                          "« Remplacer » ou « Ajouter », le bon CV se joint alors tout seul (%s)." % joints["cv"])
        elif any(x.startswith("fichier") for x in remplis):
            lignes.append("Fichiers joints : " + ", ".join(joints.values()) +
                          ". Retire un ancien CV que le portail aurait présélectionné.")
        lignes.append("Coche toi-même les consentements, relis, puis clique Envoyer.")
        lignes.append("Ensuite : « Marquer envoyée » dans le tableau de bord.")
        _bandeau(page, "Pré-remplissage", lignes)
        time.sleep(2)
    return remplis


# --- Job-Room ------------------------------------------------------------------------

# Champs du formulaire « Preuves de recherches personnelles d'emploi » (Angular) : pas d'étiquettes
# liées, seulement des placeholders sous des titres de section. On les reconnaît par placeholder,
# formcontrolname, name ou aria-label, et seulement à l'intérieur du formulaire.
CHAMPS_JOBROOM = [
    ("date", r"dd\.mm\.yyyy|^date$|date|datum"),
    ("entreprise", r"^entreprise$|entreprise|company|firma|unternehmen|employer|name"),
    ("rue", r"^rue$|rue|street|strasse"),
    ("numero", r"^n°$|^no\.?$|n°|house|hausnummer|number"),
    ("npa", r"npa|code postal|zip|postal|plz"),               # « NPA / Lieu » : liste de suggestions
    ("contact", r"personne de contact|contact|kontakt"),
    ("courriel_contact", r"courriel|e-?mail"),
    ("poste", r"d[ée]signation du poste|poste|occupation|stelle|beruf"),
    ("lien", r"lien vers le formulaire|lien|url|link"),
]
CASES_JOBROOM = [
    # (clé, étiquette de la case, titre de la section où elle doit se trouver)
    ("canal électronique", r"par voie electronique|^electronique$|elektronisch|electronic", None),
    ("plein temps", r"a plein temps|plein temps|vollzeit|full.?time", None),
    ("résultat en suspens", r"en suspens|offen|pending|en attente", None),
    ("assignation ORP non", r"^non$|^nein$|^no$", r"assign|\borp\b|\brav\b|zugewiesen"),
]

_JS_CHAMPS_FORM = r"""
() => {
  // La question propre au formulaire de saisie (le titre de la page est le même sur la liste).
  const question = /quand avez-vous postul|wann haben sie sich beworben|when did you apply|quando si [eè] candidat/i;
  const visible = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const q = [...document.querySelectorAll("h1,h2,h3,h4,h5,legend,label,div,span,p")]
    .find(e => e.children.length === 0 && question.test(e.innerText || "") && visible(e));
  if (!q) return {trouve: false, champs: []};
  // Le plus petit conteneur qui porte cette question ET un champ de date ou d'entreprise.
  let racine = q.parentElement;
  while (racine && !(racine.querySelectorAll("input").length >= 4 && racine.innerText.length > 200)) racine = racine.parentElement;
  if (!racine) return {trouve: false, champs: []};
  const form = q.closest("form");
  if (form && form.contains(racine) === false && racine.contains(form) === false) racine = form;
  if (form && racine.contains(form)) racine = form;
  racine.setAttribute("data-jobsearch-formulaire", "1");
  const champs = [...racine.querySelectorAll("input, textarea, select")].map((el, i) => {
    let sec = "", n = el;
    for (let k = 0; k < 8 && n && !sec; k++) { n = n.parentElement; if (!n) break;
      const t = [...n.querySelectorAll("h1,h2,h3,h4,legend,[class*=title],[class*=header]")].filter(h => h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING);
      if (t.length) sec = t[t.length - 1].innerText.trim().slice(0, 60); }
    const lab = ((el.labels && el.labels.length ? [...el.labels].map(l => l.innerText).join(" ") : "") ||
                 (el.closest("label") ? el.closest("label").innerText : "")).trim().slice(0, 60);
    return {i, tag: el.tagName.toLowerCase(), type: el.type || "", name: el.name || "", id: el.id || "",
            fcn: el.getAttribute("formcontrolname") || "", ph: el.placeholder || "", aria: el.getAttribute("aria-label") || "",
            label: lab, section: sec, checked: !!el.checked, value: (el.value || "").slice(0, 30)};
  });
  return {trouve: true, champs};
}
"""


_JS_CHOISIR = r"""
([section, option]) => {
  const rs = new RegExp(section, "i"), ro = new RegExp(option, "i");
  const titres = [...document.querySelectorAll("[data-jobsearch-formulaire] *")].filter(e =>
    e.children.length < 4 && rs.test(e.innerText || "") && (e.innerText || "").length < 160);
  for (const t of titres) {
    let n = t;
    for (let k = 0; k < 5 && n; k++, n = n.parentElement) {
      const cible = [...n.querySelectorAll("label, mat-radio-button, mat-checkbox, [role=radio], [role=checkbox], span, button")]
        .find(e => ro.test((e.innerText || "").trim()) && (e.innerText || "").trim().length < 40 &&
                   (t.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING));
      if (cible) { cible.click(); return (cible.innerText || "").trim(); }
    }
  }
  return null;
}
"""

_JS_ERREURS = r"""
() => {
  const f = document.querySelector("[data-jobsearch-formulaire]");
  if (!f) return ["formulaire introuvable"];
  const visibles = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const erreurs = [...f.querySelectorAll("mat-error, .mat-error, .invalid-feedback, .error, [class*=error-message]")]
    .filter(visibles).map(e => e.innerText.trim()).filter(Boolean);
  const vides = [...f.querySelectorAll("input[required], textarea[required], select[required], [aria-required=true]")]
    .filter(e => visibles(e) && !e.value && !["checkbox", "radio"].includes(e.type))
    .map(e => e.placeholder || e.getAttribute("formcontrolname") || e.name || "champ obligatoire");
  const invalides = [...f.querySelectorAll("[aria-invalid=true], .ng-invalid.ng-touched")]
    .filter(e => visibles(e) && e.tagName !== "FORM").map(e => e.placeholder || e.getAttribute("formcontrolname") || e.tagName.toLowerCase());
  return [...new Set([...erreurs, ...vides.map(x => "vide : " + x), ...invalides.map(x => "invalide : " + x)])];
}
"""


def _cliquer(page, selecteur_ou_loc, attente=5000):
    """Clic normal ; si un élément le recouvre, clic par le script de la page (même effet
    pour un lien ou un bouton de l'application Angular de Job-Room)."""
    loc = page.locator(selecteur_ou_loc) if isinstance(selecteur_ou_loc, str) else selecteur_ou_loc
    loc = loc.first
    try:
        loc.click(timeout=attente)
    except Exception:
        loc.evaluate("e => e.click()")


def erreurs_formulaire(page):
    try:
        return page.evaluate(_JS_ERREURS)
    except Exception as e:
        return ["vérification impossible : %s" % e]


def _remplir_jobroom(page, v, journal=None):
    """Remplit le formulaire de saisie, et lui seul. Renvoie (faits, restants)."""
    faits, restants = [], []
    info = page.evaluate(_JS_CHAMPS_FORM)
    if not info["trouve"]:
        return [], ["formulaire introuvable"]
    if journal:
        journal("structure du formulaire : " + " || ".join(
            "%(i)s %(tag)s/%(type)s fcn=%(fcn)s ph=%(ph)s name=%(name)s aria=%(aria)s label=%(label)s sec=%(section)s" % c
            for c in info["champs"])[:3000])
    formulaire = page.locator("[data-jobsearch-formulaire='1']").first
    textes = [c for c in info["champs"] if c["type"] not in ("checkbox", "radio", "hidden", "submit", "button")]
    pris = set()
    for cle, motif in CHAMPS_JOBROOM:
        val = v.get(cle)
        if not val:
            continue
        rx = re.compile(motif, re.I)
        cand = next((c for c in textes if c["i"] not in pris and not c["value"] and
                     any(rx.search(_plier(c[k])) for k in ("ph", "fcn", "name", "aria", "label"))), None)
        if not cand:
            restants.append(cle)
            continue
        pris.add(cand["i"])
        champ = formulaire.locator("input, textarea, select").nth(cand["i"])
        try:
            champ.click(timeout=2000)
            if cle == "npa":
                champ.press_sequentially(val, delay=90)
                try:
                    page.get_by_role("option", name=re.compile(re.escape(v.get("ville", "")), re.I)).first.click(timeout=4000)
                except Exception:
                    page.get_by_role("option").first.click(timeout=2500)
            else:
                champ.fill(val, timeout=2500)
                champ.press("Tab")
            faits.append(cle)
        except Exception:
            restants.append(cle)
    cases = [c for c in info["champs"] if c["type"] in ("checkbox", "radio")]
    for cle, motif, section in CASES_JOBROOM:
        rx = re.compile(motif, re.I)
        rs = re.compile(section, re.I) if section else None
        c = next((c for c in cases if (rx.search(_plier(c["label"]).strip()) or rx.search(_plier(c["aria"]).strip()))
                  and (not rs or rs.search(_plier(c["section"])))), None)
        if c:
            try:
                el = formulaire.locator("input, textarea, select").nth(c["i"])
                if not el.is_checked():
                    try:
                        el.check(timeout=2000)
                    except Exception:
                        el.evaluate("e => e.click()")
                faits.append(cle)
                continue
            except Exception:
                pass
        restants.append(cle)                 # aucun clic hors des cases identifiées du formulaire
    return faits, restants


_JS_DOUBLON = r"""
([employeur, poste, seuil]) => {
  const norm = t => (t || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const blocs = document.querySelectorAll("tr, li, mat-card, article, [class*=card], [class*=Card], [class*=row], [class*=item], [class*=entry]");
  const trouves = [];
  for (const b of blocs) {
    const t = norm(b.innerText);
    if (!t || t.length > 700) continue;
    if (!employeur.every(j => t.includes(j))) continue;
    const communs = poste.filter(j => t.includes(j));
    if (communs.length >= seuil) trouves.push(b);
  }
  // Les plus petits conteneurs seulement (une ligne de tableau contient ses cellules, etc.).
  const lignes = trouves.filter(b => !trouves.some(c => c !== b && b.contains(c)));
  return {nombre: lignes.length, texte: lignes.length ? lignes[0].innerText.slice(0, 200) : null};
}
"""


def jetons_poste(titre):
    """Mots distinctifs de l'intitulé (« directeur », « adjoint », « projets », « innovation »)."""
    vides = {"pour", "dans", "avec", "des", "les", "une", "the", "and", "for", "with", "poste", "h/f", "f/h",
             "100", "80", "trice", "teur"}
    mots = re.findall(r"[a-z0-9]{4,}", _plier(titre))
    return [m for m in dict.fromkeys(mots) if m not in vides]


def doublon(page, jetons_employeur, jetons_titre):
    """Le texte de la ligne de la liste Job-Room qui porte déjà ce poste chez cet employeur, ou None.
    Même employeur ET même poste (60 % des mots distinctifs de l'intitulé, deux au moins) :
    une autre candidature chez le même employeur n'est pas un doublon."""
    return lignes_identiques(page, jetons_employeur, jetons_titre)["texte"]


def lignes_identiques(page, jetons_employeur, jetons_titre):
    """{nombre, texte} : lignes de la liste avec le même employeur et le même poste."""
    seuil = max(2, -(-len(jetons_titre) * 6 // 10))
    total = {"nombre": 0, "texte": None}
    for frame in page.frames:
        try:
            r = frame.evaluate(_JS_DOUBLON, [jetons_employeur, jetons_titre, seuil])
            total["nombre"] += r["nombre"]
            total["texte"] = total["texte"] or r["texte"]
        except Exception:
            pass
    return total


SAISIE = JOBROOM + "work-efforts/create"
LISTE = JOBROOM + "work-efforts"

# La saisie des preuves commence par la connexion de la personne dans le navigateur intégré
# (page « Navigateur », ouverte directement sur la connexion) : 20 minutes pour se connecter, puis
# l'application saisit et sauvegarde chaque preuve en arrière-plan ; la personne contrôle la liste à la fin.
ATTENTE_CONNEXION_S = 20 * 60
ATTENTE_SAUVEGARDE_S = 30                # le formulaire quitte l'écran une fois la preuve sauvegardée
ATTENTE_FORMULAIRE_S = 60
ECHELLE_ATTENTES = 1.0                   # les tests raccourcissent toutes les attentes d'un coup

_LIEN_PREUVES = re.compile(r"recherches d.emploi|preuves de recherches|arbeitsbem|work effort|ricerche d.impiego", re.I)
_DECONNEXION = re.compile(r"d[ée]connexion|se d[ée]connecter|abmelden|logout|log out|sign out|disconnetti", re.I)
_BOUTON_CONNEXION = re.compile(r"^\s*(connexion|se connecter|s.identifier|anmelden|einloggen|login|log in|sign in|accedi)\s*$", re.I)
_SAUVEGARDER = re.compile(r"^\s*(sauvegarder|enregistrer|speichern|salvare|save)\s*$", re.I)
_SAISIR = re.compile(r"^\s*\+?\s*(saisir|erfassen|registrare|inserire|add|enter)\s*$", re.I)


def _pause(page, ms):
    page.wait_for_timeout(ms * ECHELLE_ATTENTES)


def _connecte(page):
    """Connecté à Job-Room : sur job-room.ch (pas sur une page de connexion eIAM, AGOV, CH-Login), sans
    champ de mot de passe, et la page le montre : l'espace des recherches d'emploi ou le tableau de bord
    (lus dans le chemin seul : une adresse de retour passée en paramètre à la connexion ne compte pas),
    un bouton de déconnexion ou le lien « Recherches d'emploi » du menu de la personne inscrite."""
    from urllib.parse import urlparse
    u = urlparse(page.url or "")
    if not (u.hostname or "").endswith("job-room.ch"):
        return False
    try:
        if page.locator("input[type=password]").count():
            return False
        if "/work-efforts" in u.path or "/dashboard" in u.path:
            return True
        return any(page.get_by_role(r, name=x).count() for r in ("button", "link") for x in (_DECONNEXION, _LIEN_PREUVES))
    except Exception:
        return False


def _ouvrir_liste(page):
    """« Recherches d'emploi » par le menu (l'adresse directe renvoie parfois au tableau de bord).
    Vrai si la liste s'affiche."""
    from urllib.parse import urlparse
    page.goto(JOBROOM, wait_until="domcontentloaded", timeout=60000)
    _pause(page, 3000)
    lien = page.get_by_role("link", name=_LIEN_PREUVES)
    if lien.count():
        _cliquer(page, lien)
    else:
        page.goto(LISTE, wait_until="domcontentloaded", timeout=60000)
    _pause(page, 5000)                                    # liste chargée par l'application
    chemin = urlparse(page.url).path
    return "work-efforts" in chemin and "create" not in chemin


def _verifier_doublon(ctx, jetons_doublon, jetons_titre, journal):
    """Ouvre la liste des recherches d'emploi dans un onglet à part, cherche une ligne avec le même
    employeur ET le même poste, referme l'onglet. Renvoie la ligne trouvée, None, ou "NON_VERIFIE"."""
    onglet = ctx.new_page()
    try:
        if not _ouvrir_liste(onglet):
            journal("anti-doublon NON VÉRIFIÉ : la liste ne s'est pas affichée (%s)" % onglet.url[:80])
            return "NON_VERIFIE"
        ligne = doublon(onglet, jetons_doublon, jetons_titre)
        journal("anti-doublon sur %s : %s" % (onglet.url[:80], ligne.replace("\n", " ")[:200] if ligne else "aucun"))
        return ligne
    finally:
        onglet.close()


def _compter_apres_sauvegarde(ctx, jetons_doublon, jetons_titre):
    """{nombre, texte} : les lignes du même poste dans la liste, relue dans un onglet à part."""
    onglet = ctx.new_page()
    try:
        if not _ouvrir_liste(onglet):
            return {"nombre": -1, "texte": None}
        return lignes_identiques(onglet, jetons_doublon, jetons_titre)
    finally:
        onglet.close()


def _formulaire_visible(page):
    try:
        return bool(page.evaluate(_JS_CHAMPS_FORM)["trouve"])
    except Exception:
        return False


def _ouvrir_saisie(page):
    """De la liste au formulaire de saisie (« + Saisir »). Vrai dès que la question « Quand avez-vous
    postulé ? » est à l'écran : Job-Room affiche parfois la liste sous l'adresse /create avant le formulaire."""
    _ouvrir_liste(page)
    for role in ("link", "button"):
        saisir = page.get_by_role(role, name=_SAISIR)
        if saisir.count():
            _cliquer(page, saisir)
            break
    else:
        try:
            _cliquer(page, "a[href*='work-efforts/create']", attente=2000)
        except Exception:
            page.goto(SAISIE, wait_until="domcontentloaded", timeout=60000)
    fin = time.monotonic() + ATTENTE_FORMULAIRE_S * ECHELLE_ATTENTES
    while time.monotonic() < fin:
        if _formulaire_visible(page):
            _pause(page, 1500)
            return True
        _pause(page, 1000)
    return False


def _ouvrir_connexion(page, journal):
    """Évite un clic à la personne : sur l'accueil de Job-Room pas encore connecté, ouvre la page de
    connexion (bouton « Connexion » de l'en-tête). Ne tape jamais rien : le mot de passe reste à elle.
    Vrai si le bouton a été cliqué."""
    from urllib.parse import urlparse
    for _ in range(2):                                    # l'en-tête d'Angular peut arriver après la page
        _refuser_cookies(page)
        if not (urlparse(page.url or "").hostname or "").endswith("job-room.ch") or _connecte(page):
            return False
        try:
            if page.locator("input[type=password]").count():
                return False
            for role in ("button", "link"):
                bouton = page.get_by_role(role, name=_BOUTON_CONNEXION)
                if bouton.count():
                    _cliquer(page, bouton)
                    journal("page de connexion de Job-Room ouverte")
                    return True
        except Exception as e:
            journal("bouton de connexion introuvable : %s" % str(e)[:120])
            return False
        _pause(page, 3000)
    return False


def _attendre_connexion(ctx, page, signaler, journal):
    """La personne se connecte dans le navigateur intégré. Renvoie l'onglet connecté, ou None après
    ATTENTE_CONNEXION_S (ou si elle ferme l'onglet). Une connexion faite dans un autre onglet se voit au
    rechargement de la page d'accueil de Job-Room, toutes les 30 secondes."""
    fin = time.monotonic() + ATTENTE_CONNEXION_S * ECHELLE_ATTENTES
    annonce, rechargee = False, time.monotonic()
    while time.monotonic() < fin and ctx.pages:
        for pg in ctx.pages:
            _refuser_cookies(pg)
            if _connecte(pg):
                journal("connecté à Job-Room (%s)" % pg.url[:80])
                return pg
        if not annonce:
            signaler({"type": "etat", "etat": "connexion", "message": "Connecte-toi à Job-Room dans « Navigateur »"})
            journal("en attente de la connexion à Job-Room")
            annonce = True
        page = ctx.pages[0]
        _bandeau(page, "Job-Room : connecte-toi", ["Connecte-toi à Job-Room ici (ton mot de passe reste à toi).",
                                                   "Ensuite, l'application saisit tes preuves en arrière-plan : "
                                                   "un message t'avertit à la fin."], "#9a6700")
        if time.monotonic() - rechargee > 30 * ECHELLE_ATTENTES:
            rechargee = time.monotonic()
            try:
                if "job-room.ch" in page.url and page.locator("input[type=password]").count() == 0:
                    page.reload(wait_until="domcontentloaded", timeout=30000)
            except Exception:
                pass
        _pause(page, 2000)
    return None


def _sauvegarder(page):
    """Clique une fois « Sauvegarder » du formulaire de preuve, et rien d'autre (jamais l'envoi du mois)."""
    formulaire = page.locator("[data-jobsearch-formulaire='1']")
    bouton = formulaire.get_by_role("button", name=_SAUVEGARDER)
    if bouton.count() == 0:
        bouton = page.get_by_role("button", name=_SAUVEGARDER)
    if bouton.count() == 0:
        return False
    _cliquer(page, bouton)
    return True


def _attendre_sauvegarde(page):
    """Vrai quand le formulaire a quitté l'écran après « Sauvegarder », faux au bout d'ATTENTE_SAUVEGARDE_S
    (Job-Room le refuse, ou l'onglet est fermé)."""
    fin = time.monotonic() + ATTENTE_SAUVEGARDE_S * ECHELLE_ATTENTES
    while time.monotonic() < fin:
        if page.is_closed():
            return False
        if not _formulaire_visible(page):
            return True
        _pause(page, 1000)
    return False


ESSENTIELS = ("date", "entreprise", "poste")


def _saisir_une(ctx, page, preuve, journal):
    """Une preuve, en arrière-plan : anti-doublon dans la liste, remplissage, un seul clic sur
    « Sauvegarder », puis la ligne doit apparaître une seule fois dans la liste. Une preuve incomplète
    ou refusée par Job-Room n'est pas sauvegardée : la personne la complète elle-même.
    Renvoie ("faite", True), ("doublon", ligne), ("a_completer", raison) ou ("arret", raison)."""
    v, jetons = preuve["valeurs"], preuve["jetons"]
    jetons_titre = jetons_poste(v.get("poste", ""))
    qui = "%s (%s)" % (v.get("entreprise", "?"), v.get("poste", "?"))
    ligne = _verifier_doublon(ctx, jetons, jetons_titre, journal)
    if ligne == "NON_VERIFIE":
        return "arret", ("la liste de tes recherches d'emploi ne s'est pas affichée : sans contrôle anti-doublon, "
                         "rien n'est saisi")
    if ligne:
        return "doublon", ligne.replace("\n", " · ")[:200]
    if not _ouvrir_saisie(page):
        return "arret", "le formulaire de saisie de Job-Room ne s'est pas affiché"
    faits, restants = _remplir_jobroom(page, v, journal)
    _pause(page, 1500)
    erreurs = erreurs_formulaire(page)
    journal("%s : rempli %s | à compléter %s | contrôle %s" % (qui, ", ".join(faits) or "-", ", ".join(restants) or "-",
                                                             "; ".join(erreurs) or "aucune erreur"))
    manque = [c for c in ESSENTIELS if c not in faits]
    if erreurs or manque:
        return "a_completer", "; ".join(erreurs or ["%s non rempli" % c for c in manque])[:200]
    if not _sauvegarder(page):
        return "a_completer", "bouton « Sauvegarder » introuvable"
    journal("%s : « Sauvegarder » cliqué une fois" % qui)
    parti = _attendre_sauvegarde(page)
    refus = [] if parti or page.is_closed() else erreurs_formulaire(page)
    # Jamais un second clic : la liste seule dit si la preuve est enregistrée.
    constat = _compter_apres_sauvegarde(ctx, jetons, jetons_titre)
    journal("%s : vérification après sauvegarde, %d ligne(s)" % (qui, constat["nombre"]))
    if constat["nombre"] == 1:
        return "faite", True
    if constat["nombre"] == 0 and refus:
        return "a_completer", ("refusée par Job-Room : %s" % "; ".join(refus))[:200]
    if constat["nombre"] == 0:
        return "arret", "la preuve de %s n'apparaît pas dans la liste après la sauvegarde : vérifie dans Job-Room" % qui
    if constat["nombre"] < 0:
        return "arret", "la liste ne s'est pas affichée après la sauvegarde de %s : vérifie dans Job-Room" % qui
    return "arret", "la preuve de %s apparaît %d fois dans la liste : vérifie dans Job-Room" % (qui, constat["nombre"])


def saisir_lot(ctx, preuves, signaler, journal=_journal):
    """Connexion par la personne (la page de connexion s'ouvre d'elle-même), puis chaque preuve de
    `preuves` ([{empreinte, valeurs, jetons}]), saisie et sauvegardée en arrière-plan.
    `signaler(evenement)` reçoit ce que le Mac doit vérifier et appliquer : jobroom_connecte,
    jobroom_fait (ligne constatée une seule fois), jobroom_doublon, jobroom_a_completer et les états
    de la tâche. Renvoie (etat, message) de la fin : « fait » ou « arret ». Ne clique jamais l'envoi du
    formulaire mensuel à l'ORP : il reste à la personne, après son contrôle."""
    page = ctx.new_page()
    page.goto(JOBROOM, wait_until="domcontentloaded", timeout=60000)
    _pause(page, 1500)
    _ouvrir_connexion(page, journal)
    page = _attendre_connexion(ctx, page, signaler, journal)
    if page is None:
        return "arret", ("connexion à Job-Room non faite" if ctx.pages else "fenêtre de Job-Room fermée")
    signaler({"type": "jobroom_connecte"})
    if not preuves:
        _bandeau(page, "Job-Room : connecté", ["Aucune preuve à saisir pour l'instant."])
        return "fait", "connecté à Job-Room, aucune preuve à saisir"
    faites, ecartees, a_completer = [], [], []
    for i, preuve in enumerate(preuves, 1):
        if page.is_closed():
            return "arret", "fenêtre de Job-Room fermée après %d preuve(s) sauvegardée(s)" % len(faites)
        v = preuve["valeurs"]
        signaler({"type": "etat", "etat": "en_cours",
                  "message": "Saisie en arrière-plan : preuve %d sur %d (%s)" % (i, len(preuves), v.get("entreprise", ""))})
        _bandeau(page, "Job-Room : preuve %d sur %d" % (i, len(preuves)),
                 ["%s — %s" % (v.get("entreprise", ""), v.get("poste", "")),
                  "La saisie continue en arrière-plan : tu peux revenir à l'application, un message t'avertit à la fin."])
        try:
            issue, detail = _saisir_une(ctx, page, preuve, journal)
        except Exception as e:
            journal("incident : %s" % str(e)[:200])
            issue, detail = "arret", "saisie interrompue : %s" % str(e)[:160]
        if issue == "faite":
            signaler({"type": "jobroom_fait", "empreinte": preuve["empreinte"], "deja": False, "manuel": False,
                      "compteur": "ligne constatée une seule fois"})
            faites.append(v.get("entreprise", ""))
        elif issue == "doublon":
            signaler({"type": "jobroom_doublon", "empreinte": preuve["empreinte"], "ligne": detail})
            ecartees.append(v.get("entreprise", ""))
        elif issue == "a_completer":
            signaler({"type": "jobroom_a_completer", "empreinte": preuve["empreinte"], "raison": detail})
            a_completer.append(v.get("entreprise", ""))
        else:
            _bandeau(page, "Job-Room : saisie arrêtée", [detail, "%d preuve(s) sauvegardée(s) avant l'arrêt." % len(faites)],
                     "#b42318")
            return "arret", detail[:280]
    message = "%d preuve(s) saisie(s), à contrôler" % len(faites)
    if ecartees:
        message += ", %d déjà présente(s) dans Job-Room" % len(ecartees)
    if a_completer:
        message += ", %d à compléter toi-même" % len(a_completer)
    lignes = (["Saisie : %s" % n for n in faites] + ["Déjà présente, rien saisi : %s" % n for n in ecartees]
              + ["À compléter toi-même : %s" % n for n in a_completer])
    if faites:                                            # ouvre la liste, à comparer avec celle de l'application
        _ouvrir_liste(page)
    _bandeau(page, "Job-Room : %s" % message, lignes + [
        "Contrôle chaque ligne avec la liste de l'application (Réglages › Job-Room).",
        "L'envoi du formulaire du mois à l'ORP reste à toi, dans Job-Room."])
    return "fait", message


def saisir_preuves_jobroom(preuves, signaler, journal=_journal):
    """Dans le Chrome de la VM, celui de la page « Navigateur » : un onglet à lui, la connexion de la
    personne, puis les preuves (saisir_lot). À la fin, le résumé reste affiché quelques secondes, puis les
    onglets de la tâche se ferment (Onglets.close) ; sauf si des preuves ont été sauvegardées : la liste de
    Job-Room reste alors ouverte, la personne y contrôle chaque ligne (une action qui lui revient)."""
    from playwright.sync_api import sync_playwright
    verrou = _verrou()
    try:
        with sync_playwright() as p:
            ctx = _ouvrir(p)
            resultat = None
            try:
                resultat = saisir_lot(ctx, preuves, signaler, journal)
                return resultat
            finally:
                if _liste_a_controler(resultat):
                    journal("Job-Room : liste laissée ouverte, à contrôler par la personne")
                else:
                    if ctx.pages:
                        time.sleep(FERMETURE_APRES_S * ECHELLE_ATTENTES)
                    ctx.close()
                    journal("Job-Room : onglets de la tâche fermés")
    finally:
        verrou.close()


def _liste_a_controler(resultat):
    """Vrai si la saisie a fini en sauvegardant au moins une preuve (« N preuve(s) saisie(s) », N > 0)."""
    if not resultat or resultat[0] != "fait":
        return False
    m = re.match(r"(\d+) preuve\(s\) saisie\(s\)", resultat[1] or "")
    return bool(m and int(m.group(1)) > 0)


def lien_jobroom(url):
    """Le lien tel que Job-Room l'accepte : avec https://, sans paramètres de suivi ni ancre.
    (« www.jobs.ch/…?utm_…|… » est refusé : « Veuillez saisir le lien dans le format correct ».)"""
    from .ajout import nettoyer
    url = (url or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url.lstrip("/")
    return nettoyer(url).split("#")[0]


def valeurs_jobroom(f, envoi_md):
    """Champs de la preuve : date d'envoi réelle (registre), entreprise, adresse si l'annonce
    la donne (jamais inventée), poste exact, lien du formulaire."""
    from .coordonnees import reponses_envoi
    rep = reponses_envoi(envoi_md or "")
    v = {"date": dt.date.fromisoformat(f["postulee_le"][:10]).strftime("%d.%m.%Y"),
         "entreprise": rep.get("raison sociale") or f["entreprise"],
         "poste": rep.get("désignation exacte du poste") or f["titre"],
         "lien": lien_jobroom(f.get("url_postuler") or f.get("url") or "")}
    connue = (f.get("extra") or {}).get("adresse_employeur")
    if connue:                       # cherchée à la production du dossier (registre du commerce, annonce)
        v.update(rue=connue.get("rue"), numero=connue.get("numero"), npa=connue.get("npa"), ville=connue.get("ville"))
        return {k: x for k, x in v.items() if x}
    adresse = rep.get("lieu") or rep.get("adresse") or ""
    m = re.match(r"^(?P<rue>.+?)\s+(?P<no>\d+\w?),\s*(?P<npa>\d{4})\s+(?P<ville>.+)$", adresse)
    if m:
        v.update(rue=m.group("rue"), numero=m.group("no"), npa=m.group("npa"), ville=m.group("ville"))
    else:
        m = re.search(r"\b(\d{4})\s+([A-ZÀ-Ý][\w\- ]+)", adresse or f.get("lieu") or "")
        if m:
            v.update(npa=m.group(1), ville=m.group(2).strip())
    return {k: x for k, x in v.items() if x}


_JS_CONNEXION_PORTAIL = r"""
([identifiant, motDePasse]) => {
  const visible = el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
  };
  const poser = (el, v) => {
    const proto = HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
    for (const t of ["input", "change", "blur"]) el.dispatchEvent(new Event(t, {bubbles: true}));
  };
  const mdps = [...document.querySelectorAll("input[type=password]")].filter(el => !el.disabled && !el.readOnly && visible(el));
  if (!mdps.length) return {trouve: false, soumis: false};
  const mdp = mdps[0];
  const racine = mdp.closest("form") || document.body;
  const candidats = [...racine.querySelectorAll("input:not([type=hidden]):not([type=password]):not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button])")]
    .filter(el => !el.disabled && !el.readOnly && visible(el));
  const champId = candidats.find(el => el.type === "email" || /mail|user|login|identifiant|account/i.test(
    [el.name, el.id, el.placeholder, el.getAttribute("aria-label") || "", el.autocomplete || ""].join(" ")
  )) || candidats[0];
  if (champId && !champId.value) poser(champId, identifiant);
  if (!mdp.value) poser(mdp, motDePasse);
  return {trouve: true, identifiant: !!champId};
}
"""


def reconnecter_portail(url, identifiant, mot_de_passe, nom="", journal=_journal):
    """Ouvre un portail dans le Chrome de la VM, remplit l'identifiant et le mot de passe dès qu'un
    formulaire de connexion s'affiche, clique sur Se connecter une seule fois, et garde l'onglet
    ouvert jusqu'à ce que la personne le ferme."""
    from playwright.sync_api import sync_playwright
    verrou = _verrou()
    try:
        with sync_playwright() as p:
            ctx = _ouvrir(p)
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            debut, soumis, cookies_faits = time.monotonic(), False, False
            while time.monotonic() - debut < DUREE_MAX_S and ctx.pages:
                page = ctx.pages[-1]
                try:
                    if not cookies_faits:
                        cookies_faits = _refuser_cookies(page)
                    if not soumis:
                        for frame in page.frames:
                            try:
                                r = frame.evaluate(_JS_CONNEXION_PORTAIL, [identifiant, mot_de_passe])
                            except Exception:
                                continue
                            if r.get("trouve"):
                                bouton = frame.get_by_role(
                                    "button",
                                    name=re.compile(r"se connecter|connexion|sign in|log in|anmelden|continuer|suivant|next", re.I),
                                )
                                if bouton.count():
                                    try:
                                        bouton.first.click(timeout=2000)
                                    except Exception:
                                        pass
                                soumis = True
                                journal("identifiants saisis sur %s" % page.url[:100])
                                break
                    etat = ("Identifiants renseignés pour %s (%s)." % (nom or "ce portail", identifiant)
                            if soumis else "Ouvre la page de connexion du portail : tes identifiants (%s) se rempliront aussitôt." % identifiant)
                    _bandeau(page, "Connexion au portail", [etat, "La session reste ouverte tant que tu gardes cet onglet."])
                except Exception:
                    pass
                time.sleep(2)
    finally:
        verrou.close()
