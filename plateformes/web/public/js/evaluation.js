// La note d'adéquation d'une annonce, par l'IA de la personne : portage d'evaluation.py et d'adequation.py.
// Une note globale sur 100, l'adéquation du profil aux exigences, l'état de chaque critère, l'analyse par
// catégorie, les signaux d'alerte cités mot pour mot. L'avis (oui, peut-être, non) se calcule ici, pas par
// l'IA. Le profil envoyé est la base « Ton parcours » ; la consigne est la même que sur le bureau. Pas de DOM.

import DEF from "./definitions.js";
import { lire } from "./profil.js";
import { documentParcours, prenom } from "./parcours.js";
import { intitules, noter, postes } from "./annonces.js";

export const VERSION = "5";          // celle d'evaluation.py : une note d'une autre version est refaite
export const PASSE_IA = 2;
const SEUIL_OUI = 50;
const SEUIL_PEUT_ETRE = 40;
const CHIFFRE_HAUT = 60;
const CHIFFRE_BAS = 40;
const MAX_RAISONS = 3;
const MAX_POINTS = 4;
export const AVIS = { oui: ["A", "Oui"], "peut-etre": ["B", "Peut-être"], non: ["C", "Non"] };

export class EvaluationImpossible extends Error {}

// --- Catégories (adequation.py) ---------------------------------------------------------------------------------

export const CATEGORIES = [
  ["competences", "Compétences", "savoir-faire, méthodes, outils et technologies exigés, et qualités attendues quand l'annonce les nomme"],
  ["experience", "Expérience", "années et niveau d'expérience, secteur, type de structure, périmètre et responsabilités (équipe, budget) déjà tenus"],
  ["formation", "Formation", "diplômes, titres et certifications exigés ou souhaités"],
  ["langues", "Langues", "langues exigées et leur niveau"],
];
const CLES = CATEGORIES.map((c) => c[0]);
export const LIBELLES_CATEGORIES = Object.fromEntries(CATEGORIES.map(([c, l]) => [c, l]));

const REGLE_CATEGORIES = "- categories : analyse l'adéquation catégorie par catégorie, une entrée pour chacune : "
  + CATEGORIES.map(([c, , quoi]) => `${c} (${quoi})`).join(" ; ")
  + ". Pour chacune, note de 0 à 100 la part de ce que l'annonce demande que le profil couvre réellement, "
  + "comme un recruteur la mesurerait : une exigence impérative non couverte pèse plus qu'un souhait. "
  + "Dis en une phrase ce qui est demandé et où en est le profil, puis les atouts (avec leur preuve dans le "
  + "profil) et les écarts. Si l'annonce ne demande rien dans une catégorie, demande = faux, note 0, listes "
  + "vides : ne suppose pas d'exigence qu'elle ne formule pas. Chaque exigence de la liste « exigences » "
  + "porte la catégorie dont elle relève.";

/** Une entrée par catégorie connue, dans l'ordre, notes bornées, au plus 4 atouts et écarts (adequation.normaliser). */
export function normaliserCategories(categories) {
  const vues = new Map();
  const propres = (pts) => (pts || []).map((p) => String(p || "").trim()).filter(Boolean).slice(0, MAX_POINTS);
  for (const c of categories || []) {
    if (!CLES.includes(c.categorie) || vues.has(c.categorie)) continue;
    vues.set(c.categorie, {
      ...c, note: c.demande ? Math.max(0, Math.min(100, Math.round(c.note || 0))) : 0,
      atouts: c.demande ? propres(c.atouts) : [], ecarts: c.demande ? propres(c.ecarts) : [], synthese: String(c.synthese || "").trim(),
    });
  }
  return CLES.filter((k) => vues.has(k)).map((k) => vues.get(k));
}

export const niveauNote = (n) => (n >= 80 ? "haute" : n >= 60 ? "moyenne" : "basse");

// --- Critères du profil, en phrases (profil.lignes_criteres) -------------------------------------------------

const CONTRATS_COURTS = {
  cdi: "CDI", "cdd-2ans": "CDD de 2 ans ou plus", "cdd-long": "CDD de 12 à 24 mois", "cdd-moyen": "CDD de 6 à 12 mois",
  "cdd-court": "CDD de moins de 6 mois", "cdd-cdi": "CDD pouvant déboucher sur un CDI", remplacement: "remplacement",
  mission: "mission ou intérim", freelance: "freelance ou mandat",
};
const choix = (cle) => Object.fromEntries((DEF.criteres.find((c) => c.cle === cle) || { choix: [] }).choix || []);

