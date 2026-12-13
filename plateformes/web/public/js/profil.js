// « Ma recherche » : le profil, rangé dans le coffre sous `profil`, aux mêmes clés et dans les mêmes formes que
// le profil.yaml de l'app de bureau (src/jobsearch/profil.py) : un profil passe de l'une à l'autre tel quel.
// Ce module ne touche pas au DOM : il lit et écrit le profil, et transforme les champs d'un formulaire
// (FormData ou tout objet qui a getAll) en valeurs validées, avec les règles de profil.enregistrer.

import DEF from "./definitions.js";

export { DEF };

export class ProfilInvalide extends Error {}

export const LINKEDIN = "https://www.linkedin.com/in/";
const OBJECTIFS_RYTHME = new Set(["objectifs.semaine_min", "objectifs.mois_min"]);
const LISTES_CV = new Set(["dossier.formations", "dossier.certifications", "dossier.langues"]);

export function etape(id) {
  return DEF.etapes.find((e) => e.id === id) || null;
}

/** La valeur d'une clé pointée (« identite.prenom ») ; `defaut` si elle manque. */
export function lire(p, cle, defaut = undefined) {
  let v = p;
  for (const k of cle.split(".")) {
    if (v === null || typeof v !== "object" || !(k in v)) return defaut;
    v = v[k];
  }
  return v;
}

export function poser(p, cle, v) {
  const ks = cle.split(".");
  let o = p;
  for (const k of ks.slice(0, -1)) {
    if (o[k] === null || typeof o[k] !== "object" || Array.isArray(o[k])) o[k] = {};
    o = o[k];
  }
  o[ks[ks.length - 1]] = v;
}

export function retirer(p, cle) {
  const ks = cle.split(".");
  const chemin = [];
  let o = p;
  for (const k of ks.slice(0, -1)) {
    if (o === null || typeof o !== "object" || !(k in o)) return;
    chemin.push([o, k]);
    o = o[k];
  }
  if (o && typeof o === "object") delete o[ks[ks.length - 1]];
  // Les dictionnaires vidés disparaissent, comme dans l'app de bureau.
  for (const [parent, k] of chemin.reverse()) {
    if (parent[k] && typeof parent[k] === "object" && !Object.keys(parent[k]).length) delete parent[k];
  }
}

const espaces = (v) => String(v ?? "").replace(/\s+/g, " ").trim();

