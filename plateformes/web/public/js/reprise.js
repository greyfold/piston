// Recharger la page sans redemander le mot de passe, sans jamais écrire la clé du coffre en clair.
//
// À l'ouverture, l'onglet crée une clé AES-GCM NON exportable, rangée dans IndexedDB (le navigateur peut la garder
// mais aucun script ne peut en lire les octets), et chiffre avec elle la clé du coffre, rangée dans sessionStorage
// (propre à l'onglet, effacé à sa fermeture). Au rechargement, les deux ensemble rouvrent le coffre, si :
//   - la reprise n'a pas expiré (30 minutes après la dernière activité, comme la fermeture pour inactivité) ;
//   - la session du serveur est toujours ouverte, pour le même pseudonyme (sinon : mot de passe).
// Se déconnecter, l'inactivité ou une erreur effacent les deux.

const SESSION = "piston-reprise";
const BASE = "piston";
const MAGASIN = "reprise";
const VIE_MAX_MS = 12 * 3600 * 1000;   // une clé d'onglet oubliée est purgée après la durée d'une session

/** Les clés d'onglet dans IndexedDB : { lire(id), ecrire(id, valeur), effacer(id), toutes() }. */
export function depotNavigateur(idb = globalThis.indexedDB) {
  const ouvrir = () => new Promise((ok, ko) => {
    const r = idb.open(BASE, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(MAGASIN);
    r.onsuccess = () => ok(r.result);
    r.onerror = () => ko(r.error);
  });
  const faire = async (mode, fn) => {
    const db = await ouvrir();
    try {
      return await new Promise((ok, ko) => {
        const tx = db.transaction(MAGASIN, mode);
        const req = fn(tx.objectStore(MAGASIN));
        tx.oncomplete = () => ok(req && req.result);
        tx.onerror = () => ko(tx.error);
      });
    } finally {
      db.close();
    }
  };
  return {
    lire: (id) => faire("readonly", (m) => m.get(id)),
    ecrire: (id, v) => faire("readwrite", (m) => m.put(v, id)),
    effacer: (id) => faire("readwrite", (m) => m.delete(id)),
    toutes: async () => {
      const cles = await faire("readonly", (m) => m.getAllKeys());
      const valeurs = await faire("readonly", (m) => m.getAll());
      return (cles || []).map((k, i) => [k, valeurs[i]]);
    },
  };
}

const b64 = (o) => btoa(String.fromCharCode(...o));
const deB64 = (t) => Uint8Array.from(atob(t), (c) => c.charCodeAt(0));

export class Reprise {
  /** `stockage` : sessionStorage ; `depot` : depotNavigateur() ; `maintenant` : horloge (tests). */
  constructor({ stockage = globalThis.sessionStorage, depot = null, dureeMs = 30 * 60 * 1000, maintenant = Date.now } = {}) {
    this.stockage = stockage;
    this.depot = depot || (globalThis.indexedDB ? depotNavigateur() : null);
    this.dureeMs = dureeMs;
    this.maintenant = maintenant;
  }

  get possible() {
    return Boolean(this.stockage && this.depot && globalThis.crypto && crypto.subtle);
  }

  #lireEtat() {
    try {
      return JSON.parse(this.stockage.getItem(SESSION) || "null");
    } catch {
      return null;
    }
  }

  /** Range la clé du coffre de `identifiant`, chiffrée par une clé d'onglet non exportable. */
  async garder(identifiant, cleBrute) {
    if (!this.possible) return false;
    try {
      await this.effacer();
      const cleOnglet = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
      const id = b64(crypto.getRandomValues(new Uint8Array(12))).replace(/[+/=]/g, "");
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const ad = new TextEncoder().encode(`piston-reprise:${identifiant}`);
      const chiffre = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: ad }, cleOnglet, cleBrute));
      await this.depot.ecrire(id, { cle: cleOnglet, cree: this.maintenant() });
      this.stockage.setItem(SESSION, JSON.stringify({ id, identifiant, iv: b64(iv), chiffre: b64(chiffre), jusqua: this.maintenant() + this.dureeMs }));
      await this.#purger(id);
      return true;
    } catch {
      await this.effacer();
      return false;
    }
  }

  /** Repousse l'expiration : appelé à chaque activité, comme la minuterie d'inactivité. */
  prolonger() {
    const e = this.#lireEtat();
    if (!e) return;
    e.jusqua = this.maintenant() + this.dureeMs;
    try {
      this.stockage.setItem(SESSION, JSON.stringify(e));
    } catch {
      // stockage plein ou interdit : la reprise expirera, rien de plus
    }
  }

  /** { identifiant, cleBrute } si une reprise valide existe ; sinon null (et tout est effacé). */
  async lire() {
    if (!this.possible) return null;
    const e = this.#lireEtat();
    if (!e) return null;
    try {
      if (!(e.jusqua > this.maintenant())) throw new Error("expirée");
      const rangee = await this.depot.lire(e.id);
      if (!rangee || !rangee.cle) throw new Error("clé d'onglet absente");
      const ad = new TextEncoder().encode(`piston-reprise:${e.identifiant}`);
      const brute = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: deB64(e.iv), additionalData: ad }, rangee.cle, deB64(e.chiffre)));
      return { identifiant: e.identifiant, cleBrute: brute };
    } catch {
      await this.effacer();
      return null;
    }
  }

  /** Oublie la reprise de cet onglet (clé d'onglet comprise). */
  async effacer() {
    const e = this.#lireEtat();
    try {
      if (this.stockage) this.stockage.removeItem(SESSION);
    } catch {
      // rien à effacer
    }
    if (e && e.id && this.depot) {
      try {
        await this.depot.effacer(e.id);
      } catch {
        // base indisponible : la purge la retirera
      }
    }
  }

  /** Retire les clés d'onglets fermés depuis longtemps. */
  async #purger(garde) {
    try {
      for (const [id, v] of await this.depot.toutes()) {
        if (id !== garde && (!v || !(v.cree > this.maintenant() - VIE_MAX_MS))) await this.depot.effacer(id);
      }
    } catch {
      // sans gravité
    }
  }
}
