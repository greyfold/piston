// Confidentialité : les coordonnées de la personne ne partent jamais vers l'IA. Portage fidèle de
// src/jobsearch/confidentialite.py : avant chaque appel, tout ce qui identifie ou permet de joindre la personne
// est remplacé par une balise ({NOM_COMPLET}, {PRENOM}, {NOM}, {ADRESSE}, {RUE}, {TELEPHONE}, {EMAIL}, {SITE},
// {LINKEDIN}, {DATE_NAISSANCE}, {AVS}) ; la réponse reprend les vraies valeurs ici, dans le navigateur.
//
// Différences de moteur d'expressions avec Python : \w y est Unicode (ici [\p{L}\p{N}_], drapeau u), et les
// groupes « (?i:…) » sont écrits lettre par lettre ([jJ]).

import DEF from "./definitions.js";
import { decomposerTelephone } from "./profil.js";

export const ORDRE = ["AVS", "EMAIL", "LINKEDIN", "SITE", "ADRESSE", "TELEPHONE", "DATE_NAISSANCE", "NOM_COMPLET",
  "RUE", "NOM", "PRENOM"];
export const LIBELLES = {
  NOM_COMPLET: "nom et prénom", PRENOM: "prénom", NOM: "nom de famille", ADRESSE: "adresse",
  RUE: "rue et numéro", TELEPHONE: "téléphone", EMAIL: "adresse e-mail", SITE: "site web",
  LINKEDIN: "profil LinkedIn", DATE_NAISSANCE: "date de naissance", AVS: "numéro AVS",
};

const W = "[\\p{L}\\p{N}_]";
const re = (motif, drapeaux = "") => new RegExp(motif, "gu" + drapeaux);

const CHAMPS_DOCUMENT = [
  [/^(?:pr[ée]nom|first\s*name|vorname)$/u, "prenom"],
  [/^(?:nom(?:\s+complet)?|name|full\s*name|nachname)$/u, "nom"],
  [/^(?:adresse|address|domicile|wohnadresse)$/u, "adresse"],
  [/^(?:t[ée]l[ée]phone|t[ée]l\.?|mobile|natel|portable|phone|handy|telefon)$/u, "telephone"],
  [/^(?:e-?mail|courriel|mail)$/u, "email"],
  [/^(?:site(?:\s+web)?|website|web)$/u, "site"],
  [/^linkedin$/u, "linkedin"],
  [/^(?:date\s+de\s+naissance|naissance|n[ée]e?\s+le|date\s+of\s+birth|birth(?:day|date)?|geburtsdatum)$/u, "date_naissance"],
  [/^(?:n[°o]?\s*avs|num[ée]ro\s+avs|avs|ahv(?:-?nr\.?)?)$/u, "avs"],
];
const SECTIONS_IDENTITE = /identit|coordonn|contact|personnel|personal|kontakt|persönlich/iu;

export const ABRI_OUVRANT = "⦃";
export const ABRI_FERMANT = "⦄";
const BALISE = () => /\{\{?\s*([A-Z][A-Z_]*?(?:_\d+)?)\s*\}?\}/giu;
const EMAIL = () => re(`(?<![\\p{L}\\p{N}_.+-])[\\p{L}\\p{N}_.+-]+@[\\p{L}\\p{N}_-]+(?:\\.[\\p{L}\\p{N}_-]+)+`);
const TELEPHONE = () => re("(?<![\\p{L}\\p{N}_+])(?:(?:\\+|00)\\d{1,3}[\\s.\\-/]?(?:\\(0\\)[\\s.\\-/]?)?\\d{1,4}(?:[\\s.\\-/]?\\d{2,4}){2,4}"
  + "|\\(?0\\d{2}\\)?[\\s.\\-/]?\\d{3}[\\s.\\-/]?\\d{2}[\\s.\\-/]?\\d{2})(?!\\d)");
const AVS = () => /(?<!\d)756[.\s]?\d{4}[.\s]?\d{4}[.\s]?\d{2}(?!\d)/gu;

