// Les clés d'IA de la personne : une par fournisseur, rangée chiffrée dans le coffre (`cles_ia`), jamais
// envoyée au serveur de Piston. Le navigateur appelle le fournisseur directement (la CSP de .htaccess n'autorise
// que ces adresses) ; le test d'une clé demande la liste des modèles, qui ne coûte rien.

function entetesAnthropic(cle) {
  return {
    "x-api-key": cle,
    "anthropic-version": "2023-06-01",
    // Sans cet en-tête, l'API d'Anthropic refuse les appels faits depuis un navigateur.
    "anthropic-dangerous-direct-browser-access": "true",
  };
}

export const FOURNISSEURS = [
  {
    id: "anthropic", nom: "Claude", editeur: "Anthropic", prefixe: "sk-ant-",
    ou: "https://console.anthropic.com/settings/keys",
    facturation: "https://console.anthropic.com/settings/billing",
    abonnement: "Claude Pro ou Max", econome: "un modèle Sonnet ou Haiku",
    test: (cle) => ["https://api.anthropic.com/v1/models?limit=100", { headers: entetesAnthropic(cle) }],
  },
  {
    id: "openai", nom: "ChatGPT", editeur: "OpenAI", prefixe: "sk-",
    ou: "https://platform.openai.com/api-keys",
    facturation: "https://platform.openai.com/settings/organization/billing/overview",
    abonnement: "ChatGPT Plus ou Pro", econome: "un modèle « mini »",
    test: (cle) => ["https://api.openai.com/v1/models", { headers: { Authorization: `Bearer ${cle}` } }],
  },
  {
    id: "gemini", nom: "Gemini", editeur: "Google", prefixe: "AIza",
    ou: "https://aistudio.google.com/app/apikey",
    facturation: "https://aistudio.google.com/usage",
    abonnement: "Google AI Pro", econome: "un modèle « Flash »",
    gratuit: true,
    test: (cle) => ["https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
      { headers: { "x-goog-api-key": cle } }],
  },
  {
    id: "xai", nom: "Grok", editeur: "xAI", prefixe: "xai-",
    ou: "https://console.x.ai",
    facturation: "https://console.x.ai",
    abonnement: "SuperGrok ou X Premium", econome: "un modèle « mini » ou « fast »",
    test: (cle) => ["https://api.x.ai/v1/models", { headers: { Authorization: `Bearer ${cle}` } }],
  },
];

export function fournisseur(id) {
  return FOURNISSEURS.find((f) => f.id === id) || null;
}

/** Une clé collée, nettoyée : sans espaces ni retours à la ligne ; "" si elle n'a pas l'air d'une clé. */
export function nettoyerCle(brut) {
  const cle = String(brut ?? "").replace(/\s+/g, "");
  return /^[A-Za-z0-9_\-.]{20,300}$/.test(cle) ? cle : "";
}

/** Ce qu'on montre d'une clé : son début reconnaissable et ses quatre derniers caractères. */
export function masquerCle(cle) {
  const c = String(cle ?? "");
  if (c.length < 12) return "••••";
  const debut = c.startsWith("sk-ant-") ? 7 : c.startsWith("xai-") || c.startsWith("AIza") ? 4 : 3;
  return `${c.slice(0, debut)}…${c.slice(-4)}`;
}

/** Le préfixe attendu manque : sans doute la clé d'un autre fournisseur (on le dit, sans refuser). */
export function prefixeDouteux(id, cle) {
  const f = fournisseur(id);
  if (!f || cle.startsWith(f.prefixe)) return null;
  const autre = FOURNISSEURS.find((x) => x.id !== id && x.prefixe !== "sk-" && cle.startsWith(x.prefixe));
  return autre ? autre.nom : "";
}

/**
 * Teste une clé auprès de son fournisseur. Rend { etat, detail } :
 *   "valide"   la clé est acceptée ;
 *   "limitee"  acceptée, mais le fournisseur limite les appels (quota, crédit) ;
 *   "refusee"  la clé est inconnue, révoquée ou sans droits ;
 *   "injoignable" le fournisseur n'a pas répondu (réseau, blocage du navigateur).
 */
