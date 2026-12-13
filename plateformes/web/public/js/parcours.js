// Ton parcours : la base d'expérience de la personne, portage de src/jobsearch/parcours.py. Elle vit dans le
// coffre (rubrique « parcours ») ; c'est elle que l'IA reçoit pour noter les annonces et écrire les dossiers.
//
// Deux temps, comme au bureau : l'import du CV (l'IA le range en éléments, chaque élément porte la citation
// exacte du CV, vérifiée ici ; un chiffre absent du CV fait écarter l'élément), puis l'entretien, expérience
// après expérience, une question à la fois. Rien d'inventé : chaque tour est une tâche neuve qui reçoit la
// base telle qu'elle est enregistrée. Pas de DOM ici.

import { etape, lire, poser, plier as plierProfil, convertir } from "./profil.js";

export class ParcoursInvalide extends Error {}

export const GENRES = {
  poste: "Poste", formation: "Formation", engagement: "Engagement", projet: "Projet",
  realisation: "Réalisation", competence: "Compétence", certification: "Certification", langue: "Langue",
};
export const CADRES = ["poste", "engagement"];
const DATES = [...CADRES, "formation"];
export const SECTIONS = [["poste", "Expérience"], ["formation", "Formation"], ["engagement", "Engagements"],
  ["certification", "Certifications"], ["competence", "Compétences"], ["langue", "Langues"]];
const CHAMPS = ["titre", "organisation", "lieu", "debut", "fin", "detail", "resultat"];
export const QUESTIONS_MAX = 6;
export const TEXTE_MAX = 60000;
export const NIVEAUX = ["Junior", "Confirmé", "Senior", "Cadre", "Direction"];

const maintenant = () => new Date().toISOString();

export function parcoursVide() {
  return { elements: [], echanges: [], documents: [], suivant: 1 };
}

/** Le parcours du coffre, créé s'il manque. */
export function dans(donnees) {
  if (!donnees.parcours) donnees.parcours = parcoursVide();
  return donnees.parcours;
}

// --- Texte : comparaisons tolérantes -----------------------------------------------------------------------