const MOIS = {
  1: ["janvier", "janv", "january", "jan", "januar", "jänner"],
  2: ["février", "fevrier", "févr", "fevr", "february", "feb", "februar"],
  3: ["mars", "march", "mar", "märz", "marz"],
  4: ["avril", "avr", "april", "apr"],
  5: ["mai", "may"],
  6: ["juin", "june", "jun", "juni"],
  7: ["juillet", "juil", "july", "jul", "juli"],
  8: ["août", "aout", "august", "aug"],
  9: ["septembre", "sept", "september", "sep"],
  10: ["octobre", "oct", "october", "oktober", "okt"],
  11: ["novembre", "nov", "november"],
  12: ["décembre", "decembre", "déc", "dec", "december", "dezember", "dez"],
};
const ACCENTS = { a: "aàâäáãå", e: "eéèêë", i: "iîïíì", o: "oôöóòõ", u: "uûüúù", c: "cç", n: "nñ", y: "yÿ" };

export const plier = (t) => String(t ?? "").normalize("NFKD").replace(/\p{M}/gu, "");
export const echapper = (s) => String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const estLettre = (c) => /\p{L}/u.test(c);

/** Motif d'un texte qui accepte les accents en plus ou en moins et toute suite d'espaces. */
export function souple(texte) {
  const out = [];
  for (const c of String(texte).trim()) {
    if (/\s/u.test(c)) {
      if (!out.length || out[out.length - 1] !== "\\s+") out.push("\\s+");
      continue;
    }
    const base = plier(c).toLowerCase();
    if (estLettre(c) && base in ACCENTS) {
      out.push(`[${c !== c.toLowerCase() ? ACCENTS[base].toUpperCase() : ACCENTS[base]}]`);
    } else {
      out.push(echapper(c));
    }
  }
  return out.join("");
}

/** « (?i:x) » écrit à la main : chaque lettre accepte ses deux casses. */
function insensible(motif) {
  let out = "";
  let echappe = false;
  let classe = false;
  for (const c of motif) {
    if (echappe) { out += c; echappe = false; continue; }
    if (c === "\\") { out += c; echappe = true; continue; }
    if (c === "[") classe = true;
    if (c === "]") classe = false;
    const bas = c.toLowerCase();
    const haut = c.toUpperCase();
    if (estLettre(c) && bas !== haut) out += classe ? bas + haut : `[${bas}${haut}]`;
    else out += c;
  }
  return out;
}

const mot = (motif) => `(?<![\\p{L}\\p{N}_@.{])(?:${motif})(?![\\p{L}\\p{N}_@}])`;

// --- Motifs par champ ------------------------------------------------------------------------------------

const motifsEmail = (v) => [re(`(?<![\\p{L}\\p{N}_.+-])${echapper(v.trim())}(?![\\p{L}\\p{N}_-])`, "i")];

export function coeurUrl(v) {
  return v.trim().replace(/^https?:\/\//i, "").replace(/^www\./i, "").replace(/\/+$/, "");
}

function motifsUrl(v) {
  const coeur = coeurUrl(v);
  if (coeur.length < 4) return [];
  return [re(`(?<![\\p{L}\\p{N}_@./-])(?:https?://)?(?:www\\.)?${echapper(coeur)}/?(?![\\p{L}\\p{N}_/-]|\\.${W})`, "i")];
}

function motifsTelephone(v) {
  const chiffres = v.replace(/\D/g, "");
  if (chiffres.length < 7) return [];
  const { pays, numero } = decomposerTelephone(v.trim().startsWith("00") ? "+" + v.trim().slice(2) : v);
  const code = DEF.indicatifs[pays] || "";
  const national = (numero || chiffres).replace(/^0/, "");
  const sep = "[\\s.\\-/)(]{0,2}";
  const corps = [...national].join(sep);
  const prefixe = code ? `(?:(?:\\+|00)${code}${sep}(?:\\(0\\)${sep})?|0${sep})?` : `(?:0${sep})?`;
  return [re(`(?<![\\p{L}\\p{N}_+])\\(?${prefixe}${corps}(?!\\d)`)];
}

function lireDate(v) {
  const t = plier(v).toLowerCase().trim();
  let m = t.match(/(\d{4})-(\d{1,2})-(\d{1,2})/);
  if (m) return [Number(m[3]), Number(m[2]), Number(m[1])];
  m = t.match(/(?<!\d)(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4}|\d{2})(?!\d)/);
  if (m) return [Number(m[1]), Number(m[2]), Number(m[3])];
  for (const [n, noms] of Object.entries(MOIS)) {
    for (let nom of noms) {
      nom = plier(nom);
      m = t.match(new RegExp(`(\\d{1,2})(?:er|st|nd|rd|th)?\\.?\\s+${nom}\\.?\\s+(\\d{4})`))
        || t.match(new RegExp(`${nom}\\.?\\s+(\\d{1,2})(?:st|nd|rd|th)?,?\\s+(\\d{4})`));
      if (m) return [Number(m[1]), Number(n), Number(m[2])];
    }
  }
  return null;
}

