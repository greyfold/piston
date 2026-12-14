// Écrans des annonces : Offres (liste, filtres, recherche), la page d'une annonce, l'ajout à la main et le choix
// des sources. Mêmes composants Nexus que registre.html, _annonce_detail.html, ajout.html et sources.html.

import DEF from "./definitions.js";
import { ECARTEES, SOURCES, STATUTS } from "./annonces.js";
import { avis, LIBELLES_CATEGORIES, niveauNote } from "./evaluation.js";
import { PIECES } from "./dossier.js";
import { champPuces, entete, etatVide, h, icone } from "./vues.js";

const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];

/** « 3 novembre 2026 » ; `court` : « 3 nov. ». */
export function dateFr(iso, court = false) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  if (!m) return "";
  const mois = MOIS[Number(m[2]) - 1];
  return court ? `${Number(m[3])} ${mois.length > 4 ? mois.slice(0, 3) + "." : mois}` : `${Number(m[3])} ${mois} ${m[1]}`;
}

const libelle = (s) => STATUTS[s] || s;
const puce = (s) => h("span", { class: `puce ${s}` }, libelle(s));
const meta = (f) => `${f.lieu || "lieu ?"}${f.sources && f.sources.length ? ` · ${f.sources.map(nomSource).join(", ")}` : ""}`;
const nomSource = (id) => (id === "ajout" ? "à la main" : (SOURCES.find((s) => s.id === id) || {}).nom || id);

/** « **gras** » d'une ligne en nœuds (texte seulement, jamais de HTML de l'annonce). */
function enLigne(t) {
  return String(t).split(/\*\*(.+?)\*\*/g).map((x, i) => (i % 2 ? h("strong", {}, x) : x)).filter((x) => x !== "");
}

/** Le texte d'une annonce ou d'une pièce (intertitres « # », puces « - », gras) en blocs, ligne par ligne, comme
 *  formatage.annonce_html : une ligne vide ferme un paragraphe ; des puces qui se suivent font une liste. */