export function lignesCriteres(d) {
  d = d && typeof d === "object" && !Array.isArray(d) ? d : {};
  const out = [];
  const trajet = choix("trajet");
  if (d.trajet in trajet) out.push(`trajet : ${trajet[d.trajet]} au plus${d.trajet_depuis ? ` depuis ${d.trajet_depuis}` : ""}`);
  const tele = choix("teletravail");
  if (d.teletravail in tele) out.push(d.teletravail === "5" ? "télétravail : entièrement à distance" : `télétravail : ${tele[d.teletravail]} au moins`);
  const mini = d.taux_min;
  const maxi = d.taux_max ?? 100;
  if (mini && !(mini === 100 && maxi === 100)) out.push(`taux d'activité : ${mini === maxi ? `${mini} %` : `${mini} à ${maxi} %`}`);
  const contrats = Object.keys(CONTRATS_COURTS).filter((c) => (d.contrats || []).includes(c));
  if (contrats.length && contrats.length < Object.keys(CONTRATS_COURTS).length) {
    out.push(contrats.length === 1 && contrats[0] === "cdi" ? "contrat : durée indéterminée seulement" : `contrat : ${contrats.map((c) => CONTRATS_COURTS[c]).join(", ")}`);
  }
  if ((d.langues || []).length) out.push(`langues de travail : ${d.langues.join(", ")}`);
  if (d.encadrement === "non") out.push("encadrement : pas d'équipe à encadrer");
  if (d.encadrement === "oui") out.push("encadrement : une équipe à encadrer");
  if ((d.organisations || []).length && d.organisations.length < Object.keys(choix("organisations")).length) out.push(`organisation : ${d.organisations.join(" ou ")}`);
  if ((d.secteurs_exclus || []).length) out.push(`secteurs exclus : ${d.secteurs_exclus.join(", ")}`);
  if (d.heures_max) out.push(`temps de travail : ${d.heures_max} heures par semaine au plus`);
  if (d.vacances_min) out.push(`vacances : ${d.vacances_min} semaines au moins`);
  if (d.deplacements === "non") out.push("déplacements : aucun");
  if (d.deplacements === "occasionnels") out.push("déplacements : occasionnels seulement");
  if (d.a_eviter) out.push(`à éviter : ${d.a_eviter}`);
  for (const x of d.autres || []) out.push(x);
  return out;
}

const ROMANDS = ["GE", "VD", "VS", "FR", "NE", "JU"];
export function region(p) {
  const codes = (lire(p, "recherche.cantons") || []).filter((c) => DEF.cantons.some(([k]) => k === c));
  if (!codes.length) return lire(p, "identite.pays") || "";
  if (codes.every((c) => ROMANDS.includes(c))) return "Suisse romande";
  if (codes.every((c) => c === "TI")) return "Suisse italienne";
  if (!codes.some((c) => ROMANDS.includes(c) || c === "TI")) return "Suisse alémanique";
  return "Suisse";
}

const NOMBRES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze"];
const listeOu = (xs) => (xs.length <= 2 ? xs.join(" ou ") : `${xs.slice(0, -1).join(", ")}, ou ${xs[xs.length - 1]}`);

// --- Schéma et consigne ------------------------------------------------------------------------------------------

const S = (description = "") => ({ type: "string", description });
const N = (description) => ({ type: "integer", minimum: 0, maximum: 100, description });
const L = (items, description = "") => ({ type: "array", items, description });
const objet = (props) => ({ type: "object", properties: props, required: Object.keys(props), additionalProperties: false });