export async function testerCle(id, cle, fetchFn = globalThis.fetch.bind(globalThis), delaiMs = 15000) {
  const f = fournisseur(id);
  if (!f) throw new Error("fournisseur inconnu");
  const [adresse, options] = f.test(cle);
  const arret = new AbortController();
  const minuterie = setTimeout(() => arret.abort(), delaiMs);
  let r;
  try {
    r = await fetchFn(adresse, {
      ...options, method: "GET", signal: arret.signal, credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer",
    });
  } catch {
    return { etat: "injoignable", detail: 0 };
  } finally {
    clearTimeout(minuterie);
  }
  if (r.ok) {
    let modeles = [];
    try {
      modeles = modelesDeLaListe(id, await r.json());
    } catch {
      modeles = [];
    }
    return { etat: "valide", detail: r.status, modeles, modele: choisirModele(id, modeles) };
  }
  if (r.status === 429 || r.status === 402) return { etat: "limitee", detail: r.status };
  // Google répond 400 (« API key not valid ») pour une clé fausse.
  if (r.status === 401 || r.status === 403 || (id === "gemini" && r.status === 400)) return { etat: "refusee", detail: r.status };
  return { etat: "injoignable", detail: r.status };
}

export const ETATS = {
  valide: { puce: "B", texte: "valide" },
  limitee: { puce: "nouvelle", texte: "quota atteint" },
  refusee: { puce: "retard", texte: "refusée" },
  injoignable: { puce: "nouvelle", texte: "non vérifiée" },
};

// --- Modèles ----------------------------------------------------------------------------------------------
// La liste vient du fournisseur, au test de la clé : rien n'est figé ici qui vieillirait avec ses sorties.

// Un modèle à écarter : un de ses segments (séparés par « - ») le dit, ou il porte une date (version figée).
const SEGMENTS_EXCLUS = new Set(["mini", "nano", "audio", "realtime", "image", "imagine", "vision", "search", "transcribe",
  "tts", "embed", "embedding", "moderation", "instruct", "codex", "live", "lite", "learnlm", "gemma", "aqa"]);
const exclu = (x) => x.split("-").some((s) => SEGMENTS_EXCLUS.has(s)) || /-\d{4}-\d{2}-\d{2}$|-\d{8}$/.test(x);

