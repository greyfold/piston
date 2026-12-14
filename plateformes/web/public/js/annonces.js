// Les annonces : recherche sur les sites d'emploi par le relais du serveur, ingestion sans doublon et pré-tri.
// Portage de sources/jobroom.py, sources/jobup.py, fingerprint.py, ingest.py et prefilter.py. Tout tourne dans
// le navigateur : le serveur ne fait que relayer les requêtes publiques des sites (CORS) et ne garde rien ;
// les annonces trouvées sont rangées chiffrées dans le coffre (rubrique « annonces »). Pas de DOM ici.

import DEF from "./definitions.js";
import { lire, normaliserPostes } from "./profil.js";

// Ce que la personne lit pour un statut (db.LIBELLES_STATUT) ; l'ordre est celui du filtre d'Offres.
export const STATUTS = {
  nouvelle: "à trancher", retenue: "oui", B: "peut-être", candidature: "envoyée", entretien: "entretien",
  offre: "offre", refus: "refus", C: "non", expiree: "expirée", doublon: "doublon",
};
export const ECARTEES = ["C", "doublon", "expiree"];
export const ANNONCES_MAX = 2000;       // au-delà, les plus anciennes écartées sont oubliées
const TEXTE_MAX = 30000;
const FENETRE_MIN = 2;                 // jours : comme fenetre_min_jours de settings.yaml
const FENETRE_MAX = 14;
const DETAILS_MAX = 40;                // textes complets lus par recherche (les annonces gardées)

export const aujourdhui = () => new Date().toISOString().slice(0, 10);

// --- Texte ---------------------------------------------------------------------------------------------------

/** Minuscules, sans accents, ponctuation conservée (prefilter.plier). */
export function plier(t) {
  return String(t ?? "").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
}

const BRUIT = /\((?:[mwfhdxa/\s-]+|all genders?|tous genres?)\)|\b\d{1,3}\s?[-–]\s?\d{1,3}\s?%|\b\d{1,3}\s?%|\bm\/w\/d\b|\bh\/f\/x\b|\bf\/h\/d\b|\bh\/f\b|\bw\/m\b/gi;

export function normaliser(t) {
  if (!t) return "";
  return plier(t).replace(BRUIT, " ").replace(/[^a-z0-9]+/g, " ").replace(/\s+/g, " ").trim();
}

/** Empreinte d'une annonce : employeur et intitulé normalisés (fingerprint.empreinte : SHA-1, 12 caractères). */
export async function empreinte(entreprise, titre) {
  const octets = new TextEncoder().encode(normaliser(entreprise) + "|" + normaliser(titre));
  const h = new Uint8Array(await crypto.subtle.digest("SHA-1", octets));
  return [...h].map((x) => x.toString(16).padStart(2, "0")).join("").slice(0, 12);
}

const ENTITES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };
function deEntites(t) {
  return t.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, e) => {
    if (e[0] === "#") {
      const n = e[1] === "x" || e[1] === "X" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return Number.isFinite(n) && n > 0 && n < 0x110000 ? String.fromCodePoint(n) : " ";
    }
    return ENTITES[e.toLowerCase()] ?? m;
  });
}

/** HTML d'une annonce → texte qui garde la structure (sources/base.html_vers_texte). */
export function htmlVersTexte(h) {
  if (!h) return "";
  const sansBalises = (x) => x.replace(/<[^>]+>/g, " ").trim();
  h = h.replace(/<(script|style|head)[\s\S]*?<\/\1>/gi, " ");
  h = h.replace(/<h\d[^>]*>([\s\S]*?)<\/h\d>/gi, (_, x) => `\n\n### ${sansBalises(x)}\n\n`);
  h = h.replace(/<(strong|b)\b[^>]*>\s*([\s\S]*?)\s*<\/\1>/gi, (_, b, x) => (x.trim() ? `**${x}**` : " "));
  h = h.replace(/<br\s*\/?>|<\/li>|<\/div>/gi, "\n").replace(/<\/p>/gi, "\n\n").replace(/<li[^>]*>/gi, "\n- ");
  h = deEntites(h.replace(/<[^>]+>/g, " ")).replace(/ /g, " ").replace(/[ \t]+/g, " ");
  return h.split("\n").map((l) => l.trim()).join("\n").replace(/\n\s*\n+/g, "\n\n").trim();
}