function motifsDate(v) {
  const d = lireDate(v);
  if (!d) return v.trim().length >= 6 ? [re(souple(v), "i")] : [];
  const [j, m, a] = d;
  const jj = `0?${j}`;
  const noms = [...MOIS[m]].sort((x, y) => y.length - x.length).map(souple).join("|");
  const annees = a >= 100 ? [String(a)] : [`19${String(a).padStart(2, "0")}`, `20${String(a).padStart(2, "0")}`];
  const annee = `(?:${annees.join("|")})`;
  const court = String(a % 100).padStart(2, "0");
  const motifs = [
    `(?<!\\d)${jj}\\s*[./-]\\s*0?${m}\\s*[./-]\\s*(?:${annees.join("|")}|${court})(?!\\d)`,
    `(?<!\\d)${jj}(?:er|st|nd|rd|th)?\\.?\\s+(?:${noms})\\.?\\s+${annee}(?!\\d)`,
    `(?<![\\p{L}\\p{N}_])(?:${noms})\\.?\\s+${jj}(?:st|nd|rd|th)?,?\\s+${annee}(?!\\d)`,
  ];
  if (a >= 100) motifs.push(`(?<!\\d)${a}-${String(m).padStart(2, "0")}-${String(j).padStart(2, "0")}(?!\\d)`);
  return motifs.map((p) => re(p, "i"));
}

function variantesRue(rue) {
  rue = String(rue || "").trim();
  const out = [souple(rue)];
  const m = rue.match(/^(?<nom>.+?)[,\s]+(?<num>\d+\s?[a-zA-Z]?)$/u) || rue.match(/^(?<num>\d+\s?[a-zA-Z]?)[,\s]+(?<nom>[^\d].*)$/u);
  if (m) {
    const nom = souple(m.groups.nom.replace(/^[ ,]+|[ ,]+$/g, ""));
    const num = souple(m.groups.num);
    out.push(`${nom}\\s*,?\\s*${num}`, `${num}\\s*,?\\s*${nom}`);
  }
  return out;
}

function motifsAdresse(rue, npa, ville) {
  if (!(rue && npa && ville)) return [];
  return variantesRue(rue).map((r) => re(`${r}\\s*[,·|]?\\s*${echapper(npa)}\\s+${souple(ville)}`, "i"));
}

function motifsRue(rue) {
  if (!rue || rue.trim().length < 4) return [];
  return variantesRue(rue).map((r) => re(mot(r), "i"));
}

function motifsNomComplet(prenom, nom) {
  if (!(prenom && nom)) return [];
  return [re(mot(`${souple(prenom)}\\s+${souple(nom)}`), "i")];
}

const CIVILITES = ["M.", "Mr", "Mme", "Mlle", "Me", "Dr", "Dre", "Pr", "Prof.", "Mrs", "Ms",
  "Monsieur", "Madame", "Mademoiselle", "Docteur", "Maître", "Professeur"];

/** Prénom ou nom seul, à la casse près ou tout en capitales ; un nom de deux lettres seulement près d'une
 *  civilité ou de l'autre nom (voir confidentialite._motifs_seul). */