/** Les modèles de conversation que la réponse de /models nomme, les plus récents d'abord. */
export function modelesDeLaListe(id, json) {
  let ids = [];
  if (id === "gemini") {
    ids = (json.models || []).filter((m) => (m.supportedGenerationMethods || []).includes("generateContent"))
      .map((m) => String(m.name || "").replace(/^models\//, ""));
  } else {
    ids = (json.data || []).map((m) => String(m.id || ""));
  }
  ids = ids.filter((x) => /^[\w.\-]{3,80}$/.test(x));
  const garde = {
    anthropic: (x) => x.startsWith("claude-"),
    openai: (x) => /^(gpt-\d|o\d)/.test(x) && !exclu(x),
    gemini: (x) => x.startsWith("gemini-") && !exclu(x),
    xai: (x) => x.startsWith("grok-") && !exclu(x),
  }[id] || (() => true);
  const vus = [...new Set(ids.filter(garde))];
  if (id !== "anthropic") vus.sort((a, b) => version(b) - version(a) || a.localeCompare(b));
  return vus.slice(0, 40);
}

function version(x) {
  const m = x.match(/(\d+(?:[.\-]\d+)?)/);
  return m ? Number(m[1].replace("-", ".")) : 0;
}

/** Le modèle pris par défaut : le plus capable de la liste. */
export function choisirModele(id, modeles) {
  if (!modeles.length) return "";
  const par = {
    anthropic: [/^claude-opus-5-5$/, /^claude-opus/, /^claude-sonnet/],
    openai: [/^gpt-\d+(\.\d+)?$/, /^gpt-\d/, /^o\d/],
    gemini: [/^gemini-[\d.]+-pro$/, /pro/, /flash/],
    xai: [/^grok-\d+(\.\d+)?$/, /^grok-\d/],
  }[id] || [];
  for (const motif of par) {
    const x = modeles.find((m) => motif.test(m));
    if (x) return x;
  }
  return modeles[0];
}

// --- Appel ------------------------------------------------------------------------------------------------

export class ErreurIA extends Error {
  constructor(code, message, statut = 0) {
    super(message);
    this.code = code;     // cle, credit, quota, modele, refus, reseau, format, fournisseur
    this.statut = statut;
  }
}

/** Le premier objet JSON d'un texte : tel quel, dans un bloc ``` ou entre accolades (moteur/fournisseurs.json_dans). */
export function jsonDans(texte) {
  texte = String(texte || "").trim();
  const m = texte.match(/```(?:json)?\s*([\s\S]*?)```/);
  const essais = (m ? [m[1]] : []).concat([texte, texte.slice(texte.indexOf("{"), texte.lastIndexOf("}") + 1)]);
  for (const e of essais) {
    try {
      return JSON.parse(e);
    } catch {
      // essai suivant
    }
  }
  return null;
}

/** Le schéma sans ce que Gemini ne lit pas. */
function pourGemini(s) {
  if (Array.isArray(s)) return s.map(pourGemini);
  if (!s || typeof s !== "object") return s;
  const out = {};
  for (const [k, v] of Object.entries(s)) if (k !== "additionalProperties") out[k] = pourGemini(v);
  return out;
}

const CONSIGNE_JSON = "\n\nRéponds uniquement par un objet JSON conforme au schéma demandé, sans texte autour.";

function requete(id, cle, modele, t, avecSchema) {
  const schema = t.schema;
  if (id === "anthropic") {
    const system = [{ type: "text", text: t.consigne }];
    if (t.contexte) system.push({ type: "text", text: t.contexte, cache_control: { type: "ephemeral" } });
    const corps = { model: modele, max_tokens: t.max || 32000, system, messages: [{ role: "user", content: t.message }] };
    // Le second essai, après un refus de la forme (400), n'envoie que l'essentiel : un modèle plus ancien
    // ignore le schéma, l'effort et le repli côté serveur, et les refuse.
    if (avecSchema) {
      corps.output_config = { effort: t.effort || "high", format: { type: "json_schema", schema } };
      if (/^claude-(opus-5|sonnet-5-5|fable)/.test(modele)) corps.fallbacks = "default";
    } else {
      system[0].text += CONSIGNE_JSON;
      corps.max_tokens = Math.min(corps.max_tokens, 8192);
    }
    const entetes = { ...entetesAnthropic(cle), "content-type": "application/json" };
    if (corps.fallbacks) entetes["anthropic-beta"] = "server-side-fallback-2026-07-01";
    return ["https://api.anthropic.com/v1/messages", entetes, corps];
  }
  if (id === "gemini") {
    const corps = {
      systemInstruction: { parts: [{ text: t.consigne + (t.contexte ? "\n\n" + t.contexte : "") + (avecSchema ? "" : CONSIGNE_JSON) }] },
      contents: [{ role: "user", parts: [{ text: t.message }] }],
      generationConfig: { responseMimeType: "application/json" },
    };
    if (avecSchema) corps.generationConfig.responseJsonSchema = pourGemini(schema);
    return [`https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(modele)}:generateContent`,
      { "x-goog-api-key": cle, "content-type": "application/json" }, corps];
  }
  const base = id === "openai" ? "https://api.openai.com/v1" : "https://api.x.ai/v1";
  const corps = {
    model: modele,
    messages: [
      { role: "system", content: t.consigne + (t.contexte ? "\n\n" + t.contexte : "") + (avecSchema ? "" : CONSIGNE_JSON) },
      { role: "user", content: t.message },
    ],
  };
  corps.response_format = avecSchema
    ? { type: "json_schema", json_schema: { name: "reponse", strict: true, schema } }
    : { type: "json_object" };
  return [`${base}/chat/completions`, { Authorization: `Bearer ${cle}`, "content-type": "application/json" }, corps];
}

function lireReponse(id, json) {
  if (id === "anthropic") {
    if (json.stop_reason === "refusal") throw new ErreurIA("refus", "L'IA a refusé cette tâche.");
    const texte = (json.content || []).filter((b) => b.type === "text").map((b) => b.text).join("");
    const u = json.usage || {};
    return { texte, entree: (u.input_tokens || 0) + (u.cache_read_input_tokens || 0) + (u.cache_creation_input_tokens || 0),
      sortie: u.output_tokens || 0, modele: json.model, coupe: json.stop_reason === "max_tokens" };
  }
  if (id === "gemini") {
    const c = (json.candidates || [])[0] || {};
    if (!c.content && (c.finishReason === "SAFETY" || (json.promptFeedback || {}).blockReason)) {
      throw new ErreurIA("refus", "L'IA a refusé cette tâche.");
    }
    const texte = ((c.content || {}).parts || []).filter((p) => !p.thought).map((p) => p.text || "").join("");
    const u = json.usageMetadata || {};
    return { texte, entree: u.promptTokenCount || 0, sortie: (u.candidatesTokenCount || 0) + (u.thoughtsTokenCount || 0),
      modele: json.modelVersion, coupe: c.finishReason === "MAX_TOKENS" };
  }
  const c = (json.choices || [])[0] || {};
  const m = c.message || {};
  if (m.refusal) throw new ErreurIA("refus", "L'IA a refusé cette tâche.");
  const u = json.usage || {};
  return { texte: m.content || "", entree: u.prompt_tokens || 0, sortie: u.completion_tokens || 0, modele: json.model,
    coupe: c.finish_reason === "length" };
}

/** Le message d'erreur du fournisseur (tous rendent { error: { message } }), court et sans la clé. */
async function messageFournisseur(r, cle) {
  let m = "";
  try {
    const j = await r.json();
    m = String((j && j.error && (j.error.message || j.error)) || (Array.isArray(j) && j[0] && j[0].error && j[0].error.message) || "");
  } catch {
    // corps illisible : pas de détail
  }
  if (cle) m = m.split(cle).join("…");
  return m.replace(/\s+/g, " ").trim().slice(0, 300);
}

/** Crédit épuisé : Anthropic répond 400, OpenAI et xAI 429 ou 403 avec ces mots. */
const SANS_CREDIT = /credit balance|insufficient[_ ]quota|billing|exceeded your current quota|spending limit|credits/i;

/**
 * Une tâche confiée au fournisseur `id`, avec la clé de la personne. `t` : { consigne, contexte, message,
 * schema (JSON Schema strict), effort, max }. Rend { objet, entree, sortie, modele }.
 * Si le fournisseur refuse le schéma (400), la tâche repart une fois sans lui, la forme dite dans la consigne.
 */
export async function appeler(id, cle, modele, t, fetchFn = globalThis.fetch.bind(globalThis), delaiMs = 600000) {
  if (!fournisseur(id)) throw new ErreurIA("cle", "Fournisseur d'IA inconnu.");
  if (!modele) throw new ErreurIA("cle", "Aucun modèle choisi : teste ta clé dans Réglages › Clés d'IA.");
  let dernier = "";
  for (const avecSchema of [true, false]) {
    const [adresse, entetes, corps] = requete(id, cle, modele, t, avecSchema);
    const arret = new AbortController();
    const minuterie = setTimeout(() => arret.abort(), delaiMs);
    let r;
    try {
      r = await fetchFn(adresse, {
        method: "POST", headers: entetes, body: JSON.stringify(corps), signal: arret.signal,
        credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer",
      });
    } catch {
      throw new ErreurIA("reseau", `${fournisseur(id).editeur} n'a pas répondu. Vérifie ta connexion, puis réessaie.`);
    } finally {
      clearTimeout(minuterie);
    }
    const editeur = fournisseur(id).editeur;
    if (!r.ok) {
      const detail = await messageFournisseur(r, cle);
      if (SANS_CREDIT.test(detail)) {
        throw new ErreurIA("credit", `Ton compte ${editeur} n'a pas de crédit d'API : ajoutes-en sur son site (facturation), puis réessaie. Un abonnement comme Claude Pro ou ChatGPT Plus ne le comprend pas.`, r.status);
      }
      if (r.status === 400 && avecSchema) {
        dernier = detail;
        continue;
      }
      if (r.status === 401 || r.status === 403 || (id === "gemini" && r.status === 400 && /api key/i.test(detail))) {
        throw new ErreurIA("cle", `${editeur} refuse ta clé : remplace-la dans Réglages › Clés d'IA.`, r.status);
      }
      if (r.status === 429 || r.status === 402 || r.status === 529 || r.status === 503) {
        throw new ErreurIA("quota", `${editeur} limite les appels (quota ou surcharge) : réessaie dans quelques minutes.`, r.status);
      }
      if (r.status === 404 || /model/i.test(detail) && /not.?found|does not exist|invalid/i.test(detail)) {
        throw new ErreurIA("modele", `${editeur} ne connaît pas le modèle « ${modele} » pour ta clé : choisis-en un autre dans Réglages › Clés d'IA.`, r.status);
      }
      throw new ErreurIA("fournisseur", `${editeur} a répondu par une erreur (${r.status})${detail ? ` : « ${detail} »` : ""}.`, r.status);
    }
    const lu = lireReponse(id, await r.json());
    const objet = jsonDans(lu.texte);
    if (!objet || typeof objet !== "object") {
      throw new ErreurIA("format", lu.coupe ? "La réponse de l'IA a été coupée avant la fin : réessaie." : "La réponse de l'IA n'a pas la forme attendue : réessaie.");
    }
    return { objet, entree: lu.entree, sortie: lu.sortie, modele: lu.modele || modele };
  }
  throw new ErreurIA("fournisseur", `${fournisseur(id).editeur} refuse la forme de la demande${dernier ? ` : « ${dernier} »` : ""}.`, 400);
}