const sansSurlignage = (t) => String(t || "").replace(/<\/?em>/g, "");

const MOTS = {
  de: new Set(["und", "der", "die", "das", "mit", "fur", "wir", "sie", "ihre", "eine", "ein", "unsere", "zur", "auf", "sind", "werden", "bei", "als", "oder", "nicht"]),
  fr: new Set(["et", "le", "la", "les", "des", "pour", "avec", "nous", "vous", "une", "un", "dans", "votre", "notre", "sur", "est", "sont", "du", "au"]),
  en: new Set(["and", "the", "for", "with", "you", "our", "your", "are", "will", "we", "of", "to", "in", "is", "be", "this", "as"]),
};

/** « de », « fr » ou « en » d'après les mots les plus courants ; null si trop court (prefilter.langue). */
export function langue(texte) {
  const mots = plier(texte).match(/[a-z]+/g) || [];
  if (mots.length < 40) return null;
  const n = Object.fromEntries(Object.entries(MOTS).map(([l, s]) => [l, mots.filter((m) => s.has(m)).length]));
  const meilleure = Object.keys(n).reduce((a, b) => (n[b] > n[a] ? b : a));
  return n[meilleure] >= 5 ? meilleure : null;
}

// --- Pré-tri ---------------------------------------------------------------------------------------------------

const FONCTION = new Set(DEF.pretri.mots_fonction);
const VIDES = new Set(DEF.pretri.mots_vides);
const echapper = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

export function postes(profil) {
  return normaliserPostes(lire(profil || {}, "recherche.postes") || []);
}

export function intitules(ps) {
  return ps.flatMap((x) => [x.intitule, ...(x.variantes || [])]);
}

function motsIntitule(t) {
  return [...new Set((plier(t).match(/[a-z0-9]+/g) || []).filter((m) => m.length >= 2 && !VIDES.has(m)))];
}

/** Les mots qui disent le métier dans les intitulés visés (profil.mots_postes). */
export function motsPostes(ps) {
  const out = [];
  for (const t of intitules(ps)) {
    const mots = motsIntitule(t);
    if (!mots.length) continue;
    const distinctifs = mots.filter((m) => !FONCTION.has(m));
    for (const x of distinctifs.length ? distinctifs : [mots.join(" ")]) if (!out.includes(x)) out.push(x);
  }
  return out;
}

/** Le motif « hors-familles » (profil.familles_en_motif). */
export function famillesEnMotif(mots) {
  const simples = mots.filter((m) => !m.includes(" ")).map((m) => m + (m.length >= 4 ? DEF.pretri.flexion : ""));
  const entiers = mots.filter((m) => m.includes(" ")).map((m) => m.split(" ").map((w) => `(?=.*\\b${w}\\b)`).join(""));
  return [...(simples.length ? [`\\b(${simples.join("|")})\\b`] : []), ...entiers].join("|");
}

/** Les règles qui s'appliquent : celles de criteres.yaml, réglées par le profil (profil.appliquer). */
export function reglesEffectives(profil) {
  const p = profil || {};
  const off = new Set(lire(p, "exclusions.desactivees") || []);
  const cantons = lire(p, "recherche.cantons") || [];
  let regles = DEF.pretri.regles.filter((r) => !off.has(r.id)).map((r) => ({ ...r }));
  const canton = regles.find((r) => r.id === "canton");
  if (canton && cantons.length) {
    canton.regex = `^(?!(${cantons.join("|")})$)[A-Z]{2}$`;
    canton.motif = cantons.length === 1 ? `Lieu : hors du canton ${cantons[0]}` : `Lieu : hors des cantons ${cantons.join(", ")}`;
  }
  const mots = lire(p, "exclusions.mots_titre") || [];
  if (mots.length) {
    const i = regles.findIndex((r) => r.passe !== 0);
    regles.splice(i < 0 ? regles.length : i, 0, { id: DEF.pretri.regle_mots, passe: 0, champ: "titre",
      motif: "Métier exclu : intitulé écarté par le profil", regex: `\\b(${mots.map((m) => echapper(plier(m))).join("|")})\\b` });
  }
  regles = regles.map((r) => ({ ...r, re: new RegExp(r.regex, "i"), reSauf: r.sauf ? new RegExp(r.sauf, "i") : null }));
  const m = motsPostes(postes(p));
  return { regles, familles: m.length ? new RegExp(famillesEnMotif(m), "i") : null };
}