export function schema(p) {
  const criteres = lignesCriteres(lire(p, "evaluation.criteres")).map((l) => l.split(":")[0].trim());
  const angles = lire(p, "evaluation.angles") || [];
  return objet({
    perimetre: { type: "string", enum: ["dans", "limite", "hors"], description: "le métier de l'annonce est-il un des postes visés ? hors = une autre profession, sans rapport ; limite = poste voisin ; dans = oui" },
    perimetre_motif: S("une phrase en français : quel métier l'annonce décrit, et pourquoi il est dans, à la limite ou hors des postes visés"),
    note_globale: N("0 à 100 : profil × annonce × critères"),
    adequation_profil: N("0 à 100 : part des exigences majeures réellement couvertes par le profil"),
    pour: L(S(), "au plus 3 raisons concrètes de postuler, en français"),
    contre: L(S(), "au plus 3 raisons concrètes de ne pas postuler, en français ; vide si aucune"),
    arbitrage: S("une phrase en français : ce qui doit faire trancher, surtout quand la note globale et l'adéquation du profil divergent"),
    angle: S(angles.length ? listeOu(angles) : "l'angle de candidature le plus fort pour cette annonce"),
    resume: S("deux phrases en français : pourquoi cette note"),
    criteres: L(objet({
      critere: S(criteres.length ? criteres.join(", ") : "un des critères non négociables du profil"),
      etat: { type: "string", enum: ["ok", "ko", "incertain"] },
      note: S("une phrase en français, fondée sur l'annonce"),
    })),
    exigences: L(objet({
      exigence: S("exigence majeure, formulée dans la langue de l'annonce"),
      couverture: { type: "string", enum: ["oui", "partiel", "non"] },
      categorie: { type: "string", enum: CLES, description: "la catégorie dont relève l'exigence" },
      appui: S("preuve du profil (E-n, poste, certification) ou écart, en français ; vide si rien"),
    })),
    categories: L(objet({
      categorie: { type: "string", enum: CLES },
      demande: { type: "boolean", description: "faux si l'annonce n'exige ni ne souhaite rien dans cette catégorie" },
      note: N("part de ce que l'annonce demande dans cette catégorie que le profil couvre ; 0 si demande est faux"),
      synthese: S("une phrase en français : ce qui est demandé et où en est le profil"),
      atouts: L(S(), "au plus 4 points du profil qui répondent à la demande, en français, avec la preuve"),
      ecarts: L(S(), "au plus 4 points demandés que le profil ne couvre pas ou seulement en partie, en français ; vide si aucun"),
    })),
    alertes: L(objet({
      gravite: { type: "string", enum: ["forte", "moyenne"] },
      signal: S("ce que le passage laisse craindre, en français"),
      extrait: S("citation exacte de l'annonce, 25 mots au plus, dans sa langue"),
    })),
  });
}

const CONSIGNE = `Tu évalues des offres d'emploi pour %(prenom)s, qui cherche %(poste)s. %(postes)s Tu reçois son profil (critères, base d'expérience) puis une annonce. Tu ne décides rien : tu aides %(prenom)s à trancher vite.

Règles :
- perimetre : d'abord, le métier que l'annonce décrit est-il un des postes visés ? « hors » seulement si c'est une autre profession, sans rapport avec ces postes ni avec le parcours (soins, cuisine, bâtiment, production industrielle, vente… quand aucun poste visé n'en relève), même si l'intitulé emprunte un mot comme « chef », « responsable » ou « manager ». « limite » pour un poste voisin ou une variante plausible. « dans » sinon. Le doute profite à l'annonce : jamais « hors » sur un doute. Dis en une phrase (perimetre_motif) quel métier c'est.
- Rien d'inventé. Une compétence ou un fait n'est couvert que s'il figure dans le profil ; cite la preuve (E-n, poste, certification). Sinon c'est un écart, dis-le.
- Les exigences et les extraits restent dans la langue de l'annonce, mot pour mot : ils serviront de mots-clés au CV et à la lettre. Tes explications sont en français.
- note_globale (0-100) combine trois choses : l'adéquation du profil, le respect des critères non négociables de %(prenom)s, et l'intérêt du poste au regard de ses critères%(interet)s. Un critère non négociable clairement violé plafonne la note à 40. 80 et plus : à ne pas rater. 50-79 : à regarder. Moins de 40 : probablement non.
- adequation_profil (0-100) : seulement la couverture des exigences majeures de l'annonce (3 à 6 exigences) par le profil, comme un recruteur la mesurerait.
%(categories)s
- criteres : évalue %(criteres)s. « incertain » quand l'annonce ne permet pas de conclure.
- alertes : seulement des signaux présents dans le texte, cités mot pour mot, qui font penser à une entreprise malsaine ou à des conditions très contraignantes : disponibilité permanente, heures supplémentaires attendues, astreintes, déplacements très fréquents, « résistance au stress » en exigence, poste fourre-tout (trois métiers en un), objectifs irréalistes, turnover ou poste republié, période d'essai ou clause anormale, rémunération floue ou à la commission, culture « famille » ou « hustle ». Aucune alerte si rien de tel n'apparaît : une liste vide est une bonne réponse. N'invente jamais un signal.
- L'avis se tire de la moyenne de note_globale et d'adequation_profil : %(oui)s et plus, oui ; un peu en dessous, ou quand les deux chiffres divergent, peut-être ; nettement en dessous, non. Ne force pas les chiffres pour obtenir un avis : mesure, l'avis suit.
- pour, contre (3 au plus chacun) : les raisons concrètes de postuler et de ne pas postuler (critères, intérêt du poste, exigences couvertes ou non, conditions). arbitrage : une phrase qui dit ce qui doit faire trancher %(prenom)s. Quand le profil couvre bien les exigences mais que la note globale est basse (un critère violé, un poste peu intéressant), ou l'inverse, dis précisément d'où vient l'écart. C'est une aide, %(prenom)s tranche.`;