function motifsSeul(valeur, autre = "", baliseAutre = "") {
  valeur = String(valeur || "").trim();
  if ([...valeur].length < 2) return [];
  if ([...valeur].length > 2) return [re(mot(souple(valeur))), re(mot(souple(valeur.toUpperCase())))];
  valeur = valeur[0].toUpperCase() + valeur.slice(1).toLowerCase();
  const coeur = `(?:${souple(valeur)}|${souple(valeur.toUpperCase())})`;
  const debutMot = "(?<![\\p{L}\\p{N}_])";
  const conditions = CIVILITES.map((c) => `(?<=${debutMot}${insensible(echapper(c))}\\s)`);
  if (String(autre || "").trim()) {
    const voisin = insensible(souple(autre));
    conditions.push(`(?<=${debutMot}${voisin.replaceAll("\\s+", "\\s")}\\s)`);
    conditions.push(`(?=${coeur}\\s+${voisin}(?![\\p{L}\\p{N}_@}]))`);
    for (const forme of [voisin, echapper(`{${baliseAutre}}`)]) conditions.push(`(?<=${forme}[-_.])`);
    conditions.push(`(?=[-_.](?:${echapper(`{${baliseAutre}}`)}|${voisin}(?![\\p{L}\\p{N}_@}])))`);
  }
  return [re(`(?<![\\p{L}\\p{N}_@.{])(?:${conditions.join("|")})${coeur}(?![\\p{L}\\p{N}_@}])`)];
}

function motifsComposes(prenom, nom) {
  if (!(prenom && nom)) return [];
  const p = souple(prenom);
  const n = souple(nom);
  return [[p, n], [n, p]].map(([a, b]) => re(`(?<![\\p{L}\\p{N}_@.{])(${a})([-_.])(${b})(?![\\p{L}\\p{N}_@}])`, "i"));
}

const motsNom = (v) => plier(v).toLowerCase().split(/[^a-z]+/).filter((w) => w.length >= 2);

function localContientNom(local, noms) {
  local = plier(local).toLowerCase();
  const mots = local.split(/[^a-z]+/).filter(Boolean);
  return noms.some((n) => mots.includes(n) || (n.length >= 4 && local.includes(n)));
}

// --- Valeurs ---------------------------------------------------------------------------------------------