function valeurPretri(f, champ) {
  if (champ === "titre_texte") return plier((f.titre || "") + "\n" + (f.texte || ""));
  const v = f[champ];
  if (v === null || v === undefined) return null;
  if (typeof v === "boolean") return v ? "true" : "false";
  return champ === "canton" || champ === "langue" ? String(v) : plier(v);
}

/** La première règle qui écarte l'annonce, ou null si elle reste à trier (prefilter.evaluer). */
export function evaluer(f, { regles, familles }) {
  for (const r of regles) {
    const v = valeurPretri(f, r.champ);
    if (v === null || v === "" || !r.re.test(v)) continue;
    if (r.reSauf) {
      const vs = r.sauf_champ ? valeurPretri(f, r.sauf_champ) : v;
      if (vs && r.reSauf.test(vs)) continue;
    }
    return r;
  }
  if (f.titre && familles && !familles.test(plier(f.titre))) {
    return { id: "hors-familles", passe: 0, motif: "Intitulé hors des postes visés", limite: false };
  }
  return null;
}

/** Applique le pré-tri aux annonces « nouvelle » ; rend celles qu'il écarte. */
export function preTrier(liste, profil, cibles = null) {
  const r = reglesEffectives(profil);
  const ecartees = [];
  for (const f of liste) {
    if (f.statut !== "nouvelle" || (cibles && !cibles.has(f.empreinte))) continue;
    if (f.langue === undefined || f.langue === null) f.langue = f.texte ? langue(f.texte) : null;
    const regle = evaluer(f, r);
    if (!regle) continue;
    Object.assign(f, { statut: "C", passe_ecart: regle.passe, motif: regle.motif, limite: Boolean(regle.limite) });
    noter(f, `pré-tri · C · passe ${regle.passe} · ${regle.motif} (règle ${regle.id})`);
    ecartees.push([f, regle]);
  }
  return ecartees;
}

// --- Sources ---------------------------------------------------------------------------------------------------

export class RouteCassee extends Error {}

const entier = (v) => (Number.isFinite(Number(v)) && v !== null && v !== "" ? Math.trunc(Number(v)) : null);

const JOBROOM = "https://www.job-room.ch/jobadservice/api/jobAdvertisements";
const RELAIS_JOBROOM = new Set(["jobup", "jobs.ch", "jobup.ch", "jobcloud"]);

/** Une annonce de Job-Room (sources/jobroom.convertir) ; null pour une annonce reprise de jobup. */
export function convertirJobRoom(brut, requete = null) {
  const ja = brut.jobAdvertisement || brut;
  const jc = ja.jobContent || {};
  const desc = (jc.jobDescriptions || []).filter((d) => String(d.description || "").trim());
  const d = desc[0] || {};
  const titre = sansSurlignage(d.title).trim();
  const entreprise = String((jc.company || {}).name || "").trim();
  if (!titre || RELAIS_JOBROOM.has(entreprise.toLowerCase())) return null;
  const loc = jc.location || {};
  const emp = jc.employment || {};
  const apply = jc.applyChannel || {};
  return {
    source: "job-room", id_source: String(ja.id), entreprise, titre,
    lieu: [loc.city, loc.cantonCode].filter(Boolean).join(" "), canton: loc.cantonCode || null,
    url: `https://www.job-room.ch/job-detail/${ja.id}`, url_postuler: jc.externalUrl || apply.formUrl || "",
    publiee_le: String(ja.createdTime || "").slice(0, 10), texte: sansSurlignage(d.description).trim(),
    taux_min: entier(emp.workloadPercentageMin), taux_max: entier(emp.workloadPercentageMax),
    permanent: emp.permanent ?? null, requetes: requete ? [requete] : [],
    fin_publication: (ja.publication || {}).endDate || "", detail_charge: false,
  };
}

