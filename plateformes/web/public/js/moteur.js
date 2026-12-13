// Le seul passage vers l'IA, comme moteur.Protege dans l'app de bureau : la tâche part masquée (coordonnées
// remplacées par des balises, masque.js), avec la clé de la personne, chez le fournisseur qu'elle a choisi ;
// la réponse revient démasquée, remise en forme selon son schéma, et les jetons sont notés (Consommation).

import { appeler, ErreurIA, fournisseur } from "./ia.js";
import { construire, consigne as consigneConfidentialite } from "./masque.js";

export class MoteurImpossible extends Error {}

const CONSOMMATION_MAX = 500;

/** Le fournisseur choisi et sa clé ; lève MoteurImpossible si rien n'est prêt. */
export function moteurChoisi(donnees) {
  const id = (donnees.ia || {}).fournisseur;
  const k = id && (donnees.cles_ia || {})[id];
  if (!k || !k.cle) throw new MoteurImpossible("Ajoute d'abord une clé d'IA dans Réglages › Clés d'IA.");
  return { id, cle: k.cle, modele: k.modele || "", nom: fournisseur(id).nom };
}

export function pret(donnees) {
  try {
    moteurChoisi(donnees);
    return true;
  } catch {
    return false;
  }
}

/** Une valeur remise à la forme du schéma : champ manquant → sa valeur vide ; élément de liste hors schéma → retiré. */
export function conformer(schema, v) {
  if (!schema) return v;
  const type = Array.isArray(schema.type) ? schema.type.find((t) => t !== "null") : schema.type;
  if (schema.enum) {
    if (schema.enum.includes(v)) return v;
    return schema.enum.includes("") ? "" : undefined;
  }
  switch (type) {
    case "string":
      return typeof v === "string" ? v : typeof v === "number" ? String(v) : "";
    case "integer":
    case "number": {
      const n = typeof v === "number" ? v : Number(String(v ?? "").replace(",", "."));
      if (!Number.isFinite(n)) return schema.minimum ?? 0;
      const k = type === "integer" ? Math.round(n) : n;
      return Math.min(schema.maximum ?? Infinity, Math.max(schema.minimum ?? -Infinity, k));
    }
    case "boolean":
      return v === true || v === "true";
    case "array":
      return (Array.isArray(v) ? v : []).map((x) => conformer(schema.items, x)).filter((x) => x !== undefined);
    case "object": {
      if (!v || typeof v !== "object" || Array.isArray(v)) return undefined;
      const out = {};
      for (const [k, s] of Object.entries(schema.properties || {})) {
        const x = conformer(s, v[k]);
        if (x === undefined) return undefined;
        out[k] = x;
      }
      return out;
    }
    default:
      return v;
  }
}

/** Note les jetons d'un appel dans le coffre (rubrique « consommation »), les plus anciens oubliés au-delà de 500. */
export function noter(donnees, tache, id, r) {
  const liste = donnees.consommation || (donnees.consommation = []);
  liste.push({ le: new Date().toISOString(), tache, fournisseur: id, modele: r.modele, entree: r.entree, sortie: r.sortie });
  if (liste.length > CONSOMMATION_MAX) liste.splice(0, liste.length - CONSOMMATION_MAX);
}

/**
 * Exécute une tâche : { nom, consigne, contexte, message, schema, effort, masquer = true }.
 * Rend { objet, entree, sortie, modele, fournisseur }. `appelFn` se remplace dans les tests.
 * N'écrit rien dans le coffre : l'appelant note la consommation (`noter`) avec ce qu'il enregistre.
 */
export async function executer(donnees, t, appelFn = appeler) {
  const m = moteurChoisi(donnees);
  let { consigne, contexte = "", message } = t;
  let masque = null;
  if (t.masquer !== false) {
    masque = construire((donnees.profil || {}).identite || {}, contexte).copie();
    consigne = masque.masquer(consigne, { contexte: true });
    contexte = masque.masquer(contexte, { contexte: true, neutraliser: true });
    const balises = masque.balisesDans(consigne + "\n" + contexte);
    if (balises.length) consigne += "\n\n" + consigneConfidentialite(balises);
    message = masque.masquer(message, { neutraliser: true });
  }
  let r;
  try {
    r = await appelFn(m.id, m.cle, m.modele, { ...t, consigne, contexte, message });
  } catch (e) {
    if (e instanceof ErreurIA) throw new MoteurImpossible(e.message);
    throw e;
  }
  let objet = masque ? masque.demasquerObjet(r.objet) : r.objet;
  objet = conformer(t.schema, objet);
  if (objet === undefined) throw new MoteurImpossible("La réponse de l'IA n'a pas la forme attendue : réessaie.");
  return { ...r, objet, fournisseur: m.id };
}