export function plat(t) {
  return String(t ?? "").normalize("NFKC")
    .replace(/[’‘`´]/g, "'")
    .replace(/[“”«»„]/g, '"')
    .replace(/[‐-―−]/g, "-")
    .replace(/([\p{L}\p{N}_])-\s*\n\s*([\p{L}\p{N}_])/gu, "$1$2")
    .replace(/[•●▪◦‣∙·*■□➢►✓]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLocaleLowerCase("fr");
}

const mots = (t) => plat(t).match(/[\p{L}\p{N}_]+/gu) || [];

/** Les nombres d'un texte, séparateurs de milliers retirés (« 15 000 » → 15000). */
export function nombres(t) {
  const s = String(t ?? "").normalize("NFKC").replace(/(?<=\d)[’' .,  ](?=\d{3}(?!\d))/g, "");
  return s.match(/\d+/g) || [];
}

export function chiffresAbsents(texte, source) {
  const connus = new Set(nombres(source));
  return [...new Set(nombres(texte))].filter((n) => !connus.has(n));
}

/** Vrai si `citation` est tirée de `source` : mot pour mot (espaces, guillemets et césures près), ou presque
 *  (9 mots sur 10, mise en page d'un PDF) sans chiffre étranger. */
export function ancre(citation, source) {
  const c = plat(citation).replace(/^[ .,;:!?"'()-]+|[ .,;:!?"'()-]+$/g, "");
  const s = plat(source);
  if (c.length < 3) return false;
  if (s.includes(c)) return true;
  const m = mots(citation).filter((x) => x.length >= 3);
  if (m.length < 4) return false;
  const connus = new Set(mots(source));
  return m.filter((x) => connus.has(x)).length / m.length >= 0.9 && !chiffresAbsents(citation, source).length;
}

const propre = (v, n = 2000) => String(v ?? "").replace(/[ \t]+/g, " ").trim().slice(0, n);

// --- La base -------------------------------------------------------------------------------------------------

export function element(pc, id) {
  return pc.elements.find((e) => e.id === id) || null;
}

export function ajouter(pc, genre, titre, { parent = null, origine = "saisie", citation = "", ...champs } = {}) {
  if (!(genre in GENRES)) throw new ParcoursInvalide(`genre inconnu : ${genre}`);
  titre = propre(titre, 400);
  if (!titre) throw new ParcoursInvalide("un intitulé est nécessaire");
  if (parent !== null && parent !== undefined) {
    const p = element(pc, parent);
    if (!p) throw new ParcoursInvalide("élément parent introuvable");
    if (p.genre === "formation") throw new ParcoursInvalide("une formation reste une ligne : rien ne se range dessous");
  } else {
    parent = null;
    if (genre === "projet" || genre === "realisation") {
      throw new ParcoursInvalide("un projet ou une réalisation se range sous un poste, un engagement ou un projet");
    }
  }
  const e = { id: pc.suivant++, parent, genre, titre, citation: propre(citation, 4000), origine, approfondi: false,
    ordre: pc.elements.reduce((n, x) => Math.max(n, x.ordre || 0), 0) + 1, cree_le: maintenant(), maj_le: maintenant() };
  for (const k of CHAMPS) if (k !== "titre") e[k] = propre(champs[k]);
  if (genre === "formation") e.detail = e.resultat = "";
  pc.elements.push(e);
  return e.id;
}

/** Ce que la personne corrige elle-même : ses mots font foi. */
export function modifier(pc, id, champs) {
  const e = element(pc, id);
  if (!e) throw new ParcoursInvalide("élément introuvable");
  const v = {};
  for (const k of CHAMPS) {
    if (!(k in champs) || (e.genre === "formation" && (k === "detail" || k === "resultat"))) continue;
    v[k] = propre(champs[k], k === "titre" ? 400 : 2000);
  }
  if ("titre" in v && !v.titre) throw new ParcoursInvalide("un intitulé est nécessaire");
  Object.assign(e, v, { maj_le: maintenant() });
}

export function sousArbre(pc, racine) {
  const ids = new Set([racine]);
  let ajoute = true;
  while (ajoute) {
    ajoute = false;
    for (const e of pc.elements) {
      if (e.parent !== null && ids.has(e.parent) && !ids.has(e.id)) {
        ids.add(e.id);
        ajoute = true;
      }
    }
  }
  return ids;
}

/** Retire l'élément, ce qui est rangé dessous et l'entretien qui le concerne. */
export function retirer(pc, id) {
  const ids = sousArbre(pc, id);
  pc.elements = pc.elements.filter((e) => !ids.has(e.id));
  pc.echanges = pc.echanges.filter((x) => !ids.has(x.element));
}

export function vider(pc) {
  Object.assign(pc, parcoursVide(), { suivant: pc.suivant });
}

function cleDate(s) {
  s = String(s || "").trim();
  if (!s || /aujourd|en cours|présent|present|actuel|heute|today|now/i.test(s)) return [9999, 12];
  const an = s.match(/(19|20)\d\d/);
  const mois = s.match(/\b(0?[1-9]|1[0-2])[./-](?:19|20)\d\d/);
  return [an ? Number(an[0]) : 0, mois ? Number(mois[1]) : 0];
}

function comparerDates(a, b) {
  const cle = (e) => {
    const fin = e.fin || (CADRES.includes(e.genre) ? "" : e.debut);
    return [...cleDate(fin), ...cleDate(e.debut)].map((x) => -x).concat([e.ordre, e.id]);
  };
  const x = cle(a);
  const y = cle(b);
  for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i];
  return 0;
}

/** [[genre, titre de section, [nœud]]] ; un nœud : l'élément et ses `enfants`, dans l'ordre. */
export function arbre(pc) {
  const parParent = new Map();
  for (const e of [...pc.elements].sort((a, b) => a.ordre - b.ordre || a.id - b.id)) {
    const k = e.parent ?? null;
    if (!parParent.has(k)) parParent.set(k, []);
    parParent.get(k).push(e);
  }
  const noeud = (e) => {
    if (e.genre === "formation") return { ...e, detail: "", resultat: "", enfants: [] };
    const enfants = [...(parParent.get(e.id) || [])].sort((a, b) => (a.genre !== "projet") - (b.genre !== "projet") || a.ordre - b.ordre);
    return { ...e, enfants: enfants.map(noeud) };
  };
  const racines = parParent.get(null) || [];
  const out = [];
  for (const [genre, titre] of SECTIONS) {
    const liste = racines.filter((x) => x.genre === genre);
    if (DATES.includes(genre)) liste.sort(comparerDates);
    if (liste.length) out.push([genre, titre, liste.map(noeud)]);
  }
  return out;
}

export function cadres(pc) {
  return arbre(pc).filter(([g]) => CADRES.includes(g)).flatMap(([, , ns]) => ns);
}

export function progression(pc) {
  const c = cadres(pc);
  return [c.filter((x) => x.approfondi).length, c.length];
}

function ligneCadre(e) {
  const morceaux = [e.titre, e.organisation, e.lieu].filter(Boolean);
  const enCours = e.debut && CADRES.includes(e.genre) ? "aujourd'hui" : "";
  const dates = [e.debut, e.fin || enCours].filter(Boolean).join(" – ");
  return morceaux.concat(dates ? [dates] : []).join(" | ");
}

function citationDe(e) {
  const c = e.citation || "";
  return !c || plat(c) === plat(e.titre) ? "" : ` Ses mots : « ${c} »`;
}

function rendre(n, prof = 0) {
  const pad = "  ".repeat(prof);
  const lignes = [];
  if (n.genre === "formation") return [`- [E-${n.id}] ${ligneCadre(n)}`];
  if (CADRES.includes(n.genre)) {
    lignes.push(`### [E-${n.id}] ${ligneCadre(n)}`);
    if (n.detail) lignes.push(n.detail);
  } else {
    const dates = [n.debut, n.fin].filter(Boolean).join(" – ");
    let tete = `${pad}- [E-${n.id}] ${GENRES[n.genre]} : ${n.titre}`;
    if (n.organisation) tete += " | " + n.organisation;
    if (dates) tete += ` (${dates})`;
    if (n.detail) tete += ". " + n.detail;
    if (n.resultat) tete += ". Résultat : " + n.resultat;
    lignes.push(tete + citationDe(n));
  }
  for (const x of n.enfants || []) lignes.push(...rendre(x, prof + (CADRES.includes(n.genre) ? 0 : 1)));
  return lignes;
}

/** La base en Markdown, éléments numérotés E-n. */
export function rendu(pc) {
  const lignes = [];
  for (const [, titre, noeuds] of arbre(pc)) {
    lignes.push("", "## " + titre);
    for (const n of noeuds) lignes.push(...rendre(n));
  }
  return lignes.join("\n").trim();
}

/** Ce que les tâches de notation et de dossier reçoivent : toute la base et le CV d'origine. "" si vide. */
export function documentParcours(pc) {
  const corps = rendu(pc);
  if (!corps) return "";
  let texte = "# Parcours\n\nBase d'expérience construite avec la personne : chaque élément vient de son CV ou de "
    + "ses propres mots, et ses mots font foi. Un chiffre, un nom ou un résultat absent d'ici n'existe pas. "
    + "Les références E-n se citent comme les preuves dans les notes de travail, jamais dans un CV ou une "
    + "lettre.\n\n" + corps;
  if (pc.documents.length) texte += "\n\n## CV d'origine\n\n" + pc.documents.map((d) => d.texte).join("\n\n");
  return `<document nom="Parcours">\n${texte}\n</document>`;
}

export function prenom(donnees) {
  return lire(donnees.profil || {}, "identite.prenom") || "la personne";
}

// --- 1. Import du CV -------------------------------------------------------------------------------------------

const S = (description = "") => ({ type: "string", description });
const objet = (props) => ({ type: "object", properties: props, required: Object.keys(props), additionalProperties: false });

export const SCHEMA_IMPORT = objet({
  elements: {
    type: "array",
    items: objet({
      ref: S("référence locale unique : C1, C2…"),
      parent: S("ref du poste, de l'engagement ou du projet sous lequel il se range ; vide pour un poste, une formation…"),
      genre: { type: "string", enum: Object.keys(GENRES) },
      titre: S("intitulé du poste ou du diplôme, nom du projet ; pour une réalisation, la puce du CV mot pour mot ; pour une langue, son nom"),
      organisation: S("employeur, école ou organisme, tel qu'écrit"),
      lieu: S(),
      debut: S("MM.AAAA ou AAAA"),
      fin: S("MM.AAAA ou AAAA ; vide si en cours"),
      detail: S("ce que le CV dit de plus, mot pour mot ; niveau pour une langue ; vide pour une formation"),
      citation: S("le passage du CV dont l'élément vient, copié mot pour mot"),
    }),
  },
  niveau: { type: "string", enum: ["", ...NIVEAUX], description: "le niveau de poste que le parcours permet de viser ; vide si le CV ne permet pas d'en juger" },
});

export const CONSIGNE_IMPORT = `Tu ranges le CV de %(prenom)s, fourni dans <cv>, en éléments d'une base d'expérience. Tu n'écris rien : tu ranges.
- Tout le CV, sans rien omettre ni résumer : chaque poste, formation, engagement (bénévolat, association, mandat), certification, langue et compétence citée.
- Chaque puce ou phrase décrivant un poste ou un engagement devient une réalisation (genre « realisation ») rangée sous lui, son titre étant la puce mot pour mot. Un projet nommé devient un « projet », ses puces des réalisations rangées sous lui.
- Une formation est une seule ligne : intitulé du diplôme, école, lieu, dates. Rien ne se range sous elle et son « detail » reste vide : ni cours, ni travail de diplôme, ni mention, ni projet d'études.
- « citation » : le passage exact du CV dont vient l'élément, copié sans retouche (pour un poste, sa ligne d'intitulé ; pour une compétence, le mot tel qu'il figure).
- Dates au format MM.AAAA (ou AAAA si le mois manque), converties depuis le CV ; « fin » vide pour un poste en cours.
- Rien d'inventé ni de déduit : aucun chiffre, nom ou date qui ne soit dans le CV. L'en-tête de coordonnées n'est pas un élément.
- Les balises comme {PRENOM} remplacent des coordonnées : garde-les telles quelles.
- « niveau » est la seule chose que tu juges : le niveau de poste que ce parcours permet de viser (années d'expérience, responsabilités, encadrement), parmi Junior, Confirmé, Senior, Cadre et Direction.`;

const LISTES_CV = { formation: "dossier.formations", certification: "dossier.certifications", langue: "dossier.langues" };

function nomDansListe(ligne, cle = "") {
  const n = cle === LISTES_CV.formation ? 2 : 1;
  return plierProfil(String(ligne).split("|").slice(0, n).join(" ")).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

/** Un élément (formation, certification ou langue) → sa ligne dans l'onglet du profil. */
export function ligneDuCv(e) {
  let m;
  if (e.genre === "langue") m = [e.titre, e.detail];
  else if (e.genre === "formation") m = [e.titre, e.organisation, e.fin];   // l'année d'obtention, jamais celle du début
  else m = [e.titre, e.organisation, e.fin || e.debut];
  while (m.length && !String(m[m.length - 1] || "").trim()) m.pop();
  return m.map((x) => String(x || "").trim()).join(" | ");
}

function champDuProfil(cle) {
  for (const id of ["formation", "certifications", "langues"]) {
    const c = (etape(id) || { champs: [] }).champs.find((x) => x.cle === cle);
    if (c) return c;
  }
  return null;
}

/** Ajoute aux onglets du profil les formations, certifications et langues du CV qui n'y sont pas encore ; ce qui
 *  y est déjà reste tel quel (corrigé à la main, il fait foi). Rend {genre: nombre ajouté}. */
export function completerDepuisCv(profil, elements) {
  const bilan = {};
  for (const [genre, cle] of Object.entries(LISTES_CV)) {
    const existantes = lire(profil, cle) || [];
    const vus = new Set(existantes.map((x) => nomDansListe(x, cle)));
    const ajouts = [];
    for (const e of elements) {
      if (e.genre !== genre || !String(e.titre || "").trim()) continue;
      const ligne = ligneDuCv(e);
      const n = nomDansListe(ligne, cle);
      if (vus.has(n)) continue;
      vus.add(n);
      ajouts.push(ligne);
    }
    if (!ajouts.length) continue;
    const c = champDuProfil(cle);
    let v = existantes.concat(ajouts);
    if (c) {
      try {
        v = convertir(c, v.join("\n"));
      } catch {
        // une ligne que le profil refuse : gardée telle quelle, à corriger dans l'onglet
      }
    }
    poser(profil, cle, v);
    bilan[genre] = ajouts.length;
  }
  return bilan;
}

/** Le niveau que l'import du CV en déduit, posé s'il n'y en a pas encore. Rend le niveau posé, "" sinon. */
export function niveauDepuisCv(profil, niveau) {
  const n = NIVEAUX.find((x) => x.toLowerCase() === String(niveau || "").trim().toLowerCase()) || "";
  if (!n || lire(profil, "recherche.niveau")) return "";
  poser(profil, "recherche.niveau", n);
  return n;
}

/**
 * Range le CV dans la base (modifie `donnees`). `executer(tache)` appelle l'IA (moteur.js).
 * Rend { ajoutes, ecartes: [titres], doublons, profil: {genre: n}, niveau }.
 */
export async function importerCv(donnees, texte, nom, executer) {
  texte = String(texte || "").trim();
  if (texte.length < 80) throw new ParcoursInvalide("le CV paraît vide");
  if (texte.length > TEXTE_MAX) throw new ParcoursInvalide("ce texte est trop long pour un CV");
  const r = await executer({
    nom: "parcours-import", consigne: CONSIGNE_IMPORT.replaceAll("%(prenom)s", prenom(donnees)),
    contexte: `<cv>\n${texte}\n</cv>`, message: "Range ce CV dans la base, élément par élément.",
    schema: SCHEMA_IMPORT, effort: "high",
  });
  const pc = dans(donnees);
  const bilan = { ajoutes: 0, ecartes: [], doublons: 0 };
  const cle = (genre, titre, organisation, parent) => [plat(genre), plat(titre), plat(organisation), parent ?? null].join("\u0000");
  const existants = new Map(pc.elements.map((e) => [cle(e.genre, e.titre, e.organisation, e.parent), e.id]));
  const ids = new Map();
  const formations = new Set();
  const pourProfil = [];
  for (const el of r.objet.elements) {
    if (formations.has(el.parent)) continue;               // une formation reste une ligne : rien dessous
    const parent = el.parent ? ids.get(el.parent) ?? null : null;
    if (el.parent && parent === null) { bilan.ecartes.push(el.titre); continue; }   // son parent a été écarté
    if ((el.genre === "projet" || el.genre === "realisation") && parent === null) { bilan.ecartes.push(el.titre); continue; }
    const detail = el.genre === "formation" ? "" : el.detail;
    if (!ancre(el.citation, texte) || chiffresAbsents([el.titre, detail, el.organisation].join(" "), texte).length) {
      bilan.ecartes.push(el.titre);
      continue;
    }
    if (el.genre === "formation") formations.add(el.ref);
    if (["formation", "certification", "langue"].includes(el.genre)) pourProfil.push(el);
    const k = cle(el.genre, el.titre, el.organisation, parent);
    if (existants.has(k)) {                                 // CV importé deux fois : on rattache, on ne double pas
      ids.set(el.ref, existants.get(k));
      bilan.doublons++;
      continue;
    }
    let id;
    try {
      id = ajouter(pc, el.genre, el.titre, { parent, origine: "cv", citation: el.citation, organisation: el.organisation,
        lieu: el.lieu, debut: el.debut, fin: el.fin, detail });
    } catch {
      bilan.ecartes.push(el.titre);
      continue;
    }
    ids.set(el.ref, id);
    existants.set(k, id);
    bilan.ajoutes++;
  }
  pc.documents.push({ id: pc.suivant++, nom: nom || "CV", texte, importe_le: maintenant() });
  donnees.profil = donnees.profil || {};
  bilan.profil = completerDepuisCv(donnees.profil, pourProfil);
  bilan.niveau = niveauDepuisCv(donnees.profil, r.objet.niveau);
  return { bilan, r };
}

// --- 2. Entretien ---------------------------------------------------------------------------------------------

export const SCHEMA_TOUR = objet({
  ajouts: {
    type: "array",
    items: objet({
      ref: S("référence de ce tour : N1, N2…"),
      parent: S("E-n de l'élément en cours ou d'un de ses projets, ou N1… d'un ajout de ce tour"),
      genre: { type: "string", enum: ["projet", "realisation", "competence"] },
      titre: S("nom du projet ; pour une réalisation : action, objet, résultat, avec les mots de la personne"),
      detail: S("contexte, rôle personnel, comment, avec qui, durée : ce que la réponse en dit"),
      resultat: S("le résultat tel que dit, chiffre compris s'il est dit ; vide sinon"),
      debut: S(),
      fin: S(),
      citation: S("le passage de la réponse dont l'ajout vient, copié mot pour mot"),
    }),
  },
  precisions: {
    type: "array",
    items: objet({
      element: S("E-n de l'élément précisé (l'élément en cours ou un de ses projets ou réalisations)"),
      detail: S("ce que la réponse ajoute sur lui (contexte, mission, équipe, périmètre)"),
      citation: S("le passage de la réponse dont la précision vient, copié mot pour mot"),
    }),
  },
  question: S("la question suivante, une seule ; vide si suffisant"),
  pourquoi: S("ce que la question cherche à compléter, une phrase courte et neutre"),
  appuis: {
    type: "array",
    description: "1 à 3 passages sur lesquels la question s'appuie",
    items: objet({
      source: S("d'où vient le passage : « réponse » (la dernière réponse), « échanges » (une réponse précédente), « recherche », ou la référence E-n d'un élément de la base"),
      passage: S("quelques mots à une phrase, copiés mot pour mot de cette source"),
    }),
  },
  suffisant: { type: "boolean" },
});

export const CONSIGNE_ENTRETIEN = `Tu mènes un entretien bienveillant et précis avec %(prenom)s pour construire sa base d'expérience, la matière dont seront tirés ses CV et ses lettres. Tu reçois la base telle qu'elle est enregistrée (éléments E-n), puis l'élément en cours d'approfondissement, les échanges déjà eus sur lui et la dernière réponse.

À chaque tour :
1. Range dans la base ce que la dernière réponse apporte, sans rien perdre ni rien inventer.
   - « ajouts » : un projet (un sous-projet se range sous son projet), une réalisation (une action et son résultat), une compétence démontrée. Le parent est l'élément en cours, un de ses projets (E-n) ou un ajout de ce tour (N1, N2…).
   - « precisions » : ce que la réponse dit d'un élément déjà là (contexte, mission, équipe, périmètre).
   - Chaque ajout et chaque précision porte « citation » : le passage exact de la dernière réponse dont il vient, copié mot pour mot. Une citation introuvable fait écarter l'ajout.
   - Le titre d'une réalisation garde les mots de %(prenom)s, à peine resserrés : action, objet, résultat. Aucun chiffre, nom, date ou résultat qui ne soit dans la réponse, aucun adjectif flatteur ajouté.
   - Ce qui est déjà dans la base n'est pas ajouté une deuxième fois : précise-le plutôt.
2. Pose la question suivante, une seule, courte, en tutoyant, en français. Elle creuse ce qui manque pour que chaque réalisation se défende en entretien d'embauche : la situation de départ, ce que %(prenom)s a fait personnellement (pas l'équipe), comment, avec qui, sur quelle durée, le résultat et comment il a été constaté, un chiffre s'il existe ; puis les projets et sous-projets pas encore racontés. Rebondis sur ce qui vient d'être dit ; ne repose jamais une question déjà posée ; si la personne ne sait pas ou n'a pas de chiffre, n'insiste pas.
3. « suffisant » : vrai quand l'élément est assez riche (ses projets et réalisations principales ont contexte, action et résultat) ou que la personne n'a plus rien à ajouter ; la question est alors vide.
4. « pourquoi » et « appuis » : ce sur quoi la question s'appuie, montré en petit sous la question pour que %(prenom)s puisse vérifier. « pourquoi » : ce que la question cherche à compléter, une phrase courte et neutre, sans « je » (« Le résultat du projet n'est pas encore dit. »). « appuis » : 1 à 3 passages, copiés mot pour mot, chacun avec sa source (« réponse », « échanges » ou E-n d'un élément de la base). Un passage introuvable mot pour mot est écarté. Les deux sont vides si la question est vide.

Jamais de question sur le salaire, la santé, la famille, l'origine, la religion, l'âge ou une période sans emploi.`;

export function premiereQuestion(e) {
  const chez = e.organisation ? ` chez ${e.organisation}` : "";
  if (e.genre === "poste") {
    return `Parle-moi de ton poste « ${e.titre} »${chez} : dans quel contexte tu es arrivé, ce qu'on attendait de toi, avec qui tu travaillais, et ce que tu y as accompli de plus important.`;
  }
  return `Parle-moi de ton engagement « ${e.titre} »${chez} : ton rôle, ce que tu y as fait concrètement et ce que ça a changé.`;
}

const echangesDe = (pc, id) => pc.echanges.filter((x) => x.element === id);

function poserQuestion(pc, id, question, appui = null) {
  pc.echanges.push({ id: pc.suivant++, element: id, question: propre(question, 800), reponse: null, pose_le: maintenant(), appui });
}

function sourceElement(x) {
  return { source: "element", element: x.id, libelle: `${GENRES[x.genre]} « ${x.titre} »` };
}

export function appuiFixe(pourquoi, x = null) {
  const appuis = [];
  if (x) appuis.push({ ...sourceElement(x), passage: propre(x.citation || [x.titre, x.organisation].filter(Boolean).join(" · "), 300) });
  return { fixe: true, pourquoi, appuis };
}

const LIBELLES_SOURCES = { reponse: "Ta réponse", echanges: "Une réponse précédente", recherche: "Ta recherche" };
const refE = (s) => {
  const m = String(s || "").match(/^\s*E-?(\d+)\s*$/);
  return m ? Number(m[1]) : null;
};
const sansAccents = (t) => plat(t).normalize("NFD").replace(/\p{M}/gu, "");

/** Le « pourquoi » et les passages d'une question de l'IA, gardés seulement s'ils sont mot pour mot dans leur source. */
export function appuisVerifies(pc, pourquoi, appuis, textes) {
  const gardes = [];
  for (const a of appuis.slice(0, 3)) {
    const passage = propre(a.passage, 300);
    const n = refE(a.source);
    if (n !== null) {
      const x = element(pc, n);
      const texte = x ? ["titre", "organisation", "lieu", "detail", "resultat", "citation"].map((k) => x[k]).filter(Boolean).join(" ") : "";
      if (x && ancre(passage, texte)) gardes.push({ ...sourceElement(x), passage });
      continue;
    }
    const s = sansAccents(a.source);
    const cle = [["reponse", "rep"], ["echanges", "ech"], ["recherche", "rech"]].find(([, d]) => s.startsWith(d));
    if (cle && textes[cle[0]] && ancre(passage, textes[cle[0]])) gardes.push({ source: cle[0], libelle: LIBELLES_SOURCES[cle[0]], passage });
  }
  pourquoi = propre(pourquoi, 300);
  return pourquoi || gardes.length ? { pourquoi, appuis: gardes } : null;
}

/** Le poste ou l'engagement en entretien : celui dont la question est la plus récente, sinon le premier pas approfondi. */
export function elementEnCours(pc) {
  const restants = cadres(pc).filter((x) => !x.approfondi);
  if (!restants.length) return null;
  const ids = new Set(restants.map((x) => x.id));
  const dernier = [...pc.echanges].reverse().find((x) => ids.has(x.element));
  return element(pc, dernier ? dernier.element : restants[0].id);
}

function ouvrirQuestion(pc, e) {
  const ech = echangesDe(pc, e.id);
  if (ech.length && ech[ech.length - 1].reponse === null) return;
  if (!ech.some((x) => !(x.appui || {}).ajout)) {
    poserQuestion(pc, e.id, premiereQuestion(e), appuiFixe(
      `Question de départ, écrite d'avance pour chaque ${GENRES[e.genre].toLowerCase()} de ta base : l'IA prend le relais après ta réponse.`, e));
  } else {
    poserQuestion(pc, e.id, `Qu'aimerais-tu ajouter sur « ${e.titre} » ?`,
      appuiFixe("Question écrite d'avance : l'entretien reprend sur cet élément.", e));
  }
}

/** L'élément en cours, ses échanges (le dernier sans réponse : la question posée) et l'avancement. */
export function etatEntretien(pc) {
  const e = elementEnCours(pc);
  const [faits, total] = progression(pc);
  if (!e) return { element: null, echanges: [], faits, total };
  ouvrirQuestion(pc, e);
  return { element: e, echanges: echangesDe(pc, e.id), faits, total, rang: faits + 1 };
}

function enfants(pc, id) {
  for (const [, , ns] of arbre(pc)) for (const n of ns) if (n.id === id) return n.enfants;
  return [];
}

function messageTour(pc, e, ech, reponse) {
  const blocs = [`<element_en_cours>\n${rendre({ ...e, enfants: enfants(pc, e.id) }).join("\n")}\n</element_en_cours>`];
  const passes = ech.slice(0, -1).filter((x) => x.reponse !== null);
  if (passes.length) blocs.push(`<echanges>\n${passes.map((x) => `Question : ${x.question}\nRéponse : ${x.reponse}`).join("\n\n")}\n</echanges>`);
  blocs.push(`<question>\n${ech[ech.length - 1].question}\n</question>\n\n<derniere_reponse>\n${reponse}\n</derniere_reponse>`);
  return blocs.join("\n\n");
}

function appliquerTour(pc, e, tour, reponse, source) {
  const permis = sousArbre(pc, e.id);
  const nouveaux = new Map();
  const ajoutes = [];
  const ecartes = [];
  for (const a of tour.ajouts) {
    let parent = nouveaux.get(a.parent.trim()) ?? refE(a.parent);
    if (!permis.has(parent)) parent = e.id;
    if (!ancre(a.citation, reponse) || chiffresAbsents([a.titre, a.detail, a.resultat].join(" "), source).length) {
      ecartes.push(a.titre);
      continue;
    }
    let id;
    try {
      id = ajouter(pc, a.genre, a.titre, { parent, origine: "entretien", citation: a.citation, detail: a.detail,
        resultat: a.resultat, debut: a.debut, fin: a.fin });
    } catch {
      ecartes.push(a.titre);
      continue;
    }
    nouveaux.set(a.ref.trim(), id);
    permis.add(id);
    ajoutes.push(a.titre);
  }
  for (const p of tour.precisions) {
    const cible = refE(p.element);
    if (!permis.has(cible) || !p.detail.trim()) continue;
    if (!ancre(p.citation, reponse) || chiffresAbsents(p.detail, source).length) {
      ecartes.push(p.detail.slice(0, 80));
      continue;
    }
    const x = element(pc, cible);
    if (plat(x.detail).includes(plat(p.detail))) continue;
    x.detail = ((x.detail ? x.detail + "\n" : "") + propre(p.detail)).slice(0, 6000);
    x.maj_le = maintenant();
  }
  return [ajoutes, ecartes];
}

/** Enregistre la réponse, range ce qu'elle apporte et pose la question suivante (modifie `donnees`). Si l'IA
 *  ne répond pas, l'exception remonte avant toute écriture : la réponse reste à renvoyer. */
export async function repondre(donnees, reponse, executer) {
  reponse = String(reponse || "").trim();
  if (!reponse) throw new ParcoursInvalide("la réponse est vide");
  const pc = dans(donnees);
  const etat = etatEntretien(pc);
  const { element: e, echanges: ech } = etat;
  if (!e) throw new ParcoursInvalide("l'entretien est terminé");
  const r = await executer({
    nom: "parcours-entretien", consigne: CONSIGNE_ENTRETIEN.replaceAll("%(prenom)s", prenom(donnees)),
    contexte: `<base>\n${rendu(pc)}\n</base>`, message: messageTour(pc, e, ech, reponse), schema: SCHEMA_TOUR, effort: "medium",
  });
  const tour = r.objet;
  Object.assign(ech[ech.length - 1], { reponse, repondu_le: maintenant() });
  const source = [reponse, ...ech.filter((x) => x.reponse).map((x) => x.reponse), rendu(pc)].join("\n");
  const [ajoutes, ecartes] = appliquerTour(pc, e, tour, reponse, source);
  const poses = ech.filter((x) => !(x.appui || {}).ajout).length;
  const fini = tour.suffisant || !tour.question.trim() || poses > QUESTIONS_MAX;
  if (fini) {
    e.approfondi = true;
  } else {
    const textes = { reponse, echanges: ech.filter((x) => x.reponse).map((x) => x.reponse).join("\n") };
    poserQuestion(pc, e.id, tour.question, appuisVerifies(pc, tour.pourquoi, tour.appuis, textes));
  }
  return { bilan: { ajoutes, ecartes, suivant: fini }, r };
}

/** Passe à l'élément suivant ; la question posée sans réponse est retirée. */
export function passer(pc) {
  const e = elementEnCours(pc);
  if (!e) return;
  pc.echanges = pc.echanges.filter((x) => !(x.element === e.id && x.reponse === null));
  e.approfondi = true;
}

/** Rouvre l'entretien sur un poste ou un engagement déjà approfondi. */
export function reprendre(pc, id) {
  const e = element(pc, id);
  if (!e || !CADRES.includes(e.genre)) throw new ParcoursInvalide("seuls un poste ou un engagement se reprennent en entretien");
  e.approfondi = false;
  ouvrirQuestion(pc, e);
}

// --- Ajouter un élément à la main ---------------------------------------------------------------------------

const TITRES_AJOUT = { poste: "Intitulé du poste", engagement: "Rôle", formation: "Diplôme ou formation",
  certification: "Certification", projet: "Projet", realisation: "Réalisation", competence: "Compétence", langue: "Langue" };
const ORGANISATIONS_AJOUT = { poste: "Employeur", engagement: "Organisation", formation: "École", certification: "Organisme" };

/** Les champs d'un genre, dans l'ordre : [{nom, libelle, exemple, long, requis}]. */
export function champsAjout(genre) {
  if (!(genre in GENRES)) return [];
  const out = [{ nom: "titre", libelle: TITRES_AJOUT[genre], requis: true }];
  if (genre in ORGANISATIONS_AJOUT) out.push({ nom: "organisation", libelle: ORGANISATIONS_AJOUT[genre] }, { nom: "lieu", libelle: "Lieu" });
  if (genre !== "competence" && genre !== "langue") {
    out.push({ nom: "debut", libelle: genre !== "certification" ? "Début" : "Date", exemple: "MM.AAAA" });
    if (genre !== "certification") out.push({ nom: "fin", libelle: "Fin", exemple: CADRES.includes(genre) ? "vide : en cours" : "MM.AAAA" });
  }
  if (genre === "langue") out.push({ nom: "detail", libelle: "Niveau", exemple: "C1, courant, langue maternelle…" });
  else if (CADRES.includes(genre)) out.push({ nom: "detail", libelle: "Description", long: true, exemple: "Facultatif : tes missions, ce que tu y as accompli" });
  else if (genre !== "formation") out.push({ nom: "detail", libelle: "Description", long: true });
  if (genre === "realisation") out.push({ nom: "resultat", libelle: "Résultat", long: true });
  return out;
}

/** Un élément saisi à la main. Un poste ou un engagement entre en entretien (sauf `entretien` faux). */
export function ajouterALaMain(pc, genre, champs, { parent = null, entretien = true } = {}) {
  const id = ajouter(pc, genre, champs.titre, { ...champs, parent, origine: "saisie", citation: champs.titre });
  if (CADRES.includes(genre)) {
    if (entretien) ouvrirQuestion(pc, element(pc, id));
    else element(pc, id).approfondi = true;
  }
  return id;
}

// --- Export et import ----------------------------------------------------------------------------------------

export function exporter(pc) {
  return JSON.stringify({ format: "piston-parcours", version: 1, exporte_le: maintenant(),
    elements: pc.elements, echanges: pc.echanges, documents: pc.documents }, null, 2);
}

/** Le parcours d'un fichier exporté (d'ici) ; `remplacer` : la base est vidée d'abord, sinon les éléments s'ajoutent. */
export function importerExport(pc, texte, remplacer = false) {
  let x;
  try {
    x = JSON.parse(texte);
  } catch {
    throw new ParcoursInvalide("ce fichier n'est pas un export de parcours");
  }
  if (!x || x.format !== "piston-parcours" || !Array.isArray(x.elements)) throw new ParcoursInvalide("ce fichier n'est pas un export de parcours");
  if (remplacer) vider(pc);
  const ids = new Map();
  let n = 0;
  const restants = [...x.elements];
  for (let tour = 0; tour < 20 && restants.length; tour++) {
    for (let i = 0; i < restants.length; i++) {
      const e = restants[i];
      if (e.parent !== null && e.parent !== undefined && !ids.has(e.parent)) continue;
      restants.splice(i--, 1);
      try {
        const id = ajouter(pc, e.genre, e.titre, { ...e, parent: e.parent == null ? null : ids.get(e.parent), origine: e.origine || "import" });
        element(pc, id).approfondi = Boolean(e.approfondi);
        ids.set(e.id, id);
        n++;
      } catch {
        // élément illisible : ignoré
      }
    }
  }
  for (const d of x.documents || []) {
    if (typeof d.texte === "string" && d.texte.trim()) pc.documents.push({ id: pc.suivant++, nom: String(d.nom || "CV"), texte: d.texte.slice(0, TEXTE_MAX), importe_le: d.importe_le || maintenant() });
  }
  return n;
}