/** Une annonce de jobup.ch ou jobs.ch (sources/jobup.convertir). */
export function convertirJobup(doc, requete = null, source = "jobup", base = "https://www.jobup.ch") {
  const titre = String(doc.title || "").trim();
  if (!titre) return null;
  const grades = (doc.employment_grades || []).filter(Number.isInteger);
  const lien = (((doc._links || {}).detail_fr || {}).href) || `${base}/fr/emplois/detail/${doc.job_id}/`;
  const locs = doc.locations || [];
  const canton = locs.length ? locs[0].cantonCode || null : null;
  return {
    source, id_source: String(doc.job_id), entreprise: String(doc.company_name || "?").trim(), titre,
    lieu: [doc.place, canton].filter(Boolean).join(" "), canton, url: lien,
    url_postuler: doc.application_url || doc.external_url || "",
    publiee_le: String(doc.initial_publication_date || doc.publication_date || "").slice(0, 10),
    texte: (htmlVersTexte(doc.template_text || "") || doc.preview || "").trim(),
    taux_min: grades.length ? Math.min(...grades) : null, taux_max: grades.length ? Math.max(...grades) : null,
    permanent: null, requetes: requete ? [requete] : [], fin_publication: doc.publication_end_date || "", detail_charge: false,
  };
}

const SITES_JOBUP = [["jobup", "https://www.jobup.ch"], ["jobs-ch", "https://www.jobs.ch"]];
export const SOURCES = [
  { id: "job-room", nom: "Job-Room", nature: "Portail officiel suisse de l'emploi" },
  { id: "jobup", nom: "jobup.ch", nature: "Site d'annonces, Suisse romande" },
  { id: "jobs-ch", nom: "jobs.ch", nature: "Site d'annonces, toute la Suisse" },
];

/** Une requête relayée : `relayer(methode, url, json)` rend l'objet JSON de la réponse. */
async function chercherJobRoom(relayer, mots, cantons, jours, requete) {
  const out = [];
  for (let page = 0; page < 6; page++) {
    const res = await relayer("POST", `${JOBROOM}/_search?page=${page}&size=50`,
      { keywords: [mots], cantonCodes: cantons, onlineSince: jours });
    if (!Array.isArray(res)) throw new RouteCassee("Job-Room : format de réponse inattendu");
    for (const b of res) {
      const a = convertirJobRoom(b, requete);
      if (a) out.push(a);
    }
    if (res.length < 50) break;
  }
  return out;
}

