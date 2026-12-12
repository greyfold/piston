// Les appels à l'API du serveur (/api/…) : JSON, en-tête X-Piston, cookie de session du même site.

export class ErreurApi extends Error {
  constructor(statut, code, details = {}) {
    super(code);
    this.statut = statut;
    this.code = code;
    this.details = details;
  }
}

/** Rend `appel(methode, chemin, corps?)` ; `fetchFn` se remplace dans les tests. */
export function creerApi(base = "", fetchFn = (...a) => globalThis.fetch(...a)) {
  return async function appel(methode, chemin, corps) {
    const init = { method: methode, headers: { "X-Piston": "1" }, credentials: "same-origin", cache: "no-store" };
    if (corps !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(corps);
    }
    let reponse;
    try {
      reponse = await fetchFn(base + "/api" + chemin, init);
    } catch {
      throw new ErreurApi(0, "reseau");
    }
    const texte = await reponse.text();
    let json = null;
    if (texte) {
      try {
        json = JSON.parse(texte);
      } catch {
        json = null;
      }
    }
    if (!reponse.ok) {
      throw new ErreurApi(reponse.status, (json && json.erreur) || "inconnue", json || {});
    }
    return json;
  };
}
