// Les clés d'IA de la personne : une par fournisseur, rangée chiffrée dans le coffre (`cles_ia`), jamais
// envoyée au serveur de Piston. Le navigateur appelle le fournisseur directement (la CSP de .htaccess n'autorise
// que ces adresses) ; le test d'une clé demande la liste des modèles, qui ne coûte rien.

export const FOURNISSEURS = [
  {
    id: "anthropic", nom: "Claude", editeur: "Anthropic", prefixe: "sk-ant-",
    ou: "https://console.anthropic.com/settings/keys",
    test: (cle) => ["https://api.anthropic.com/v1/models?limit=1", {
      headers: {
        "x-api-key": cle,
        "anthropic-version": "2023-06-01",
        // Sans cet en-tête, l'API d'Anthropic refuse les appels faits depuis un navigateur.
        "anthropic-dangerous-direct-browser-access": "true",
      },
    }],
  },
  {
    id: "openai", nom: "ChatGPT", editeur: "OpenAI", prefixe: "sk-",
    ou: "https://platform.openai.com/api-keys",
    test: (cle) => ["https://api.openai.com/v1/models", { headers: { Authorization: `Bearer ${cle}` } }],
  },
  {
    id: "gemini", nom: "Gemini", editeur: "Google", prefixe: "AIza",
    ou: "https://aistudio.google.com/app/apikey",
    test: (cle) => ["https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
      { headers: { "x-goog-api-key": cle } }],
  },
  {
    id: "xai", nom: "Grok", editeur: "xAI", prefixe: "xai-",
    ou: "https://console.x.ai",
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
  if (r.ok) return { etat: "valide", detail: r.status };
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