async function chercherJobup(relayer, source, base, mots, lieu, jours, requete) {
  const limite = new Date(Date.now() - jours * 86400000).toISOString().slice(0, 10);
  const out = [];
  for (let page = 1; page <= 5; page++) {
    const q = new URLSearchParams({ query: mots.replace(/"/g, "").replace(/'/g, " "), location: lieu, rows: "20", page: String(page) });
    const res = await relayer("GET", `${base}/api/v1/public/search?${q}`);
    const docs = res && Array.isArray(res.documents) ? res.documents : null;
    if (!docs) throw new RouteCassee(`${source} : format de réponse inattendu`);
    for (const d of docs) {
      const a = convertirJobup(d, requete, source, base);
      if (a && !(a.publiee_le && a.publiee_le < limite)) out.push(a);
    }
    if (docs.length < 20 || page >= (res.num_pages || 1)) break;
  }
  return out;
}

/** Le texte complet d'une annonce (la recherche n'en sert souvent qu'un extrait). */
async function detail(relayer, a) {
  if (a.source === "job-room") {
    const c = convertirJobRoom({ jobAdvertisement: await relayer("GET", `${JOBROOM}/${encodeURIComponent(a.id_source)}`) });
    if (c && c.texte.length > a.texte.length) a.texte = c.texte;
  } else {
    const base = Object.fromEntries(SITES_JOBUP)[a.source];
    if (!base) return a;
    const c = convertirJobup(await relayer("GET", `${base}/api/v1/public/search/job/${encodeURIComponent(a.id_source)}`), null, a.source, base);
    if (c) {
      if (c.texte.length > a.texte.length) a.texte = c.texte;
      a.canton = c.canton || a.canton;
      a.lieu = c.lieu || a.lieu;
      a.url_postuler = c.url_postuler || a.url_postuler;
    }
  }
  a.detail_charge = true;
  return a;
}

/** Une même annonce trouvée par plusieurs requêtes n'en fait qu'une (ingest.regrouper). */
export function regrouper(annonces) {
  const vues = new Map();
  for (const a of annonces) {
    const k = `${a.source}:${a.id_source}`;
    if (vues.has(k)) {
      const x = vues.get(k);
      for (const q of a.requetes) if (!x.requetes.includes(q)) x.requetes.push(q);
    } else {
      vues.set(k, a);
    }
  }
  return [...vues.values()];
}

// --- Ingestion -------------------------------------------------------------------------------------------------

export function noter(f, texte) {
  (f.journal ||= []).push({ le: new Date().toISOString(), texte });
  if (f.journal.length > 30) f.journal.splice(0, f.journal.length - 30);
}

const tronque = (t) => String(t || "").slice(0, TEXTE_MAX);

/** Range les annonces dans `liste` (modifiée) : une annonce vue ne revient jamais (ingest.ingerer). */
export async function ingerer(liste, annonces) {
  const bilan = { nouvelles: [], revues: [], enrichies: [], reapparues: [] };
  const parEmp = new Map(liste.map((f) => [f.empreinte, f]));
  const parId = new Map();
  for (const f of liste) for (const k of f.ids_source || []) parId.set(k, f.empreinte);
  for (const b of annonces) {
    const entreprise = String(b.entreprise || "?").trim();
    const titre = String(b.titre || "").trim();
    if (!titre) continue;
    const source = String(b.source || "?").trim();
    const ks = b.id_source ? `${source}:${b.id_source}` : null;
    let emp = (ks && parId.get(ks)) || await empreinte(entreprise, titre);
    let f = parEmp.get(emp);
    if (f && f.statut === "doublon" && f.principal && parEmp.has(f.principal)) {
      emp = f.principal;
      f = parEmp.get(emp);
    }
    if (!f) {
      f = {
        empreinte: emp, entreprise, titre, lieu: b.lieu || "", canton: b.canton || null, url: b.url || "",
        url_postuler: b.url_postuler || "", sources: [], ids_source: [], requetes: [], publiee_le: b.publiee_le || "",
        vue_le: aujourdhui(), revue_le: aujourdhui(), occurrences: 0, statut: "nouvelle", texte: tronque(b.texte),
        texte_origine: b.texte ? (b.detail_charge ? "plateforme" : "extrait") : null,
        taux_min: b.taux_min ?? null, taux_max: b.taux_max ?? null, permanent: b.permanent ?? null, langue: null,
      };
      liste.push(f);
      parEmp.set(emp, f);
      bilan.nouvelles.push(emp);
      noter(f, `vue · source ${source}`);
    } else {
      f.revue_le = aujourdhui();
      bilan.revues.push(emp);
      if (f.statut === "expiree") {
        f.statut = "nouvelle";
        bilan.reapparues.push(emp);
        noter(f, `réapparue · source ${source}`);
      }
    }
    f.occurrences = (f.occurrences || 0) + 1;
    if (!f.sources.includes(source)) f.sources.push(source);
    if (ks && !f.ids_source.includes(ks)) {
      f.ids_source.push(ks);
      parId.set(ks, emp);
    }
    for (const q of b.requetes || []) if (!f.requetes.includes(q)) f.requetes.push(q);
    const fin = String(b.fin_publication || "").slice(0, 10);
    if (/^\d{4}-\d{2}-\d{2}$/.test(fin) && (!f.fin_publication || fin > f.fin_publication)) f.fin_publication = fin;
    for (const champ of ["lieu", "url", "publiee_le", "canton", "url_postuler", "taux_min", "taux_max", "permanent"]) {
      if ((f[champ] === null || f[champ] === undefined || f[champ] === "") && b[champ] !== null && b[champ] !== undefined && b[champ] !== "") {
        f[champ] = b[champ];
        if (!bilan.enrichies.includes(emp) && !bilan.nouvelles.includes(emp)) bilan.enrichies.push(emp);
      }
    }
    const ancien = f.texte || "";
    const neuf = tronque(b.texte);
    const original = b.detail_charge && neuf && f.texte_origine !== "plateforme";
    if (original || neuf.length > Math.max(ancien.length * 2, ancien.length + 500)) {
      f.texte = neuf;
      f.texte_origine = b.detail_charge ? "plateforme" : "extrait";
      f.langue = null;
      if (!bilan.enrichies.includes(emp) && !bilan.nouvelles.includes(emp)) bilan.enrichies.push(emp);
    }
  }
  return bilan;
}

/** La fenêtre de recherche, en jours : depuis la dernière recherche, entre 2 et 14. */
export function fenetre(derniere) {
  if (!derniere) return FENETRE_MAX;
  const jours = Math.ceil((Date.now() - new Date(derniere).getTime()) / 86400000) + 1;
  return Math.min(FENETRE_MAX, Math.max(FENETRE_MIN, jours));
}

/** Oublie les plus anciennes annonces écartées au-delà de ANNONCES_MAX ; le texte d'une écartée n'est pas gardé. */
export function alleger(liste) {
  for (const f of liste) if ((f.statut === "C" || f.statut === "doublon" || f.statut === "expiree") && f.texte && !f.limite) f.texte = "";
  if (liste.length <= ANNONCES_MAX) return liste;
  const oubliables = liste.filter((f) => f.statut === "C" || f.statut === "expiree" || f.statut === "doublon")
    .sort((a, b) => String(a.revue_le).localeCompare(String(b.revue_le)));
  const trop = new Set(oubliables.slice(0, liste.length - ANNONCES_MAX).map((f) => f.empreinte));
  return liste.filter((f) => !trop.has(f.empreinte));
}

/** Les annonces dont la publication est finie passent « expirée » (sauf celles déjà traitées). */
export function expirer(liste) {
  const j = aujourdhui();
  for (const f of liste) {
    if (f.statut === "nouvelle" && f.fin_publication && f.fin_publication < j) {
      f.statut = "expiree";
      noter(f, "expirée · fin de publication passée");
    }
  }
}

/**
 * Une recherche complète (modifie `donnees`) : chaque intitulé visé sur chaque source, regroupement, texte
 * complet des annonces retenues, ingestion, pré-tri. `relayer(methode, url, json)` passe par /api/relais.
 * `progres(texte)` dit où on en est. Rend { trouvees, nouvelles, ecartees, a_trier, erreurs }.
 */
export async function rechercher(donnees, relayer, progres = () => {}) {
  const p = donnees.profil || {};
  const ps = postes(p);
  const cantons = lire(p, "recherche.cantons") || [];
  if (!ps.length || !cantons.length) throw new RouteCassee("remplis d'abord les postes et les cantons de « Ma recherche »");
  const recherche = (donnees.recherche ||= {});
  const actives = new Set(recherche.sources_actives || SOURCES.map((s) => s.id));
  const jours = fenetre(recherche.derniere);
  const nomsCantons = Object.fromEntries(DEF.cantons);
  const lieux = cantons.map((c) => nomsCantons[c]).filter(Boolean);
  const entreprises = lire(p, "recherche.entreprises") || [];
  const requetes = [...intitules(ps), ...entreprises];
  const trouvees = [];
  const erreurs = [];
  let n = 0;
  const total = requetes.length;
  for (const mots of requetes) {
    progres(`Recherche ${++n} sur ${total} : « ${mots} »`);
    if (actives.has("job-room")) {
      try {
        trouvees.push(...await chercherJobRoom(relayer, mots, cantons, jours, mots));
      } catch (e) {
        erreurs.push(`Job-Room : ${e.message}`);
      }
    }
    for (const [source, base] of SITES_JOBUP) {
      if (!actives.has(source)) continue;
      for (const lieu of lieux) {
        try {
          trouvees.push(...await chercherJobup(relayer, source, base, mots, lieu, jours, mots));
        } catch (e) {
          erreurs.push(`${source} : ${e.message}`);
        }
      }
    }
  }
  const groupees = regrouper(trouvees);
  const liste = donnees.annonces || [];
  // Les nouvelles qui passent le pré-tri : leur texte complet est lu avant l'ingestion.
  const connues = new Set(liste.flatMap((f) => f.ids_source || []));
  const r = reglesEffectives(p);
  const aLire = groupees.filter((a) => !connues.has(`${a.source}:${a.id_source}`) && !evaluer({ ...a, langue: null }, r)).slice(0, DETAILS_MAX);
  let k = 0;
  for (const a of aLire) {
    progres(`Lecture des annonces : ${++k} sur ${aLire.length}`);
    try {
      await detail(relayer, a);
    } catch {
      // l'extrait de la recherche reste
    }
  }
  progres("Pré-tri…");
  const bilan = await ingerer(liste, groupees);
  const ecartees = preTrier(liste, p, new Set(bilan.nouvelles.concat(bilan.reapparues)));
  expirer(liste);
  donnees.annonces = alleger(liste);
  recherche.derniere = new Date().toISOString();
  const resultat = {
    trouvees: groupees.length, nouvelles: bilan.nouvelles.length, ecartees: ecartees.length,
    a_trier: donnees.annonces.filter((f) => f.statut === "nouvelle").length, erreurs: [...new Set(erreurs)].slice(0, 5),
  };
  recherche.bilan = { ...resultat, le: recherche.derniere };
  return resultat;
}

// --- Décisions de la personne (actions.py) ---------------------------------------------------------------------

// Les types d'action d'actions.py : oui, peut-être, non, candidature envoyée, remise à trancher.
export const DECISIONS = {
  go: { statut: "retenue", texte: "Oui" },
  attendre: { statut: "B", texte: "Peut-être" },
  pasgo: { statut: "C", texte: "Non" },
  candidature: { statut: "candidature", texte: "Candidature envoyée" },
  entretien: { statut: "entretien", texte: "Entretien" },
  offre: { statut: "offre", texte: "Offre reçue" },
  refus: { statut: "refus", texte: "Refus" },
  remettre: { statut: "nouvelle", texte: "Remise à trancher" },
};

/** Une décision de la personne : `raisons` (balises de criteres.yaml) et `note` facultatives. */
export function decider(liste, emp, type, { raisons = [], note = "" } = {}) {
  const f = liste.find((x) => x.empreinte === emp);
  const d = DECISIONS[type];
  if (!f || !d) throw new RouteCassee("annonce ou décision inconnue");
  note = String(note || "").replace(/\s+/g, " ").trim().slice(0, 500);
  f.statut = d.statut;
  if (["go", "attendre", "pasgo"].includes(type)) f.decision_le = new Date().toISOString();
  if (type === "pasgo") Object.assign(f, { motif: "Écartée par toi", passe_ecart: null, limite: false });
  if (type === "candidature") f.postulee_le = aujourdhui();
  if (type === "remettre") Object.assign(f, { motif: null, passe_ecart: null, limite: false });
  if (raisons.length) f.raison_decision = raisons.slice(0, 20);
  if (note) f.raison_note = note;
  noter(f, `décision · ${d.texte}${raisons.length ? ` · ${raisons.join(", ")}` : ""}${note ? ` · ${note}` : ""}`);
  return f;
}

/** Une annonce ajoutée à la main : son texte collé (ajout.py), avec son lien s'il y en a un. */
export async function ajouterALaMain(liste, { entreprise, titre, texte, url = "", lieu = "" }) {
  entreprise = String(entreprise || "").trim();
  titre = String(titre || "").trim();
  if (!titre || !entreprise) throw new RouteCassee("il faut au moins l'intitulé et l'employeur");
  if (url && !/^https:\/\/[^\s]+$/i.test(url)) throw new RouteCassee("le lien doit commencer par https://");
  const b = { source: "ajout", id_source: "", entreprise, titre, texte: String(texte || "").trim(), url, lieu, detail_charge: true, requetes: [] };
  const bilan = await ingerer(liste, [b]);
  const emp = bilan.nouvelles[0] || bilan.revues[0];
  const f = liste.find((x) => x.empreinte === emp);
  if (bilan.nouvelles.length) noter(f, "ajoutée à la main");
  return f;
}