/** {champ: [valeurs]} des lignes d'identité d'un texte, sous un titre d'identité ou de coordonnées. */
export function lignesIdentite(texte) {
  const trouve = {};
  let dedans = false;
  for (const ligne of String(texte || "").split(/\r?\n/)) {
    const titre = ligne.match(/^\s{0,3}#{1,6}\s+(.*)$/u);
    if (titre) {
      dedans = SECTIONS_IDENTITE.test(titre[1]);
      continue;
    }
    if (!dedans) continue;
    const m = ligne.match(/^\s*\|\s*\**([^|*]+?)\**\s*\|\s*([^|]+?)\s*\|\s*$/u) || ligne.match(/^\s*[-*]?\s*\**([^:*|]{2,30}?)\**\s*:\s*(.+?)\s*$/u);
    if (!m || /^[-: ]*$/.test(m[2])) continue;
    const libelle = m[1].trim();
    const valeur = m[2].replace(/^[*\s]+|[*\s]+$/g, "");
    for (const [motif, champ] of CHAMPS_DOCUMENT) {
      if (motif.test(plier(libelle).toLowerCase()) || motif.test(libelle.toLowerCase())) {
        (trouve[champ] ||= []).push(valeur);
        break;
      }
    }
  }
  return trouve;
}

function adresseDocument(v) {
  const m = v.trim().match(/^(?<rue>.+?)\s*[,·]\s*(?<npa>\d{4,5})\s+(?<ville>.+)$/u);
  return m ? { ...m.groups } : null;
}

export class Masque {
  constructor() {
    this.valeurs = {};     // balise → ce qu'elle rend
    this.motifs = [];      // [[balise, RegExp]] dans l'ordre d'application
    this.numeros = {};     // valeur détectée → balise numérotée
    this.noms = [];        // mots du prénom et du nom (e-mails bâtis dessus)
    this.composes = [];    // [[balise 1, balise 2, RegExp]] : « jean-li »
  }

  ajouter(balise, rendu, motifs) {
    if (!rendu || !motifs.length) return;
    if (!(balise in this.valeurs)) this.valeurs[balise] = rendu;
    for (const m of motifs) this.motifs.push([balise, m]);
  }

  trier() {
    const rang = (b) => (ORDRE.includes(b) ? ORDRE.indexOf(b) : ORDRE.length);
    this.motifs.sort((a, b) => rang(a[0]) - rang(b[0]));
    return this;
  }

  copie() {
    const m = new Masque();
    Object.assign(m.valeurs, this.valeurs);
    m.motifs = [...this.motifs];
    Object.assign(m.numeros, this.numeros);
    m.noms = [...this.noms];
    m.composes = [...this.composes];
    return m;
  }

  numerotee(base, valeur) {
    const cle = base + "\u0000" + valeur.trim().replace(/\s+/g, " ").toLowerCase();
    if (!(cle in this.numeros)) {
      const n = 1 + Object.keys(this.valeurs).filter((b) => b === base || b.startsWith(base + "_")).length;
      const balise = n === 1 ? base : `${base}_${n}`;
      this.numeros[cle] = balise;
      this.valeurs[balise] = valeur.trim();
    }
    return `{${this.numeros[cle]}}`;
  }

  /** Le texte, coordonnées remplacées par leurs balises. `contexte` : toute autre adresse e-mail et tout
   *  autre numéro reçoivent aussi la leur ; `neutraliser` : les balises déjà écrites (contenu non fiable)
   *  sont mises à l'abri, pour que `demasquer` ne les remplace pas par une vraie valeur. */
  masquer(texte, { contexte = false, neutraliser = false } = {}) {
    if (!texte) return texte;
    if (neutraliser) texte = texte.replace(BALISE(), (m) => m.replaceAll("{", ABRI_OUVRANT).replaceAll("}", ABRI_FERMANT));
    const appliquer = (filtre) => {
      for (const [balise, motif] of this.motifs.filter(([b]) => filtre(b))) {
        motif.lastIndex = 0;
        texte = texte.replace(motif, `{${balise}}`);
      }
    };
    appliquer((b) => b === "AVS" || b === "EMAIL");
    if (this.noms.length) {
      texte = texte.replace(EMAIL(), (m) => (localContientNom(m.slice(0, m.lastIndexOf("@")), this.noms) ? this.numerotee("EMAIL", m) : m));
    }
    appliquer((b) => b !== "AVS" && b !== "EMAIL");
    for (const [premier, second, motif] of this.composes) {
      texte = texte.replace(motif, (_, a, sep) => `{${premier}}${sep}{${second}}`);
    }
    texte = texte.replace(AVS(), (m) => this.numerotee("AVS", m));
    if (contexte) {
      texte = texte.replace(EMAIL(), (m) => this.numerotee("EMAIL", m));
      texte = texte.replace(TELEPHONE(), (m) => this.numerotee("TELEPHONE", m));
    }
    return texte;
  }

  /** Chaque balise connue reprend sa valeur ; une balise inconnue reste telle quelle. */
  demasquer(texte) {
    if (typeof texte !== "string" || (!texte.includes("{") && !texte.includes(ABRI_OUVRANT))) return texte;
    if (texte.includes("{")) texte = texte.replace(BALISE(), (m, b) => this.valeurs[b.toUpperCase()] ?? m);
    return texte.replaceAll(ABRI_OUVRANT, "{").replaceAll(ABRI_FERMANT, "}");
  }

  demasquerObjet(o) {
    if (typeof o === "string") return this.demasquer(o);
    if (Array.isArray(o)) return o.map((x) => this.demasquerObjet(x));
    if (o && typeof o === "object") return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, this.demasquerObjet(v)]));
    return o;
  }

  balisesDans(texte) {
    const vues = new Set([...String(texte || "").matchAll(BALISE())].map((m) => m[1]));
    return ORDRE.filter((b) => vues.has(b));
  }
}