export function consigne(donnees) {
  const p = donnees.profil || {};
  const niveau = String(lire(p, "recherche.niveau") || "").toLowerCase();
  const reg = region(p);
  const criteres = lignesCriteres(lire(p, "evaluation.criteres"));
  const interet = [(lire(p, "evaluation.activites") || []).join(", "), lire(p, "evaluation.interet") || ""].filter(Boolean).join(" ; ");
  const ps = intitules(postes(p));
  const valeurs = {
    prenom: prenom(donnees),
    poste: `un poste${niveau ? ` ${niveau}` : ""}${reg ? ` en ${reg}` : ""}`,
    postes: ps.length ? `Postes visés : ${ps.join(", ")}.` : "Postes visés : ceux que le profil décrit.",
    interet: interet ? ` (${interet})` : "",
    criteres: criteres.length ? `chacun des ${NOMBRES[criteres.length] || criteres.length} critères (${criteres.join(", ")})` : "chacun des critères non négociables du profil",
    categories: REGLE_CATEGORIES,
    oui: String(SEUIL_OUI),
  };
  return CONSIGNE.replace(/%\((\w+)\)s/g, (_, k) => valeurs[k]);
}

/** Le profil envoyé à l'IA : la base « Ton parcours », puis les dernières décisions de la personne. */
export function contexte(donnees) {
  const base = documentParcours(donnees.parcours || { elements: [] });
  if (!base) throw new EvaluationImpossible("importe d'abord ton CV dans « Ton parcours » : c'est le profil que l'IA compare aux annonces");
  const decisions = (donnees.annonces || []).filter((f) => f.decision_le && ["retenue", "C", "B"].includes(f.statut))
    .sort((a, b) => String(b.decision_le).localeCompare(String(a.decision_le))).slice(0, 30)
    .map((f) => `- ${f.entreprise} — ${f.titre} : ${{ retenue: "Oui", C: "Non", B: "Peut-être" }[f.statut]}${(f.raison_decision || []).length ? ` (${f.raison_decision.join(", ")})` : ""}${f.raison_note ? ` — « ${f.raison_note} »` : ""}`);
  return base + (decisions.length ? `\n\n<decisions_recentes>\n${decisions.join("\n")}\n</decisions_recentes>` : "");
}

export function messageAnnonce(f) {
  return `<annonce>\nEntreprise : ${f.entreprise}\nIntitulé : ${f.titre}\nLieu : ${f.lieu || "?"}\n`
    + `Taux : ${f.taux_max ? `${f.taux_min}–${f.taux_max} %` : "?"}\n`
    + `Contrat : ${{ true: "durée indéterminée", false: "durée déterminée" }[f.permanent] || "?"}\n`
    + `Origine du texte : ${f.texte_origine === "plateforme" ? "texte original de l'annonce" : "résumé, pas le texte original : rester prudent"}\n\n`
    + `${f.texte || "(texte absent)"}\n</annonce>`;
}

/** L'empreinte de ce qui a servi à la note : version, modèle, profil et annonce. Une note périmée est refaite. */
export async function empreinteEntree(f, texteProfil, modele) {
  const octets = new TextEncoder().encode([VERSION, modele || "", texteProfil, f.titre || "", f.texte || ""].join("\u0000"));
  const hache = new Uint8Array(await crypto.subtle.digest("SHA-1", octets));
  return [...hache].map((x) => x.toString(16).padStart(2, "0")).join("").slice(0, 16);
}