/** Comme prefilter.plier : sans accents, en minuscules. */
export function plier(t) {
  return String(t ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
}

/** « 3/2024 », « 03.2024 », « 2024-03 » → « 03.2024 » ; une année seule reste l'année ; null sinon. */
export function moisAnnee(v) {
  v = String(v ?? "").replace(/\s+/g, "");
  if (!v) return "";
  if (/^(19|20)\d\d$/.test(v)) return v;
  const m = v.match(/^(\d{1,2})[./-](\d{4})$/) || v.match(/^(\d{4})[./-](\d{1,2})$/);
  if (!m) return null;
  const [mo, a] = m[2].length === 4 ? [m[1], m[2]] : [m[2], m[1]];
  return Number(mo) >= 1 && Number(mo) <= 12 && Number(a) >= 1900 && Number(a) <= 2100
    ? String(Number(mo)).padStart(2, "0") + "." + a : null;
}

/** Une ligne enregistrée « a | b | c » → ses cases, autant que de colonnes (la dernière garde le reste). */
export function colonnesDeLigne(c, ligne) {
  const n = c.colonnes.length || 1;
  const morceaux = String(ligne ?? "").split("|");
  const cases = morceaux.slice(0, n - 1).concat(n > 1 ? [morceaux.slice(n - 1).join("|")] : [morceaux.join("|")])
    .map((x) => x.trim());
  while (cases.length < n) cases.push("");
  return cases.slice(0, n);
}

/** La valeur d'une case telle que sa liste la propose : « anglais » → « Anglais ». */
function choixDeColonne(col, v) {
  if (!col.choix || !v) return v;
  return col.choix.find((o) => plier(o) === plier(v)) || v;
}

// --- Téléphone : « +41 79 123 45 67 » ⇄ (pays, chiffres nationaux) -------------------------------------------

const chiffres = (s) => String(s ?? "").replace(/\D/g, "");

/** Le pays d'un numéro enregistré (indicatif le plus long qui correspond), sinon `defaut`. */
export function decomposerTelephone(numero, defaut = DEF.indicatif_defaut) {
  const brut = String(numero ?? "").trim();
  const ch = chiffres(brut);
  if (!brut.startsWith("+") || !ch) return { pays: defaut, numero: ch };
  for (let n = 4; n >= 1; n--) {
    const ind = ch.slice(0, n);
    const candidats = Object.keys(DEF.indicatifs).filter((p) => DEF.indicatifs[p] === ind);
    if (candidats.length) {
      const pays = candidats.includes(defaut) ? defaut : candidats.includes("US") ? "US" : candidats[0];
      return { pays, numero: ch.slice(n) };
    }
  }
  return { pays: defaut, numero: ch };
}

/** Ce que champs.js a écrit dans le champ caché (« +41 79 123 45 67 ») ; un numéro sans indicatif prend celui
 *  du pays par défaut. */
export function normaliserTelephone(v) {
  v = espaces(v);
  if (!chiffres(v)) return "";
  if (v.startsWith("+")) return v;
  const national = chiffres(v).replace(/^0/, "");
  return "+" + DEF.indicatifs[DEF.indicatif_defaut] + " " + national;
}

// --- Valeurs d'un champ, pour le formulaire -------------------------------------------------------------------

/** La valeur à montrer dans le champ `c` (chaîne, liste, postes, lignes ou critères). */
export function valeurChamp(p, c) {
  if (c.type === "regles") {
    const off = new Set(lire(p, "exclusions.desactivees") || []);
    return idsAuChoix().filter((i) => !off.has(i));
  }
  const v = lire(p, c.cle);
  switch (c.type) {
    case "liste":
    case "liste_choix":
    case "cantons":
      return Array.isArray(v) ? v.map(String) : v ? String(v).split("\n").filter(Boolean) : [];
    case "lignes":
      return (Array.isArray(v) ? v : []).map((l) => colonnesDeLigne(c, l));
    case "postes":
      return normaliserPostes(Array.isArray(v) ? v : []);
    case "criteres":
      return v && typeof v === "object" ? v : {};
    case "nombre":
      return v === undefined || v === null || v === 0 ? "" : String(v);
    case "url":
      if (c.prefixe && typeof v === "string" && v.startsWith(c.prefixe)) return v.slice(c.prefixe.length);
      return v ? String(v) : "";
    default:
      return v === undefined || v === null ? "" : String(v);
  }
}

// --- Du formulaire au profil -------------------------------------------------------------------------------

function valeurs(f, nom) {
  return f.getAll(nom).flatMap((v) => String(v).split(/\r?\n/));
}

function ajouts(f, nom, virgules) {
  return valeurs(f, nom + ".ajout").flatMap((v) => v.split(virgules ? /[;,]/ : /;/));
}

const intitule = (t) => espaces(t).slice(0, 120);

/** [{intitule, variantes}] : chaque intitulé une seule fois, d'un poste à l'autre. */
export function normaliserPostes(v) {
  const vus = new Set();
  const out = [];
  for (let x of v || []) {
    x = typeof x === "string" ? { intitule: x } : { ...(x || {}) };
    const titres = [];
    for (let t of [x.intitule].concat(x.variantes || [])) {
      t = intitule(t);
      if (t && !vus.has(t.toLowerCase())) {
        vus.add(t.toLowerCase());
        titres.push(t);
      }
    }
    if (titres.length) out.push({ intitule: titres[0], variantes: titres.slice(1) });
  }
  return out;
}

function postesDuFormulaire(f, cle) {
  const intit = f.getAll(cle + ".intitule").map(String);
  const vars = f.getAll(cle + ".variantes").map(String);
  return normaliserPostes(intit.map((i, n) => ({ intitule: i, variantes: (vars[n] || "").split(/[,;]/) })));
}

function lignesDuFormulaire(f, c) {
  const cols = c.colonnes.map((col) => f.getAll(c.cle + "." + col.cle).map(String));
  const n = Math.max(0, ...cols.map((x) => x.length));
  const lignes = [];
  for (let i = 0; i < n; i++) {
    const cases = cols.map((col) => espaces(col[i] || "").replace(/\|/g, "/"));
    if (!cases.some(Boolean)) continue;
    if (!cases[0]) throw new ProfilInvalide(`${c.libelle} : une ligne n'a pas de ${c.colonnes[0].libelle.toLowerCase()}`);
    c.colonnes.forEach((col, j) => {
      if (col.cle === "date" && cases[j]) {
        const d = moisAnnee(cases[j]);
        if (d === null) throw new ProfilInvalide(`${c.libelle} : « ${cases[j]} » n'est pas une date MM.AAAA`);
        cases[j] = d;
      } else {
        cases[j] = choixDeColonne(col, cases[j]);
      }
    });
    while (cases.length && !cases[cases.length - 1]) cases.pop();
    lignes.push(cases.join(" | "));
  }
  return lignes;
}

/** La clé de doublon d'une ligne de liste du CV : le nom (le diplôme et son établissement pour la formation). */
function nomDansListe(ligne, cle) {
  const cases = ligne.split("|").map((x) => plier(x));
  return cle === "dossier.formations" ? cases.slice(0, 2).join("|") : cases[0];
}

/** Comme profil._convertir : une valeur saisie → sa forme enregistrée. Lève ProfilInvalide. */
export function convertir(c, brut) {
  const t = c.type;
  if (["liste", "liste_choix", "cantons", "lignes"].includes(t)) {
    const vus = new Set();
    const out = [];
    for (let ligne of (Array.isArray(brut) ? brut : String(brut ?? "").split("\n"))) {
      ligne = espaces(ligne);
      if (c.cle === "recherche.cantons") {
        ligne = ligne.toUpperCase();
        if (ligne && !DEF.cantons.some(([k]) => k === ligne)) {
          throw new ProfilInvalide(`${c.libelle} : « ${ligne} » n'est pas une abréviation de canton`);
        }
      }
      const cle = LISTES_CV.has(c.cle) ? nomDansListe(ligne, c.cle) : ligne;
      if (ligne && !vus.has(cle)) {
        vus.add(cle);
        out.push(ligne);
      }
    }
    return out;
  }
  let v = espaces(brut);
  if (t === "nombre") {
    if (!v) return OBJECTIFS_RYTHME.has(c.cle) ? 0 : null;
    if (!/^\d+$/.test(v)) throw new ProfilInvalide(`${c.libelle} : un nombre entier, 0 ou plus`);
    return Number(v);
  }
  if (t === "email" && v && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v)) {
    throw new ProfilInvalide(`${c.libelle} : adresse invalide`);
  }
  if (t === "tel") return normaliserTelephone(v);
  if (t === "choix" && v && !(c.choix || []).includes(v)) {
    throw new ProfilInvalide(`${c.libelle} : choisir dans la liste`);
  }
  if (t === "url" && v && c.prefixe === LINKEDIN) {
    let ident = v.replace(/^(https?:\/\/)?([a-z]{2,3}\.)?(www\.)?linkedin\.com\//i, "");
    ident = ident.replace(/^\/?in\//, "").split("?")[0].split("#")[0].replace(/^\/+|\/+$/g, "");
    if (!/^[^\s/]+$/.test(ident)) throw new ProfilInvalide(`${c.libelle} : la fin de l'adresse, par exemple prenom-nom`);
    return LINKEDIN + ident;
  }
  if (t === "url" && v && !/^https?:\/\//.test(v)) v = "https://" + v;
  return v;
}

// --- Critères non négociables (profil.normaliser_criteres) ---------------------------------------------------

/** Les champs `critere.<clé>` d'un formulaire → {clé: valeur brute}. */
export function criteresDuFormulaire(f) {
  const d = {};
  for (const c of DEF.criteres) {
    const nom = "critere." + c.cle;
    if (c.type === "plusieurs") d[c.cle] = valeurs(f, nom);
    else if (c.type === "liste") d[c.cle] = valeurs(f, nom).concat(ajouts(f, nom, c.virgules));
    else d[c.cle] = valeurs(f, nom)[0] ?? "";
  }
  return d;
}

// Aucun montant de salaire ne part vers l'IA ni ne s'enregistre (CLAUDE.md) : un nombre suivi d'une devise,
// ou une devise suivie d'un nombre, est retiré d'un texte libre (comme parcours.sans_montants).
const MONTANT = /(?:\b(?:CHF|EUR|USD|Fr\.?|€|\$)\s*\d[\d'’.,\s]*(?:k\b)?)|(?:\d[\d'’.,\s]*(?:k\b)?\s*(?:CHF|EUR|USD|francs?|Fr\.|€|\$))/gi;
export function sansMontants(t) {
  return String(t ?? "").replace(MONTANT, "").replace(/\s{2,}/g, " ").trim();
}

const propre = (v, n = 300) => sansMontants(espaces(v)).slice(0, n);

/** {clé: valeur} validé : seulement les critères remplis, chacun dans sa forme. Lève ProfilInvalide. */
export function normaliserCriteres(d) {
  const out = {};
  const erreurs = [];
  for (const c of DEF.criteres) {
    let v = (d || {})[c.cle];
    if (c.type === "un") {
      v = String(v ?? "").trim();
      if (v && !c.choix.some(([k]) => k === v)) erreurs.push(`${c.libelle} : choisir dans la liste`);
      else if (v) out[c.cle] = v;
    } else if (c.type === "plusieurs") {
      const vus = new Set((Array.isArray(v) ? v : v ? [v] : []).map(String));
      const gardes = c.choix.map(([k]) => k).filter((k) => vus.has(k));
      if (gardes.length) out[c.cle] = gardes;
    } else if (c.type === "nombre") {
      v = String(v ?? "").trim();
      if (v && (!/^\d+$/.test(v) || Number(v) > 500)) erreurs.push(`${c.libelle} : un nombre entier`);
      else if (v) out[c.cle] = Number(v);
    } else if (c.type === "texte") {
      if ((v = propre(v))) out[c.cle] = v;
    } else {
      const items = [...new Set((Array.isArray(v) ? v : String(v ?? "").split("\n")).map((x) => propre(x, 200)))]
        .filter(Boolean).slice(0, 20);
      if (items.length) out[c.cle] = items;
    }
  }
  if ("taux_min" in out || "taux_max" in out) {
    const mini = out.taux_min;
    if (!("taux_max" in out)) out.taux_max = 100;
    if (mini === undefined) erreurs.push("taux d'activité : indique le minimum");
    else if (!(mini >= 10 && mini <= out.taux_max && out.taux_max <= 100)) {
      erreurs.push("taux d'activité : entre 10 et 100 %, le minimum avant le maximum");
    }
  }
  if (erreurs.length) throw new ProfilInvalide(erreurs.join(" ; "));
  return out;
}

/** Les règles du pré-tri que le profil peut désactiver (profil._ids_au_choix). */
export function idsAuChoix() {
  return DEF.pretri.au_choix.flatMap(([, rs]) => rs.map((r) => r[0]));
}

// --- Une étape entière ---------------------------------------------------------------------------------------

/** Les champs de l'étape `id`, tels que saisis dans `f`, posés dans une copie de `p`. Lève ProfilInvalide
 *  (toutes les erreurs de l'étape, séparées par « ; ») sans rien changer. */
export function enregistrerEtape(p, id, f) {
  const e = etape(id);
  if (!e) throw new ProfilInvalide("étape inconnue");
  const copie = structuredClone(p || {});
  const erreurs = [];
  for (const c of e.champs) {
    let v;
    if (c.type === "regles") {
      const cochees = new Set(f.getAll(c.cle));
      const off = idsAuChoix().filter((i) => !cochees.has(i));
      if (off.length) poser(copie, "exclusions.desactivees", off);
      else retirer(copie, "exclusions.desactivees");
      continue;
    }
    try {
      if (c.type === "criteres") v = normaliserCriteres(criteresDuFormulaire(f));
      else if (c.type === "liste_choix") v = convertir(c, valeurs(f, c.cle).concat(ajouts(f, c.cle, c.virgules)));
      else if (c.type === "postes") v = postesDuFormulaire(f, c.cle);
      else if (c.type === "lignes") v = convertir(c, lignesDuFormulaire(f, c));
      else if (c.type === "cantons" || c.type === "liste") v = convertir(c, valeurs(f, c.cle));
      else v = convertir(c, f.getAll(c.cle)[0] ?? "");
    } catch (err) {
      if (!(err instanceof ProfilInvalide)) throw err;
      erreurs.push(err.message);
      continue;
    }
    const vide = v === "" || v === null || (Array.isArray(v) && !v.length)
      || (typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length);
    if (c.requis && vide) erreurs.push(`${c.libelle} : obligatoire`);
    else if (vide || (OBJECTIFS_RYTHME.has(c.cle) && v === 0)) retirer(copie, c.cle);
    else poser(copie, c.cle, v);
  }
  if (erreurs.length) throw new ProfilInvalide(erreurs.join(" ; "));
  return copie;
}

/** Les étapes à compléter : celles qui ont un champ obligatoire vide. */
export function etapesACompleter(p) {
  return DEF.etapes.filter((e) => e.champs.some((c) => {
    if (!c.requis) return false;
    const v = valeurChamp(p || {}, c);
    return Array.isArray(v) ? !v.length : typeof v === "object" ? !Object.keys(v).length : !v;
  })).map((e) => e.id);
}