/** Le masque des coordonnées : celles du profil (`identite`), puis celles des lignes d'identité des documents. */
export function construire(identite = {}, documents = "") {
  const i = Object.fromEntries(Object.entries(identite || {}).filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => [k, String(v).trim()]));
  const doc = lignesIdentite(documents);
  const m = new Masque();

  let prenom = i.prenom || "";
  let nom = i.nom || "";
  const complets = (doc.nom || []).filter((v) => v.split(/\s+/).length >= 2);
  if (!(prenom && nom) && complets.length) {
    const mots = complets[0].split(/\s+/);
    prenom ||= mots[0];
    nom ||= mots.slice(1).join(" ");
  }
  if (prenom && nom) m.ajouter("NOM_COMPLET", `${prenom} ${nom}`, motifsNomComplet(prenom, nom));
  for (const v of complets) {
    const mots = v.split(/\s+/);
    m.ajouter("NOM_COMPLET", v, motifsNomComplet(mots[0], mots.slice(1).join(" ")));
  }
  m.ajouter("PRENOM", prenom, motifsSeul(prenom, nom, "NOM"));
  m.ajouter("NOM", nom, motifsSeul(nom, prenom, "PRENOM"));
  for (const v of doc.prenom || []) m.ajouter("PRENOM", v, motifsSeul(v, nom, "NOM"));
  for (const v of doc.nom || []) if (v.split(/\s+/).length === 1) m.ajouter("NOM", v, motifsSeul(v, prenom, "PRENOM"));
  if (prenom && nom && "PRENOM" in m.valeurs && "NOM" in m.valeurs) {
    const [a, b] = motifsComposes(prenom, nom);
    m.composes = [["PRENOM", "NOM", a], ["NOM", "PRENOM", b]];
  }
  m.noms = [...new Set([prenom, nom, ...(doc.prenom || []), ...(doc.nom || [])].flatMap(motsNom))].sort();

  const rue = i.adresse || "";
  const npa = i.npa || "";
  const ville = i.ville || "";
  const adressesDoc = (doc.adresse || []).map(adresseDocument).filter(Boolean);
  if (rue && npa && ville) m.ajouter("ADRESSE", `${rue}, ${npa} ${ville}`, motifsAdresse(rue, npa, ville));
  for (const a of adressesDoc) m.ajouter("ADRESSE", `${a.rue}, ${a.npa} ${a.ville}`, motifsAdresse(a.rue, a.npa, a.ville));
  for (const r of [rue, ...adressesDoc.map((a) => a.rue)]) m.ajouter("RUE", rue || r, motifsRue(r));

  for (const [champ, balise, fabrique] of [["email", "EMAIL", motifsEmail], ["telephone", "TELEPHONE", motifsTelephone],
    ["date_naissance", "DATE_NAISSANCE", motifsDate], ["avs", "AVS", (v) => [re(echapper(v))]]]) {
    const valeurs = (i[champ] ? [i[champ]] : []).concat(doc[champ] || []);
    for (const v of valeurs) m.ajouter(balise, valeurs[0], fabrique(v));
  }
  for (const [champ, balise] of [["site", "SITE"], ["linkedin", "LINKEDIN"]]) {
    const valeurs = (i[champ] ? [i[champ]] : []).concat(doc[champ] || []);
    if (!valeurs.length) continue;
    const rendu = (doc[champ] || []).find((v) => coeurUrl(v).toLowerCase() === coeurUrl(valeurs[0]).toLowerCase()) || valeurs[0];
    for (const v of valeurs) m.ajouter(balise, rendu, motifsUrl(v));
  }
  return m.trier();
}

export function consigne(balises) {
  return "Confidentialité : les coordonnées de la personne ont été remplacées par des balises entre accolades ("
    + balises.map((b) => `{${b}} : ${LIBELLES[b] || b.toLowerCase()}`).join(", ")
    + "). Écris-les telles quelles, accolades comprises, là où la coordonnée doit figurer (en-tête du CV, signature de la lettre, champ d'un formulaire) : elles reprennent leur vraie valeur à la réception. N'en invente aucune, ne les traduis pas, ne les commente pas et ne signale pas qu'une coordonnée manque.";
}

/** (texte masqué, balises) : ce que l'IA reçoit d'un texte (page Confidentialité). */
export function apercu(texte, identite = {}) {
  const m = construire(identite, texte);
  const masque = m.masquer(texte, { contexte: true });
  return [masque, m.balisesDans(masque).map((b) => [b, LIBELLES[b] || b])];
}