// --- Avis ----------------------------------------------------------------------------------------------------------

export function avis(noteGlobale, adequationProfil, criteres = []) {
  const g = Number(noteGlobale) || 0;
  const p = Number(adequationProfil) || 0;
  const moyenne = Math.round((g + p) / 2);
  const viole = (criteres || []).some((c) => c && c.etat === "ko");
  let cle;
  if (moyenne >= SEUIL_OUI && Math.min(g, p) >= CHIFFRE_BAS && !viole) cle = "oui";
  else if (moyenne >= SEUIL_PEUT_ETRE || Math.max(g, p) >= CHIFFRE_HAUT) cle = "peut-etre";
  else cle = "non";
  const [classe, libelle] = AVIS[cle];
  return { cle, classe, libelle, moyenne, divergence: Math.abs(g - p) >= 20 || (viole && moyenne >= SEUIL_OUI) };
}

// --- Évaluer ---------------------------------------------------------------------------------------------------------

/**
 * Note l'annonce `emp` (modifie `donnees`) : l'évaluation est rangée sur l'annonce (`f.evaluation`). Une annonce
 * « nouvelle » hors du périmètre, ou dont l'avis est non, passe en C (passe 2, limite) : elle reste dans Offres.
 * Rend { ev, ecartee }.
 */
export async function evaluer(donnees, emp, executer, modele = "") {
  const f = (donnees.annonces || []).find((x) => x.empreinte === emp);
  if (!f) throw new EvaluationImpossible("annonce introuvable");
  if (!f.texte) throw new EvaluationImpossible("cette annonce n'a pas de texte à évaluer");
  const ctx = contexte(donnees);
  const r = await executer({
    nom: "evaluation", consigne: consigne(donnees), contexte: ctx, message: messageAnnonce(f),
    schema: schema(donnees.profil || {}), effort: "high",
  });
  const ev = r.objet;
  const propres = (pts) => (pts || []).map((x) => String(x || "").trim()).filter(Boolean).slice(0, MAX_RAISONS);
  ev.pour = propres(ev.pour);
  ev.contre = propres(ev.contre);
  ev.arbitrage = String(ev.arbitrage || "").trim();
  ev.categories = normaliserCategories(ev.categories);
  f.evaluation = {
    cree_le: new Date().toISOString(), modele: r.modele || modele, version: VERSION,
    empreinte_entree: await empreinteEntree(f, ctx, r.modele || modele), resultat: ev,
  };
  const a = avis(ev.note_globale, ev.adequation_profil, ev.criteres);
  noter(f, `évaluation · ${ev.note_globale}/100 · profil ${ev.adequation_profil} % · avis ${a.libelle.toLowerCase()} · ${ev.alertes.length} alerte(s) · périmètre ${ev.perimetre || "?"}`);
  let ecartee = false;
  if (f.statut === "nouvelle" && (ev.perimetre === "hors" || a.cle === "non")) {
    const motif = ev.perimetre === "hors"
      ? `Métier hors des postes visés, selon l'IA : ${(ev.perimetre_motif || "autre métier").trim().slice(0, 160)}`
      : `Avis non : moyenne ${a.moyenne} % (note ${ev.note_globale}/100, profil ${ev.adequation_profil} %)${ev.arbitrage ? ` · ${ev.arbitrage.slice(0, 120)}` : ""}`;
    Object.assign(f, { statut: "C", passe_ecart: PASSE_IA, motif, limite: true });
    noter(f, `pré-sélection IA · C · passe ${PASSE_IA} · ${motif}`);
    ecartee = true;
  }
  return { ev, ecartee };
}

/** Les annonces à noter : à trancher ou gardées, avec un texte, sans note à jour. */
export async function aEvaluer(donnees, modele = "") {
  let ctx;
  try {
    ctx = contexte(donnees);
  } catch {
    return [];
  }
  const out = [];
  for (const f of donnees.annonces || []) {
    if (!["nouvelle", "A", "B", "retenue"].includes(f.statut) || !f.texte) continue;
    if (!f.evaluation || f.evaluation.empreinte_entree !== await empreinteEntree(f, ctx, f.evaluation.modele || modele)) out.push(f);
  }
  return out;
}