export function texteFormate(texte) {
  const blocs = [];
  let para = null;
  let liste = null;
  for (const brute of String(texte || "").split("\n")) {
    const l = brute.trim();
    if (!l) {
      para = null;
      if (liste && liste.dernierVide) liste = null;
      else if (liste) liste.dernierVide = true;
      continue;
    }
    if (/^#{1,6}\s/.test(l)) {
      blocs.push(h("h3", {}, enLigne(l.replace(/^#+\s*/, ""))));
      para = null;
      liste = null;
    } else if (/^[-•*]\s/.test(l)) {
      if (!liste) {
        liste = h("ul");
        blocs.push(liste);
      }
      liste.dernierVide = false;
      liste.append(h("li", {}, enLigne(l.replace(/^[-•*]\s+/, ""))));
      para = null;
    } else {
      liste = null;
      if (para) para.append(h("br"), ...enLigne(l));
      else {
        para = h("p", {}, enLigne(l));
        blocs.push(para);
      }
    }
  }
  return blocs;
}

/** Lien externe sûr : https seulement (une annonce vient d'un site tiers). */
function lienExterne(url, ...enfants) {
  if (!/^https:\/\//i.test(String(url || ""))) return null;
  return h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, ...enfants);
}

function filtrer(liste, { q = "", statut = "", source = "" }) {
  const mot = q.trim().toLowerCase();
  return liste.filter((f) => {
    if (statut === "" && ECARTEES.includes(f.statut)) return false;
    if (statut && statut !== "tous" && f.statut !== statut) return false;
    if (source && !(f.sources || []).includes(source)) return false;
    return !mot || `${f.entreprise} ${f.titre}`.toLowerCase().includes(mot);
  });
}

function bilanRecherche(b) {
  if (!b) return null;
  const t = `Dernière recherche le ${dateFr(b.le)} : ${b.trouvees} annonce${b.trouvees > 1 ? "s" : ""} lue${b.trouvees > 1 ? "s" : ""}, ${b.nouvelles} nouvelle${b.nouvelles > 1 ? "s" : ""}, ${b.ecartees} écartée${b.ecartees > 1 ? "s" : ""} par le pré-tri.`;
  return [h("p", { class: "petit muet" }, t),
    (b.erreurs || []).length ? h("div", { class: "bandeau attention" }, h("span", { class: "point" }),
      h("span", {}, `Une source n'a pas répondu comme prévu : ${b.erreurs.join(" ; ")}.`)) : null];
}

/** Le formulaire qui lance une recherche (bouton principal d'Offres et de son état vide). */
function formRecherche(classe = "go") {
  return h("form", { "data-rechercher-annonces": "" },
    h("button", { class: `bouton ${classe} avec-icone`, type: "submit" }, icone("recherche"), h("span", {}, "Chercher des annonces")),
    h("p", { class: "petit muet", "data-attente": "", "aria-live": "polite", hidden: true }, "Recherche en cours…"),
    h("p", { class: "erreur", "data-erreur": "", role: "alert", hidden: true }));
}

/** Offres : toutes les annonces trouvées, à suivre d'abord (registre.html). */
export function vueOffres(donnees, filtres = {}, ui = {}) {
  const liste = donnees.annonces || [];
  const p = donnees.profil || {};
  const pret = (p.recherche || {}).postes && (p.recherche || {}).postes.length && (p.recherche || {}).cantons && p.recherche.cantons.length;
  const ajout = h("a", { class: "bouton avec-icone", href: "#/offres/ajout" }, icone("plus"), h("span", {}, "Ajouter une annonce"));
  if (!liste.length) {
    return [h("h1", { class: "cache", tabindex: "-1" }, "Offres"),
      etatVide("recherche", "Aucune annonce pour le moment",
        pret ? "Piston lit les sites d'emploi de tes sources pour les postes et les cantons de « Ma recherche », puis range ici les annonces trouvées, retenues ou écartées par le pré-tri."
          : "Remplis d'abord tes postes et tes cantons dans « Ma recherche » : Piston les cherche sur chaque site d'emploi.",
        pret ? formRecherche() : h("a", { class: "bouton go", href: "#/recherche/recherche" }, "Remplir Ma recherche"), ajout),
      bilanRecherche((donnees.recherche || {}).bilan)];
  }
  const parStatut = {};
  const parSource = {};
  for (const f of liste) {
    parStatut[f.statut] = (parStatut[f.statut] || 0) + 1;
    for (const s of f.sources || []) parSource[s] = (parSource[s] || 0) + 1;
  }
  const fiches = filtrer(liste, filtres).sort((a, b) => String(b.vue_le).localeCompare(String(a.vue_le)) || a.titre.localeCompare(b.titre));
  const ecartees = liste.filter((f) => ECARTEES.includes(f.statut)).length;
  const sansFiltre = !filtres.q && !filtres.statut && !filtres.source;
  const affichees = fiches.slice(0, 400);
  const avecMotif = affichees.some((f) => f.motif);
  const avecNote = affichees.some((f) => f.evaluation);
  const aNoter = liste.filter((f) => f.statut === "nouvelle" && f.texte && !f.evaluation).length;
  const cleIa = Object.values(donnees.cles_ia || {}).some((x) => x && x.cle && x.etat !== "refusee");
  const opt = (v, t, sel) => h("option", { value: v, selected: sel }, t);
  let corps;
  if (!fiches.length && sansFiltre) {
    corps = etatVide("recherche", "Aucune annonce à suivre", "Les annonces écartées (non, doublons, expirées) ne s'affichent pas ici ; elles restent consultables.",
      h("button", { class: "bouton go", type: "button", "data-filtre-statut": "C" }, "Voir les non"));
  } else if (!fiches.length) {
    corps = etatVide("recherche", filtres.q ? `Aucun résultat pour « ${filtres.q} »` : "Aucune annonce avec ces filtres",
      "Essaie un autre mot, ou retire un filtre.", h("button", { class: "bouton go", type: "button", "data-filtre-statut": "tous" }, "Tout afficher"));
  } else {
    corps = [
      h("p", { class: "petit muet" }, `${fiches.length} annonce${fiches.length > 1 ? "s" : ""}${sansFiltre ? " à suivre" : ""}${fiches.length > 400 ? " (400 affichées)" : ""}.`,
        sansFiltre && ecartees ? [` ${ecartees} écartée${ecartees > 1 ? "s" : ""} (non, doublons, expirées) : `,
          h("button", { class: "lien", type: "button", "data-filtre-statut": "C" }, "voir les non"), "."] : null),
      h("div", { class: "tableau" }, h("table", {},
        h("thead", {}, h("tr", {}, ["Annonce", "Source", "Statut", avecNote ? "Note" : null, avecMotif ? "Motif" : null, "Vue le"].filter(Boolean).map((t) => h("th", { scope: "col" }, t)))),
        h("tbody", {}, affichees.map((f) => h("tr", {},
          h("td", {}, h("a", { href: `#/annonce/${f.empreinte}` }, f.titre), h("div", { class: "muet petit" }, `${f.entreprise} · ${f.lieu || "lieu ?"}`)),
          h("td", { class: "petit" }, (f.sources || []).map(nomSource).join(", ") || "?", " ",
            lienExterne(f.url, icone("externe")) ? h("a", { class: "lien-neutre lien-externe", href: f.url, target: "_blank", rel: "noopener noreferrer", "aria-label": "Voir l'annonce en ligne" }, icone("externe")) : null),
          h("td", {}, puce(f.statut)),
          avecNote ? h("td", {}, f.evaluation ? notes(f.evaluation.resultat) : null) : null,
          avecMotif ? h("td", { class: "petit" }, String(f.motif || "").slice(0, 140)) : null,
          h("td", { class: "petit" }, dateFr(f.vue_le, true))))))),
    ];
  }
  return [
    h("header", { class: "entete-page" }, h("div", { class: "ligne-entete-page" },
      h("div", { class: "titre-entete-page" }, h("h1", { tabindex: "-1" }, "Offres")),
      h("div", { class: "actions-entete" }, ajout, pret ? formRecherche("go") : null))),
    bilanRecherche((donnees.recherche || {}).bilan),
    aNoter || ui.occupe === "evaluer-toutes" ? h("div", { class: "bandeau info" }, icone("info"),
      ui.occupe === "evaluer-toutes" ? h("span", { role: "status", "data-progres-evaluation": "" }, "Évaluation en cours…")
        : [h("span", {}, `${aNoter} annonce${aNoter > 1 ? "s" : ""} à trancher sans note. ${cleIa ? "L'IA les note d'après ta base « Ton parcours » ; chaque note est facturée par ton fournisseur." : "Ajoute ta clé d'IA pour les faire noter."}`),
          cleIa ? h("button", { class: "bouton petit", type: "button", "data-evaluer-toutes": "", disabled: ui.occupe || null }, "Évaluer avec l'IA")
            : h("a", { class: "bouton petit", href: "#/cles-ia" }, "Ajouter ma clé")]) : null,
    h("form", { class: "filtres", role: "search", "data-filtres-offres": "" },
      h("input", { type: "text", name: "q", value: filtres.q || "", placeholder: "Entreprise ou intitulé", "aria-label": "Chercher une entreprise ou un intitulé" }),
      h("select", { name: "statut", "aria-label": "Statut" },
        opt("", "À suivre (sans les non)", !filtres.statut), opt("tous", "Tous les statuts", filtres.statut === "tous"),
        Object.keys(STATUTS).filter((s) => parStatut[s]).map((s) => opt(s, `${libelle(s)[0].toUpperCase()}${libelle(s).slice(1)} (${parStatut[s]})`, filtres.statut === s))),
      h("select", { name: "source", "aria-label": "Source" }, opt("", "Toutes les sources", !filtres.source),
        Object.entries(parSource).map(([s, n]) => opt(s, `${nomSource(s)} (${n})`, filtres.source === s)))),
    corps,
  ];
}

/** Ce que la personne décide d'une annonce (macro decision) ; les boutons suivent son statut. */
function decision(f) {
  const raisons = DEF.pretri.raisons || {};
  const tags = (groupe, liste) => [h("span", { class: "groupe" }, groupe),
    (liste || []).map((r) => h("label", {}, h("input", { type: "checkbox", name: "raisons", value: r }), r))];
  const bouton = (type, texte, classe = null) => h("button", { class: classe, name: "type", value: type }, texte);
  let boutons;
  if (["nouvelle", "A", "B"].includes(f.statut)) boutons = [bouton("go", "Oui", "go"), f.statut === "B" ? null : bouton("attendre", "Peut-être"), bouton("pasgo", "Non", "non")];
  else if (f.statut === "retenue") boutons = [bouton("candidature", "Candidature envoyée", "go"), bouton("pasgo", "Non, finalement", "non")];
  else if (["candidature", "entretien", "offre"].includes(f.statut)) boutons = [f.statut === "candidature" ? bouton("entretien", "Entretien obtenu", "go") : null, f.statut === "entretien" ? bouton("offre", "Offre reçue", "go") : null, bouton("refus", "Refus", "non")];
  else boutons = [bouton("remettre", "Remettre à trancher")];
  return h("form", { class: "decision", "data-decision": f.empreinte },
    ["nouvelle", "A", "B", "retenue"].includes(f.statut) ? h("details", { class: "raisons" },
      h("summary", {}, "Pourquoi ? (un clic, facultatif)", icone("chevron", "icone chevron")),
      h("div", { class: "tags" }, tags("Pour", raisons.pour), tags("Contre", raisons.contre))) : null,
    h("div", { class: "boutons" },
      h("input", { class: "note", type: "text", name: "note", maxlength: "500", placeholder: "Note (facultatif)", "aria-label": "Note" }),
      boutons),
    h("p", { class: "erreur", "data-erreur": "", role: "alert", hidden: true }));
}

const verifs = (pour, contre, [lp, lc] = ["Pour : ", "Contre : "]) => ((pour || []).length || (contre || []).length
  ? h("ul", { class: "verifs" },
    (pour || []).map((a) => h("li", { class: "ok" }, h("span", { class: "marque-verif" }, icone("coche")), h("span", {}, h("span", { class: "cache" }, lp), a))),
    (contre || []).map((x) => h("li", { class: "ko" }, h("span", { class: "marque-verif" }, icone("fermer")), h("span", {}, h("span", { class: "cache" }, lc), x))))
  : null);

/** Les deux chiffres et l'avis (macro notes). */
export function notes(ev) {
  const a = avis(ev.note_globale, ev.adequation_profil, ev.criteres);
  return h("div", { class: "notes" },
    h("span", { class: `note-glob ${ev.note_globale >= 80 ? "haute" : ev.note_globale >= 50 ? "moyenne" : "basse"}`, title: "Adéquation globale : profil, annonce et critères" }, String(ev.note_globale), h("small", {}, "/100")),
    h("span", { class: "note-profil", title: "Part des exigences majeures couvertes par le profil" }, `Profil ${ev.adequation_profil} %`),
    h("span", { class: `puce ${a.classe}`, title: `Avis tiré de la moyenne de la note et du profil (${a.moyenne} %) : oui dès 50 %` }, `IA : ${a.libelle.toLowerCase()}`));
}

/** La carte Adéquation (onglet du même nom sur le bureau). */
function carteAdequation(f, ui) {
  const e = f.evaluation;
  const r = e ? e.resultat : null;
  const bouton = h("button", { class: "discret petit", type: "button", "data-evaluer": f.empreinte, disabled: ui.occupe || null }, e ? "Réévaluer" : "Évaluer avec l'IA");
  const corps = [];
  if (ui.occupe === `evaluer:${f.empreinte}`) corps.push(h("p", { class: "muet", role: "status" }, "Évaluation en cours…"));
  else if (!r) corps.push(h("p", { class: "petit muet ligne-carte" }, f.texte ? "Pas encore évaluée." : "Pas de texte : rien à évaluer."));
  else {
    const a = avis(r.note_globale, r.adequation_profil, r.criteres);
    const ko = (r.criteres || []).filter((c) => c.etat === "ko");
    const doute = (r.criteres || []).filter((c) => c.etat === "incertain");
    const cats = (r.categories || []).filter((c) => c.demande);
    const sans = (r.categories || []).filter((c) => !c.demande).map((c) => (LIBELLES_CATEGORIES[c.categorie] || c.categorie).toLowerCase());
    corps.push(notes(r),
      ko.length || doute.length ? h("div", { class: "criteres-carte" },
        ko.map((c) => h("span", { class: "crit ko", title: c.note }, `✕ ${c.critere}`)),
        doute.map((c) => h("span", { class: "crit doute", title: c.note }, `? ${c.critere}`))) : null,
      h("p", { class: "resume-evaluation" }, r.resume),
      r.arbitrage ? h("p", { class: "petit" }, h("b", {}, a.divergence ? "Pour trancher : " : "En bref : "), r.arbitrage) : null,
      verifs(r.pour, r.contre),
      cats.length ? h("div", { class: "chiffres", role: "list", "aria-label": "Adéquation par catégorie" }, cats.map((c) => {
        const jauge = h("i");
        jauge.style.width = `${c.note}%`;
        const niv = niveauNote(c.note);
        return h("div", { class: `chiffre ${niv === "haute" ? "atteint" : niv === "basse" ? "chaud" : ""}`.trim(), role: "listitem" },
          h("b", {}, String(c.note), h("small", {}, "/100")), h("span", {}, LIBELLES_CATEGORIES[c.categorie]), h("div", { class: "jauge", "aria-hidden": "true" }, jauge));
      })) : null,
      sans.length ? h("p", { class: "petit muet" }, `Rien d'exigé dans l'annonce pour : ${sans.join(", ")}.`) : null,
      (r.alertes || []).length ? h("div", { class: "alertes", role: "note" }, h("b", {}, "⚠ Signaux à vérifier"),
        h("ul", {}, r.alertes.map((x) => h("li", { class: x.gravite }, x.signal, h("q", { lang: f.langue || null }, x.extrait))))) : null,
      h("p", { class: "petit muet ligne-carte" }, `Angle : ${r.angle} · évaluée le ${dateFr(e.cree_le, true)}${f.texte_origine !== "plateforme" ? " · sur un résumé, pas l'original" : ""}`),
      cats.length ? h("details", {}, h("summary", { class: "petit" }, "Atouts et écarts par catégorie", icone("chevron", "icone chevron")),
        cats.map((c) => [h("h4", { class: "section-base" }, `${LIBELLES_CATEGORIES[c.categorie]} · ${c.note}/100`), h("p", { class: "petit" }, c.synthese), verifs(c.atouts, c.ecarts, ["Atout : ", "Écart : "])])) : null,
      (r.criteres || []).length || (r.exigences || []).length ? h("details", { class: "detail-criteres" },
        h("summary", { class: "petit" }, "Critères et exigences", icone("chevron", "icone chevron")),
        h("div", { class: "tableau" }, h("table", {}, h("tbody", {}, (r.criteres || []).map((c) => h("tr", {},
          h("td", { class: "petit" }, c.critere), h("td", {}, h("span", { class: `puce ${c.etat === "ko" ? "retard" : c.etat === "ok" ? "B" : ""}`.trim() }, c.etat)), h("td", { class: "petit" }, c.note)))))),
        h("div", { class: "tableau" }, h("table", {}, h("tbody", {}, (r.exigences || []).map((x) => h("tr", {},
          h("td", { class: "petit", lang: f.langue || null }, x.exigence), h("td", { class: "petit muet" }, LIBELLES_CATEGORIES[x.categorie] || ""),
          h("td", {}, h("span", { class: `puce ${x.couverture === "oui" ? "B" : x.couverture === "non" ? "retard" : ""}`.trim() }, x.couverture)), h("td", { class: "petit" }, x.appui))))))) : null);
  }
  return h("section", { class: "carte", id: "evaluation", "aria-labelledby": "evaluation-titre" },
    h("div", { class: "tete" }, h("h2", { class: "titre-carte", id: "evaluation-titre" }, "Adéquation"), f.texte ? bouton : null),
    corps);
}

/** La carte Dossier : analyse, CV et lettre, à lire ici et à télécharger en Word. */
function carteDossier(f, ui) {
  const d = f.dossier;
  const enCours = ui.occupe === `dossier:${f.empreinte}`;
  const titre = h("h2", { class: "titre-carte", id: "dossier-titre" }, "Dossier de candidature");
  if (!d) {
    return h("section", { class: "carte", id: "dossier", "aria-labelledby": "dossier-titre" },
      h("div", { class: "tete" }, h("div", {}, titre,
        h("p", { class: "meta" }, "L'IA écrit l'analyse de l'annonce, le CV adapté et la lettre, à partir de ta base « Ton parcours » seulement."))),
      enCours ? h("p", { class: "muet", role: "status", "data-progres-dossier": "" }, "Préparation du dossier…")
        : h("div", { class: "boutons" }, h("button", { class: "bouton go", type: "button", "data-produire-dossier": f.empreinte, disabled: ui.occupe || !f.texte || null }, "Préparer le dossier")));
  }
  const piece = PIECES.some(([k]) => k === ui.piece) ? ui.piece : "cv";
  const lien = (k, nom) => h("a", { href: `#/annonce/${f.empreinte}`, class: k === piece ? "actif" : null, "aria-current": k === piece ? "true" : null, dataset: { piece: k } }, nom);
  return h("section", { class: "carte fichiers-a-joindre", id: "dossier", "aria-labelledby": "dossier-titre" },
    h("div", { class: "tete" }, h("div", {}, titre,
      h("p", { class: "meta" }, `Écrit le ${dateFr(d.cree_le)}. Relis-le, télécharge le CV et la lettre en Word, puis joins-les au formulaire officiel.`))),
    h("ul", { class: "liste-fichiers" }, [["cv", "CV"], ["lettre", "Lettre"]].map(([k, nom]) => h("li", {},
      icone("dossier"), h("span", { class: "nom-fichier" }, h("b", {}, nom), h("span", { class: "puce" }, "DOCX")),
      h("button", { class: "bouton petit avec-icone", type: "button", dataset: { telechargerPiece: k, empreinte: f.empreinte }, "aria-label": `Télécharger ${nom} en Word` }, icone("exporter"), h("span", {}, "Télécharger"))))),
    h("nav", { class: "onglets-docs", "aria-label": "Pièces du dossier" }, PIECES.map(([k, nom]) => lien(k, nom))),
    h("div", { class: "texte-annonce", lang: piece === "analyse" ? null : f.langue || null }, texteFormate(piece === "lettre" ? d.pieces.lettre.split("\n---").slice(-1)[0] : d.pieces[piece])),
    h("div", { class: "boutons" }, enCours ? h("p", { class: "muet", role: "status", "data-progres-dossier": "" }, "Préparation du dossier…")
      : h("button", { class: "discret petit", type: "button", "data-produire-dossier": f.empreinte, disabled: ui.occupe || null }, "Refaire le dossier")));
}

/** La page d'une annonce (_annonce_detail.html) : décision, adéquation, dossier, sources, texte et journal. */
export function vueAnnonce(donnees, emp, ui = {}) {
  const f = (donnees.annonces || []).find((x) => x.empreinte === emp);
  if (!f) {
    return [h("a", { class: "retour", href: "#/offres" }, icone("precedent"), " Offres"), h("h1", { tabindex: "-1" }, "Annonce introuvable"),
      h("p", { class: "muet" }, "Elle a peut-être été oubliée : les plus anciennes annonces écartées ne sont pas gardées.")];
  }
  const postuler = f.url_postuler || f.url;
  const champs = [
    f.sources && f.sources.length ? ["Trouvée sur", f.sources.map(nomSource).join(", ")] : null,
    f.url ? ["Annonce", lienExterne(f.url, "voir en ligne") || f.url] : null,
    f.url_postuler ? ["Postuler", lienExterne(f.url_postuler, "formulaire officiel") || f.url_postuler] : null,
    f.publiee_le ? ["Publiée", dateFr(f.publiee_le)] : null,
    f.fin_publication ? ["En ligne jusqu'au", dateFr(f.fin_publication)] : null,
    f.taux_max ? ["Taux", f.taux_min && f.taux_min !== f.taux_max ? `${f.taux_min} – ${f.taux_max} %` : `${f.taux_max} %`] : null,
    f.motif ? ["Pré-tri", `${f.motif}${f.passe_ecart !== null && f.passe_ecart !== undefined ? ` (passe ${f.passe_ecart})` : ""}`] : null,
    f.postulee_le ? ["Envoyée", dateFr(f.postulee_le)] : null,
    (f.raison_decision || []).length || f.raison_note ? ["Raisons", [(f.raison_decision || []).join(", "), f.raison_note].filter(Boolean).join(" · ")] : null,
  ].filter(Boolean);
  return [
    h("header", { class: "entete-page" },
      h("a", { class: "retour", href: "#/offres" }, icone("precedent"), h("span", {}, "Offres")),
      h("div", { class: "ligne-entete-page" },
        h("div", { class: "titre-entete-page" }, h("h1", { class: "titre-entete", tabindex: "-1" }, f.titre), h("p", { class: "sous-titre-entete" }, f.entreprise)),
        h("div", { class: "actions-entete" },
          postuler && lienExterne(postuler) ? h("a", { class: "bouton avec-icone", href: postuler, target: "_blank", rel: "noopener noreferrer" }, icone("externe"), h("span", {}, "Postuler sur le site")) : null,
          h("button", { class: "bouton discret avec-icone", type: "button", "data-oublier-annonce": f.empreinte }, icone("corbeille"), h("span", {}, "Oublier")))),
      h("p", { class: "meta-entete" }, meta(f), " · ", puce(f.statut)),
      decision(f)),
    h("div", { class: "pile" },
      ["retenue", "candidature", "entretien", "offre"].includes(f.statut) || f.dossier ? carteDossier(f, ui) : null,
      carteAdequation(f, ui),
      h("div", { class: "carte" }, h("dl", { class: "champs" }, champs.map(([dt, dd]) => [h("dt", {}, dt), h("dd", {}, dd)]))),
      f.texte_origine !== "plateforme" && f.texte ? h("div", { class: "bandeau attention" }, h("span", { class: "point" }),
        h("span", {}, "Seul un extrait de l'annonce a été lu : l'original est sur le site.")) : null,
      f.texte ? h("div", { class: "texte-annonce", lang: f.langue || null }, texteFormate(f.texte))
        : h("p", { class: "muet" }, ECARTEES.includes(f.statut) ? "Le texte d'une annonce écartée n'est pas gardé, pour alléger ton coffre." : "Pas de texte pour cette annonce."),
      (f.journal || []).length ? h("div", { class: "carte" }, h("h2", { class: "titre-carte" }, "Journal"),
        h("ul", { class: "journal" }, [...f.journal].reverse().map((j) => h("li", {}, h("time", { datetime: j.le }, dateFr(j.le, true)), j.texte)))) : null),
  ];
}

/** Ajouter une annonce à la main (ajout.html) : son texte collé, et son lien s'il y en a un. */
export function vueAjoutAnnonce() {
  const champ = (nom, lib, attrs = {}) => h("div", { class: "champ" }, h("label", { for: `ajout-${nom}` }, lib),
    h(attrs.textarea ? "textarea" : "input", { id: `ajout-${nom}`, name: nom, ...attrs, textarea: null }));
  return [
    ...entete("Ajouter une annonce", "Une annonce vue ailleurs (le site d'un employeur, un journal, un message) : colle son texte, Piston la range avec les autres et lui applique le pré-tri.", ["#/offres", "Offres"]),
    h("form", { class: "carte formulaire", "data-ajout-annonce": "", novalidate: true },
      champ("titre", "Intitulé du poste", { type: "text", required: true, maxlength: "200", autocomplete: "off" }),
      champ("entreprise", "Employeur", { type: "text", required: true, maxlength: "200", autocomplete: "off" }),
      champ("lieu", "Lieu", { type: "text", maxlength: "120", autocomplete: "off" }),
      champ("url", "Lien de l'annonce (facultatif)", { type: "url", placeholder: "https://…", maxlength: "2000", autocomplete: "off" }),
      champ("texte", "Texte de l'annonce", { textarea: true, rows: "12", maxlength: "30000" }),
      h("p", { class: "erreur", "data-erreur": "", role: "alert", hidden: true }),
      h("div", { class: "actions" }, h("button", { class: "go", type: "submit" }, "Ajouter"))),
  ];
}

/** Les sources d'annonces (sources.html, réduit aux sites que le navigateur peut lire par le relais). */
export function vueSources(donnees) {
  const actives = new Set((donnees.recherche || {}).sources_actives || SOURCES.map((s) => s.id));
  return [
    ...entete("Sources d'annonces", "Les sites d'emploi que Piston lit pour toi. Leurs pages publiques passent par le serveur de Piston, qui ne garde rien : ce que tu cherches et ce qui est trouvé reste chiffré dans ton coffre.", ["#/reglages", "Réglages"]),
    h("form", { class: "carte formulaire", "data-sources": "" },
      champPuces("sources", "Sites à lire", SOURCES.map((s) => [s.id, s.nom]), [...actives], "sources"),
      h("ul", { class: "petit muet" }, SOURCES.map((s) => h("li", {}, `${s.nom} : ${s.nature}.`))),
      h("p", { class: "erreur", "data-erreur": "", role: "alert", hidden: true }),
      h("div", { class: "actions" }, h("button", { class: "go", type: "submit" }, "Enregistrer"))),
  ];
}
