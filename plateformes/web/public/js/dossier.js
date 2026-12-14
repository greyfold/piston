// Le dossier de candidature d'une annonce : analyse, CV adapté et lettre, écrits par l'IA de la personne avec
// les consignes de dossier.py (exportées dans definitions.js) et la méthode « Candidature ciblée ». Trois appels,
// chacun avec les pièces déjà écrites. Rien d'inventé : la base « Ton parcours » est la seule source des faits.
// La fiche d'envoi du bureau (formulaire officiel rempli par Chrome, prétentions) n'existe pas ici. Pas de DOM.

import DEF from "./definitions.js";
import { lire } from "./profil.js";
import { documentParcours, prenom } from "./parcours.js";
import { noter } from "./annonces.js";

export class DossierImpossible extends Error {}

export const PIECES = [["analyse", "Analyse"], ["cv", "CV"], ["lettre", "Lettre"]];
const D = DEF.dossier;
const ACCORDS = { Madame: "feminin", Monsieur: "masculin", Mx: "neutre" };
const NOMBRES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze"];

/** Un gabarit Python (« %(cle)s », « %(cle)d », « %% ») rempli avec `v`. */
export function formater(gabarit, v) {
  return gabarit.replace(/%\((\w+)\)[sd]|%%/g, (m, k) => (m === "%%" ? "%" : String(v[k] ?? "")));
}

const liste = (lignes) => lignes.map((x) => `- ${x}\n`).join("");

function formations(l) {
  if (!l.length) return "celle du CV maître, chaque diplôme une seule fois.";
  return "les diplômes de la liste ci-dessous, qui fait foi (diplôme | établissement | année d'obtention) et remplace la formation du CV maître : chacun une seule fois ; ordre chronologique inversé ; un diplôme sans année est en cours, dis-le sans inventer de date ; titre traduit dans la langue de l'annonce seulement s'il n'a pas de nom officiel dans cette langue.\n" + liste(l);
}

function certifications(l) {
  if (!l.length) return "celles du CV maître, chacune une seule fois.";
  return "celles de la liste ci-dessous, qui fait foi (noms, organismes, dates) et remplace celle du CV maître : chacune une seule fois, même si le CV maître ou les preuves la citent sous un autre nom ou une autre date ; les cours d'une même série chez le même organisme tiennent sur une ligne ; ordre chronologique inversé ; nom traduit dans la langue de l'annonce seulement s'il n'a pas de nom officiel dans cette langue.\n" + liste(l);
}

function langues(l) {
  if (!l.length) return "celles du CV maître, chacune une seule fois.";
  return "celles de la liste ci-dessous, qui fait foi (langue | niveau | attestation éventuelle) et remplace celle du CV maître : chacune une seule fois ; nom de la langue et niveau traduits dans la langue de l'annonce. Le niveau est une auto-évaluation sur l'échelle européenne : jamais « certifié », « attesté », « diplôme » ni nom de test ou de certificat qui ne figure pas sur sa ligne ; une attestation donnée se cite telle quelle, entre parenthèses après le niveau.\n" + liste(l);
}

/** Ce que les consignes tirent du profil (dossier._valeurs). */
export function valeurs(donnees) {
  const p = donnees.profil || {};
  const id = lire(p, "identite") || {};
  const angles = lire(p, "evaluation.angles") || [];
  const diff = lire(p, "dossier.differenciateur");
  const accord = ACCORDS[id.civilite || ""];
  const pre = prenom(donnees);
  return {
    nom: [id.prenom, id.nom].filter(Boolean).join(" ") || "la personne", prenom: pre,
    accord: accord ? formater(D.accords[accord], { prenom: pre }) : "",
    accord_titre: accord ? ", accordé selon la règle d'accord ci-dessous" : "",
    ville: id.ville || "Localité",
    angles: angles.length ? `un des ${NOMBRES[angles.length] || angles.length} angles` : "un des angles de la méthode",
    differenciateur: diff ? `différenciateur ${diff}` : "différenciateur",
    pages_cv: D.pages_cv, mots_cv: D.mots_par_page * D.pages_cv,
    formations: formations(lire(p, "dossier.formations") || []),
    certifications: certifications(lire(p, "dossier.certifications") || []),
    langues: langues(lire(p, "dossier.langues") || []),
  };
}

