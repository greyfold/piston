"""Outils partagés pour les tests d'interface Playwright (`-m interface`).

Lance le vrai serveur FastAPI (`jobsearch.web.app:app`) sur un port local éphémère, contre une base,
un profil, des dossiers et un jeton entièrement isolés dans `tmp_path` — jamais `data/`, jamais de
moteur d'IA ni de réseau externe.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from conftest import annonce
from jobsearch import courrier, dossier, entretiens, evaluation, parcours
from jobsearch.web import app as appmod
from jobsearch.web import auth


@dataclass
class ServeurTest:
    url: str
    jeton: str
    reg: Any
    tmp_path: Path
    donnees: dict[str, Any]



def pdf_texte(lignes):
    """Un PDF d'une page A4 aux lignes de texte données (Helvetica), pour l'aperçu page par page et son calque de
    texte sélectionnable."""
    flux = "BT /F1 14 Tf 60 780 Td 20 TL " + " ".join("(%s) '" % l.replace("\\", "").replace("(", "").replace(")", "")
                                                      for l in lignes) + " ET"
    objets = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
              "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
              "/Resources << /Font << /F1 5 0 R >> >> >>",
              "<< /Length %d >>\nstream\n%s\nendstream" % (len(flux), flux),
              "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    sortie, places = "%PDF-1.4\n", []
    for i, o in enumerate(objets, 1):
        places.append(len(sortie))
        sortie += "%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(sortie)
    sortie += "xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1)
    sortie += "".join("%010d 00000 n \n" % p for p in places)
    sortie += "trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objets) + 1, xref)
    return sortie.encode("latin-1")

def _port_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def serveur_piston(reg, tmp_path: Path, monkeypatch, peupler: bool = True):
    """Démarre un serveur uvicorn réel dans un thread dédié pour la durée du test."""
    def _ouvrir_parcours():
        r = type(reg)(reg.chemin)
        parcours._schema(r)
        return r

    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    monkeypatch.setattr(parcours, "ouvrir", _ouvrir_parcours)
    monkeypatch.setattr(dossier, "DATA", tmp_path)
    monkeypatch.setattr(entretiens, "DATA", tmp_path)
    monkeypatch.setattr("jobsearch.pipeline.DATA", tmp_path)
    # La file des retouches ne part pas : les commentaires du scénario restent en attente, figés pour l'écran.
    from jobsearch import retouches
    monkeypatch.setattr(retouches, "lancer_file", lambda emp: None)
    monkeypatch.setattr(retouches, "reprendre", lambda reg_: [])

    donnees = peupler_scenario_complet(reg, tmp_path) if peupler else {}
    port = _port_libre()
    url = f"http://127.0.0.1:{port}"
    tok = auth.jeton()

    cfg = uvicorn.Config(appmod.app, host="127.0.0.1", port=port, log_level="error")
    srv = uvicorn.Server(cfg)
    srv.install_signal_handlers = lambda: None
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()

    # Attendre que le serveur réponde
    limite = time.monotonic() + 10.0
    pret = False
    while time.monotonic() < limite:
        try:
            r = httpx.get(f"{url}/connexion", timeout=0.5)
            if r.status_code == 200:
                pret = True
                break
        except Exception:
            time.sleep(0.05)
    if not pret:
        srv.should_exit = True
        raise RuntimeError("Le serveur de test FastAPI n'a pas démarré à temps.")

    try:
        yield ServeurTest(url=url, jeton=tok, reg=reg, tmp_path=tmp_path, donnees=donnees)
    finally:
        srv.should_exit = True
        t.join(timeout=5.0)


def _evaluation_exemple(note: int = 84, profil_pct: int = 78) -> dict[str, Any]:
    return {
        "note_globale": note,
        "adequation_profil": profil_pct,
        "resume": "Poste très aligné sur la gestion produit et l'accompagnement d'équipes techniques.",
        "arbitrage": "Expérience produit solide ; l'allemand courant est un point d'attention.",
        "pour": ["Expérience confirmée en produit B2B", "Connaissance du marché suisse"],
        "contre": ["Allemand B2 demandé"],
        "criteres": [
            {"critere": "Suisse romande", "etat": "ok", "note": "Basé à Lausanne"},
            {"critere": "Langues", "etat": "incertain", "note": "Allemand souhaité"},
        ],
        "alertes": [
            {"gravite": "moyenne", "signal": "Déplacements fréquents", "extrait": "Déplacements 20 % en Suisse alémanique."}
        ],
        "salaire": {
            "minimum": 120000,
            "maximum": 140000,
            "annonce_l_indique": False,
            "confiance": "moyenne",
            "raisonnement": "Fourchette habituelle en Suisse romande pour ce niveau.",
        },
        "categories": [
            {
                "categorie": "competences",
                "demande": True,
                "note": 88,
                "synthese": "Compétences produit et agiles bien couvertes.",
                "atouts": ["Pilotage de feuille de route produit"],
                "ecarts": [],
            },
            {
                "categorie": "experience",
                "demande": True,
                "note": 82,
                "synthese": "Niveau senior correspondant au périmètre.",
                "atouts": ["5 ans en leadership produit"],
                "ecarts": [],
            },
            {
                "categorie": "formation",
                "demande": False,
                "note": 0,
                "synthese": "Aucun diplôme spécifique exigé.",
                "atouts": [],
                "ecarts": [],
            },
            {
                "categorie": "langues",
                "demande": True,
                "note": 65,
                "synthese": "Français natif, allemand B2 demandé.",
                "atouts": ["Français et anglais courants"],
                "ecarts": ["Allemand professionnel à confirmer"],
            },
        ],
    }


def peupler_scenario_complet(reg, tmp_path: Path) -> dict[str, Any]:
    """Peuple une base riche mais 100 % générique pour éprouver chaque écran et composant."""
    aujourd_hui = dt.date.today()
    demain = (aujourd_hui + dt.timedelta(days=1)).isoformat()
    dans_5j = (aujourd_hui + dt.timedelta(days=5)).isoformat()
    il_y_a_20j = (aujourd_hui - dt.timedelta(days=20)).isoformat()

    # 1. Trois annonces à trancher (pour /trier et section « À trancher »)
    emp_a1 = annonce(
        reg,
        entreprise="Helvetia Produit SA",
        titre="Product Manager Senior",
        lieu="Lausanne",
        statut="A",
        sources=["jobup"],
        url="https://exemple.ch/offres/pm-senior",
        delai_postulation=dans_5j,
        publiee_le=aujourd_hui.isoformat(),
        texte="Mission : piloter la feuille de route produit.\n- Coordonner les équipes\n- Analyser les retours utilisateurs",
    )
    emp_a2 = annonce(
        reg,
        entreprise="Leman Logiciels SA",
        titre="Lead Product Owner",
        lieu="Genève",
        statut="A",
        sources=["job-room"],
        url="https://exemple.ch/offres/lead-po",
        texte="Gestion du backlog et collaboration avec les parties prenantes.",
    )
    emp_b1 = annonce(
        reg,
        entreprise="Alpen Solutions Sàrl",
        titre="Chef de projet numérique",
        lieu="Fribourg",
        statut="B",
        motif="Périmètre partiellement orienté intégration.",
        sources=["jobs-ch"],
        url="https://exemple.ch/offres/chef-projet",
        texte="Coordination de projets numériques en Suisse romande.",
    )

    # 2. Une annonce retenue avec dossier prêt
    emp_ret = annonce(
        reg,
        entreprise="Arc Lémanique Tech",
        titre="Directrice Produit",
        lieu="Morges",
        statut="retenue",
        sources=["jobup"],
        url="https://exemple.ch/offres/dir-produit",
        delai_postulation=dans_5j,
        texte="Direction de la stratégie produit et de l'équipe design.",
    )
    dossier._schema(reg)
    dos_dir = tmp_path / "dossiers" / "arc-lemanique-tech"
    dos_dir.mkdir(parents=True, exist_ok=True)
    modeles_dir = Path(__file__).resolve().parents[1] / "src" / "jobsearch" / "modeles"
    (dos_dir / "CV.pdf").write_bytes(pdf_texte(["Camille Exemple", "Directrice Produit", "Experience",
                                                 "Pilote la strategie produit d'une equipe de six personnes"]))
    (dos_dir / "CV.docx").write_bytes((modeles_dir / "CV.docx").read_bytes())
    (dos_dir / "Lettre.docx").write_bytes((modeles_dir / "Lettre.docx").read_bytes())
    (dos_dir / "analyse.md").write_text("# Analyse\n\nTrès bonne adéquation avec le poste.\n", encoding="utf-8")
    (dos_dir / "fiche.md").write_text("# Fiche d'envoi\n\nVérifier les pièces jointes avant envoi.\n", encoding="utf-8")
    reg.cx.execute(
        "INSERT INTO dossiers (empreinte, etat, debut, fin, chemin) VALUES (?, 'pret', ?, ?, ?)",
        (emp_ret, aujourd_hui.isoformat(), aujourd_hui.isoformat(), str(dos_dir)),
    )
    # Une retouche du CV à valider (carte, tableau Avant / Après, bandeaux) et une préférence retenue
    # (Réglages › Préférences d'écriture). Pas de Lettre.md : sa date déclencherait un rendu PDF.
    (dos_dir / "CV.md").write_text("# Camille Exemple\n## Directrice Produit\n## Expérience\n"
                                   "- Piloté la stratégie produit d'une équipe de six personnes\n", encoding="utf-8")
    from jobsearch import retouches
    retouches._schema(reg)
    reg.cx.execute(
        "INSERT INTO retouches (empreinte, piece, demande, pourquoi, etat, cree_le, decide_le, resume, lecon, portee, "
        "lecon_active) VALUES (?, 'cv', ?, ?, 'gardee', ?, ?, ?, ?, 'generale', 1)",
        (emp_ret, "Chiffre la taille de l'équipe", "Les recruteurs veulent voir que je dirige", aujourd_hui.isoformat(),
         aujourd_hui.isoformat(), "La puce dit la taille de l'équipe.", "Toujours chiffrer la taille des équipes dirigées"))
    reg.cx.execute(
        "INSERT INTO retouches (empreinte, piece, demande, passage, etat, cree_le, resume, changements, ecart, alertes, "
        "refus, faits_nouveaux, lecon, portee, couverture_avant, couverture_apres) "
        "VALUES (?, 'cv', ?, ?, 'a_valider', ?, ?, ?, ?, ?, ?, ?, ?, 'generale', 72, 78)",
        (emp_ret, "Mets la stratégie produit en avant dans le profil", "Piloté la stratégie produit",
         aujourd_hui.isoformat(), "Le profil commence par la stratégie produit ; le reste est inchangé.",
         '[{"avant": "Piloté la stratégie produit", "apres": "Défini et piloté la stratégie produit", '
         '"raison": "La demande vise la stratégie produit.", "verifie": true}]',
         '[{"avant": ["- Piloté la stratégie produit"], "apres": ["- Défini et piloté la stratégie produit"]}]',
         '["La retouche fait échouer : CQ-02 aucun tiret cadratin."]', "Aucun chiffre de chiffre d'affaires dans ton parcours.",
         '["Lancement de deux produits en 2024"]', "Ouvrir le profil sur la compétence clé de l'annonce"))
    # Deux commentaires dans la file du dossier, l'un sur un passage, l'autre sur la pièce entière.
    retouches.commenter(reg, emp_ret, "cv", "Dis plutôt que je l'ai définie", "Piloté la stratégie produit")
    retouches.commenter(reg, emp_ret, "cv", "Plus court : les recruteurs lisent vite")

    # 3. Une annonce en entretien avec fiche d'entretien demain
    emp_ent = annonce(
        reg,
        entreprise="Romandie Services SA",
        titre="Responsable Plateforme",
        lieu="Lausanne",
        statut="entretien",
        sources=["jobup"],
        postulee_le=il_y_a_20j,
        texte="Responsabilité d'une plateforme métier critique.",
    )
    ent_dir = tmp_path / "entretiens"
    ent_dir.mkdir(parents=True, exist_ok=True)
    (ent_dir / f"{emp_ent}.md").write_text(
        f"---\ndate: {demain}\nheure: '10:30'\nlieu: Lausanne\navec: Claire Exemple\n---\n\n"
        "## Préparation\n\n- Présenter les réalisations clés\n- Poser les questions sur l'équipe\n",
        encoding="utf-8",
    )
    # Un premier entretien passé, avec ses notes (onglet Suivi)
    from jobsearch import entretiens
    entretiens.ajouter(reg, emp_ent, {"date": (aujourd_hui - dt.timedelta(days=6)).isoformat(), "heure": "14:00",
                                      "etape": "Entretien RH", "avec": "Claire Exemple, RH",
                                      "lieu": "Visioconférence",
                                      "notes": "## Ce qui a été dit\n\n- Équipe de huit personnes\n- Deuxième tour "
                                               "avec la direction\n\nBonne impression, échange ouvert."})

    # 4. Une candidature envoyée avec relance due
    emp_cand = annonce(
        reg,
        entreprise="Vaudoise Numérique SA",
        titre="Product Strategist",
        lieu="Nyon",
        statut="candidature",
        sources=["job-room"],
        postulee_le=il_y_a_20j,
        prochaine_action="Relancer le recrutement",
        texte="Stratégie produit et analyse de marché.",
    )
    # Sa preuve Job-Room, saisie par l'application et à contrôler (Réglages › Job-Room).
    reg.maj(emp_cand, extra={"jobroom_controle": {"saisie_le": aujourd_hui.isoformat(), "controle_le": None, "valeurs": {
        "date": dt.date.fromisoformat(il_y_a_20j).strftime("%d.%m.%Y"), "entreprise": "Vaudoise Numérique SA",
        "rue": "Route de l'Exemple", "numero": "12", "npa": "1260", "ville": "Nyon", "poste": "Product Strategist",
        "lien": "https://exemple.ch/offres/product-strategist-avec-un-lien-tres-long-pour-eprouver-le-retour-a-la-ligne"}}})

    # 5. Une annonce écartée (statut C)
    emp_c = annonce(
        reg,
        entreprise="Hors Perimetre SA",
        titre="Comptable fiduciaire",
        lieu="Bâle",
        statut="C",
        motif="Hors périmètre métier",
        sources=["jobup"],
        texte="Tenue comptable et bouclement annuel.",
    )

    # Évaluations pour les annonces principales
    evaluation._schema(reg)
    for emp, note, prof in ((emp_a1, 88, 82), (emp_a2, 74, 70), (emp_b1, 56, 52), (emp_ret, 91, 86)):
        ev = _evaluation_exemple(note, prof)
        reg.cx.execute(
            "INSERT INTO evaluations (empreinte, cree_le, modele, version, empreinte_entree, note_globale, adequation_profil, nb_alertes, resultat) "
            "VALUES (?, ?, 'test', 1, 'entree', ?, ?, ?, ?)",
            (emp, aujourd_hui.isoformat(), note, prof, len(ev["alertes"]), json.dumps(ev, ensure_ascii=False)),
        )

    # Passages (runs) pour le volet Notifications et /sante
    reg.cx.execute(
        "INSERT INTO runs (debut, fin, statut, declencheur, resume) VALUES (?,?,?,?,?)",
        (f"{aujourd_hui.isoformat()} 06:30", f"{aujourd_hui.isoformat()} 06:34", "complet", "application", "3 nouvelles annonces évaluées."),
    )
    reg.cx.execute(
        "INSERT INTO runs (debut, fin, statut, declencheur, resume) VALUES (?,?,?,?,?)",
        (f"{il_y_a_20j} 06:30", f"{il_y_a_20j} 06:32", "partiel", "application", "Une source indisponible ; les autres ont tourné."),
    )

    # Courrier à trancher (pour section Courrier + filtre optgroup)
    courrier._schema(reg)
    reg.cx.execute(
        "INSERT INTO courriers (id, recu_le, compte, expediteur, objet, extrait, lien, empreinte, classe, etat, message, lu_le) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "msg-test-1",
            aujourd_hui.isoformat(),
            "Personnel",
            "recrutement@vaudoise-numerique.example",
            "Suite à votre candidature — Product Strategist",
            "Nous souhaitons organiser un premier échange téléphonique la semaine prochaine.",
            "",
            emp_cand,
            "entretien",
            "a_trancher",
            "",
            aujourd_hui.isoformat(),
        ),
    )

    # Base « Ton parcours » avec un poste, un projet et une question d'entretien ouverte
    parcours._schema(reg)
    pid = parcours.ajouter(
        reg,
        "poste",
        "Product Manager — Exemple SA",
        organisation="Exemple SA",
        lieu="Lausanne",
        debut="2021",
        fin="2025",
        detail="Pilotage de la feuille de route produit et animation d'une équipe pluridisciplinaire.",
    )
    parcours.ajouter(
        reg,
        "projet",
        "Refonte de l'espace client",
        parent=pid,
        detail="Réduction du temps d'inscription de 40 %.",
    )
    appui = {
        "fixe": False,
        "pourquoi": "Préciser l'impact mesurable sur les utilisateurs.",
        "appuis": [
            {
                "source": "element",
                "element": pid,
                "libelle": "Product Manager — Exemple SA",
                "passage": "Pilotage de la feuille de route produit",
            }
        ],
    }
    reg.cx.execute(
        "INSERT INTO parcours_echanges (sujet, element, question, reponse, appuis, pose_le) VALUES (?,?,?,?,?,?)",
        (
            parcours.SUJET_PARCOURS,
            pid,
            "Quels résultats chiffrés as-tu obtenus lors de la refonte de l'espace client ?",
            None,
            json.dumps(appui, ensure_ascii=False),
            aujourd_hui.isoformat(),
        ),
    )

    # Consommation de l'IA : quelques appels récents, pour auditer la page remplie (chiffres, tableaux).
    from jobsearch import consommation, moteur
    for nom, entree, cache, sortie, modele in (("évaluation", 1200, 18000, 650, "claude-sonnet-5-5"),
                                                ("dossier", 4200, 21000, 3900, "claude-opus-5-5"),
                                                ("lecture d'une annonce", 900, 0, 240, "claude-haiku-5-5")):
        consommation.noter(moteur.Tache(nom, ""), moteur.Resultat("", usage={
            "input_tokens": entree, "cache_read_input_tokens": cache, "output_tokens": sortie}, modele=modele),
            "claude", reg)

    reg.commit()
    return {
        "a1": emp_a1,
        "a2": emp_a2,
        "b1": emp_b1,
        "retenue": emp_ret,
        "entretien": emp_ent,
        "candidature": emp_cand,
        "ecartee": emp_c,
        "parcours_id": pid,
    }


def ouvrir_contexte(
    browser,
    url: str,
    jeton: str | None = None,
    *,
    color_scheme: str = "light",
    viewport: tuple[int, int] = (1280, 800),
    reduced_motion: str = "no-preference",
):
    """Crée un contexte Playwright avec surveillance stricte des erreurs console/page/réseau."""
    context = browser.new_context(
        color_scheme=color_scheme,
        viewport={"width": viewport[0], "height": viewport[1]},
        reduced_motion=reduced_motion,
        locale="fr-CH",
    )
    if jeton:
        context.add_cookies([{"name": auth.COOKIE, "value": jeton, "url": url}])
    # Chromium sans tête plante (« Target crashed ») sur SpeechRecognition.available() avec
    # processLocally : la dictée locale du navigateur est donc déclarée indisponible ici. Les
    # tests de dictée passent par le pont natif simulé (webkit.messageHandlers.dictee).
    context.add_init_script(
        """
        for (const nom of ['SpeechRecognition', 'webkitSpeechRecognition']) {
          if (window[nom]) {
            window[nom].available = () => Promise.resolve('unavailable');
            window[nom].install = () => Promise.resolve(false);
          }
        }
        """
    )
    page = context.new_page()
    page.set_default_timeout(8000)
    erreurs: dict[str, list[str]] = {"console": [], "page": [], "reseau": []}
    page.on("console", lambda m: erreurs["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: erreurs["page"].append(str(e)))
    page.on(
        "response",
        lambda r: erreurs["reseau"].append(f"{r.status} {r.url}")
        if r.status >= 400 and not r.url.endswith("/favicon.ico")
        else None,
    )
    return context, page, erreurs


# Script d'audit visuel, design-system, contraste WCAG AA et responsive exécuté dans Chromium.
AUDIT_VISUEL_JS = r"""
() => {
  const parseRgba = (s) => {
    if (!s || s === 'transparent') return {r: 0, g: 0, b: 0, a: 0};
    const m = s.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/);
    if (!m) return null;
    return {r: +m[1], g: +m[2], b: +m[3], a: m[4] === undefined ? 1 : +m[4]};
  };
  const composite = (fg, bg) => {
    const a = fg.a + bg.a * (1 - fg.a);
    if (a === 0) return {r: 255, g: 255, b: 255, a: 1};
    return {
      r: (fg.r * fg.a + bg.r * bg.a * (1 - fg.a)) / a,
      g: (fg.g * fg.a + bg.g * bg.a * (1 - fg.a)) / a,
      b: (fg.b * fg.a + bg.b * bg.a * (1 - fg.a)) / a,
      a,
    };
  };
  const lum = (c) => {
    const f = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const ratio = (c1, c2) => {
    const l1 = lum(c1), l2 = lum(c2);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const visible = (el) => {
    if (!el) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) return false;
    if (el.closest('[hidden], .cache, .lecteur, dialog:not([open])')) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0.5 && r.height > 0.5;
  };
  const effectiveBg = (el) => {
    const chain = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const c = parseRgba(getComputedStyle(cur).backgroundColor);
      if (c && c.a > 0) chain.push(c);
      cur = cur.parentElement;
    }
    let acc = {r: 255, g: 255, b: 255, a: 1};
    for (let i = chain.length - 1; i >= 0; i--) acc = composite(chain[i], acc);
    return acc;
  };

  // 1. Débordement horizontal
  const scrollW = document.documentElement.scrollWidth;
  const innerW = window.innerWidth;

  // 2. Polices chargées
  const fonts = Array.from(document.fonts || []).filter(f => f.status === 'loaded').map(f => f.family.replace(/["']/g, ''));

  // 3. Polarité clair/sombre sur body
  const bodyCs = getComputedStyle(document.body);
  const bodyBg = effectiveBg(document.body);
  const bodyFg = parseRgba(bodyCs.color) || {r: 0, g: 0, b: 0, a: 1};

  // 4. Contraste WCAG AA sur les éléments de texte visibles principaux
  const contrastFailures = [];
  const selectors = 'h1, h2, h3, p, a, button, label, th, td, .puce, .aide, .muet, .bandeau, .flash-message, .erreur-champ';
  const nodes = Array.from(document.querySelectorAll(selectors)).slice(0, 260);
  for (const el of nodes) {
    if (!visible(el)) continue;
    // Ignorer les éléments purement conteneurs sans texte direct significatif
    const ownText = Array.from(el.childNodes)
      .filter(n => n.nodeType === 3)
      .map(n => n.textContent.trim())
      .join(' ')
      .trim();
    if (!ownText || ownText.length < 2) continue;
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    const cs = getComputedStyle(el);
    const fgRaw = parseRgba(cs.color);
    if (!fgRaw || fgRaw.a < 0.1) continue;
    const bg = effectiveBg(el);
    const fg = composite(fgRaw, bg);
    const r = ratio(fg, bg);
    const fontSize = parseFloat(cs.fontSize) || 14;
    const weight = parseInt(cs.fontWeight, 10) || 400;
    const large = fontSize >= 24 || (fontSize >= 18.66 && weight >= 700);
    const seuil = large ? 3.0 : 4.5;
    if (r < seuil - 0.15) {
      contrastFailures.push({
        tag: el.tagName.toLowerCase(),
        cls: (el.className || '').toString().slice(0, 40),
        text: ownText.slice(0, 40),
        ratio: Math.round(r * 100) / 100,
        seuil,
      });
    }
  }

  // 5. Taille minimale des cibles cliquables (boutons et liens de navigation)
  const smallTargets = [];
  for (const el of document.querySelectorAll('button, a.bouton, .menu-principal a, .onglets-annonce a, input:not([type=hidden]):not([type=checkbox]):not([type=radio]), select')) {
    if (!visible(el)) continue;
    if (el.classList.contains('lien-neutre') || el.classList.contains('lien-danger') || el.classList.contains('lien-source')) continue;
    const rect = el.getBoundingClientRect();
    if (rect.height < 23.5 || rect.width < 23.5) {
      smallTargets.push({
        tag: el.tagName.toLowerCase(),
        cls: (el.className || '').toString().slice(0, 40),
        text: (el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 30),
        w: Math.round(rect.width),
        h: Math.round(rect.height),
      });
    }
  }

  // 6. Icônes SVG visibles non cassées
  const brokenSvgs = [];
  for (const svg of document.querySelectorAll('svg')) {
    if (!visible(svg)) continue;
    const rect = svg.getBoundingClientRect();
    if (rect.width < 4 || rect.height < 4) {
      brokenSvgs.push({cls: svg.getAttribute('class') || '', w: rect.width, h: rect.height});
    }
  }

  // 7. Titre h1 visible et non coupé
  const h1 = document.querySelector('h1');
  const h1Rect = h1 && visible(h1) ? h1.getBoundingClientRect() : null;

  // 8. Menu latéral adaptatif
  const menu = document.querySelector('aside.menu-lateral');
  const lienEtroit = document.querySelector('.lien-reglages-etroit');
  const piedMenu = document.querySelector('.pied-menu');

  return {
    scrollW,
    innerW,
    overflow: scrollW > innerW + 1,
    fonts: Array.from(new Set(fonts)),
    bodyBgLum: Math.round(lum(bodyBg) * 1000) / 1000,
    bodyFgLum: Math.round(lum(bodyFg) * 1000) / 1000,
    bodyContrast: Math.round(ratio(bodyFg, bodyBg) * 100) / 100,
    contrastFailures,
    smallTargets,
    brokenSvgs,
    h1: h1Rect ? {left: Math.round(h1Rect.left), right: Math.round(h1Rect.right), width: Math.round(h1Rect.width)} : null,
    menuPresent: !!menu,
    lienEtroitVisible: visible(lienEtroit),
    piedMenuVisible: visible(piedMenu),
  };
}
"""


def dossier_captures() -> Path | None:
    d = os.environ.get("PISTON_CAPTURES_DIR", "").strip()
    if not d:
        return None
    p = Path(d)
    p.mkdir(parents=True, exist_ok=True)
    return p