const CONSIGNE_REPONSE = "\nRéponds par un objet JSON dont le champ « texte » porte le contenu Markdown demandé, sans préambule.";
const SCHEMA = { type: "object", properties: { texte: { type: "string", description: "le contenu Markdown demandé" } }, required: ["texte"], additionalProperties: false };

export function consigne(donnees) {
  return formater(D.regles, valeurs(donnees)) + CONSIGNE_REPONSE;
}

/** Méthode et base « Ton parcours » : identiques pour tous les dossiers (gardées en cache par le fournisseur). */
export function contexte(donnees) {
  const base = documentParcours(donnees.parcours || { elements: [] });
  if (!base) throw new DossierImpossible("importe d'abord ton CV dans « Ton parcours » : c'est la seule source des faits du dossier");
  return `<document nom="${D.nom_methode}">\n${D.methode}\n</document>\n\n${base}`;
}

/** Les données d'une pièce : la date, l'annonce, sa note, les pièces déjà écrites (dossier._donnees). */
export function donneesPiece(f, pieces, aujourdhui = new Date().toISOString().slice(0, 10)) {
  const blocs = [`Date du jour : ${aujourdhui}\n\n<annonce>\nEntreprise : ${f.entreprise}\nIntitulé exact : ${f.titre}\nLieu : ${f.lieu || "?"}\n`
    + `Lien de postulation : ${f.url_postuler || "(aucun connu)"}\nLien de l'annonce : ${f.url || "(aucun)"}\nLangue du texte : ${f.langue || "?"}\n\n${f.texte || ""}\n</annonce>`];
  if (f.evaluation) blocs.push(`<evaluation>\n${JSON.stringify(f.evaluation.resultat)}\n</evaluation>`);
  for (const [nom, contenu] of Object.entries(pieces)) blocs.push(`<${nom}>\n${contenu}\n</${nom}>`);
  return blocs.join("\n\n");
}

/** Les puces et lignes que l'IA a pu laisser en trop autour du Markdown. */
export function nettoyerPiece(t) {
  let x = String(t || "").trim();
  const bloc = /^```(?:markdown|md)?\s*\n([\s\S]*?)\n```$/.exec(x);
  if (bloc) x = bloc[1].trim();
  return x.replace(/—/g, "–") + "\n";      // aucun tiret cadratin (règle du dossier)
}

/**
 * Écrit le dossier de l'annonce `emp` (modifie `donnees`) : f.dossier = { cree_le, pieces: { analyse, cv, lettre } }.
 * `executer(tache)` appelle l'IA (moteur.js) ; `progres(texte)` dit l'étape en cours.
 */
export async function produire(donnees, emp, executer, progres = () => {}) {
  const f = (donnees.annonces || []).find((x) => x.empreinte === emp);
  if (!f) throw new DossierImpossible("annonce introuvable");
  if (!f.texte) throw new DossierImpossible("cette annonce n'a pas de texte : colle-le en l'ajoutant à la main");
  const ctx = contexte(donnees);
  const v = valeurs(donnees);
  const cons = consigne(donnees);
  const pieces = {};
  let n = 0;
  for (const [cle, nom] of PIECES) {
    progres(`${++n} sur ${PIECES.length} · ${nom}`);
    const r = await executer({
      nom: "dossier", consigne: cons, contexte: ctx, schema: SCHEMA, effort: "high",
      message: `${donneesPiece(f, pieces)}\n\n<tache>\n${formater(D.pieces[cle], v)}\n</tache>`,
    });
    const texte = nettoyerPiece(r.objet.texte);
    if (texte.trim().length < 40) throw new DossierImpossible(`l'IA a rendu une pièce vide (${nom}) : réessaie`);
    pieces[`${cle}.md`] = texte;
  }
  f.dossier = {
    cree_le: new Date().toISOString(),
    pieces: Object.fromEntries(PIECES.map(([cle]) => [cle, pieces[`${cle}.md`]])),
  };
  noter(f, "dossier · analyse, CV et lettre écrits");
  return f.dossier;
}
