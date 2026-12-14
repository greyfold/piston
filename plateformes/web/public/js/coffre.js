// Le coffre d'une personne : ouvert dans le navigateur, gardé en mémoire seulement, synchronisé chiffré.
//
// Le serveur ne reçoit jamais ni le mot de passe, ni la clé de récupération, ni la clé du coffre, ni son
// contenu en clair. Fermer l'onglet (ou se déconnecter, ou rester inactif) oublie la clé du coffre ; un
// rechargement la retrouve, chiffrée par une clé d'onglet non exportable (reprise.js).

import {
  aleatoire, chiffrerCoffre, dechiffrerCoffre, deriverCles, deriverDepuisMotDePasse, envelopper,
  formaterCleRecuperation, importerCleCoffre, lireCleRecuperation, nouvelleDerivation, ouvrirEnveloppe,
  verifierMotDePasse,
} from "./crypto.js";
import { ErreurApi } from "./api.js";

const CTX_MDP = "cle-mdp";
const CTX_RECUP = "cle-recup";

export function normaliserIdentifiant(identifiant) {
  return String(identifiant || "").trim().toLowerCase();
}

export function coffreVide() {
  return { format: 1, profil: {}, cles_ia: {}, annonces: [], cree_le: new Date().toISOString() };
}

/**
 * Écritures concurrentes (deux appareils) : fusion à trois voies, rubrique par rubrique. Une rubrique
 * changée ici depuis la dernière version connue (`base`) l'emporte ; les autres prennent la version du
 * serveur, pour ne pas effacer ce que l'autre appareil vient d'écrire.
 */
export function fusionnerParDefaut(distant, local, base = null) {
  if (!base) return { ...distant, ...local };
  const out = { ...distant };
  for (const k of new Set([...Object.keys(local), ...Object.keys(base)])) {
    if (JSON.stringify(local[k]) === JSON.stringify(base[k])) continue;
    if (k in local) out[k] = local[k];
    else delete out[k];
  }
  return out;
}

const copie = (o) => (o == null ? o : JSON.parse(JSON.stringify(o)));

export class Session {
  constructor(api) {
    this.api = api;
    this.identifiant = null;
    this.cleBrute = null;
    this.cle = null;
    this.version = 0;
    this.donnees = null;
    this.base = null;
  }

  get ouverte() {
    return this.cle !== null;
  }

  // --- Entrer ----------------------------------------------------------------------------------

  /** Crée le compte et son coffre ; rend la clé de récupération, à montrer une seule fois. */
  static async creer(api, identifiant, motDePasse) {
    identifiant = normaliserIdentifiant(identifiant);
    verifierMotDePasse(motDePasse);
    const derivation = nouvelleDerivation();
    const mdp = await deriverDepuisMotDePasse(motDePasse, derivation);
    const recup = aleatoire(32);
    const r = await deriverCles(recup);
    const brute = aleatoire(32);
    await api("POST", "/comptes", {
      identifiant,
      derivation,
      acces: mdp.acces,
      acces_recup: r.acces,
      cle_mdp: await envelopper(mdp.enveloppe, brute, CTX_MDP),
      cle_recup: await envelopper(r.enveloppe, brute, CTX_RECUP),
    });
    const s = new Session(api);
    await s.#ouvrir(identifiant, brute);
    s.version = 0;
    s.donnees = coffreVide();
    await s.enregistrer();
    return { session: s, cleRecuperation: formaterCleRecuperation(recup) };
  }

  static async connecter(api, identifiant, motDePasse) {
    identifiant = normaliserIdentifiant(identifiant);
    const { derivation } = await api("POST", "/derivation", { identifiant });
    const mdp = await deriverDepuisMotDePasse(motDePasse, derivation);
    const rep = await api("POST", "/session", { identifiant, acces: mdp.acces });
    const s = new Session(api);
    await s.#ouvrir(identifiant, await ouvrirEnveloppe(mdp.enveloppe, rep.cle_mdp, CTX_MDP));
    await s.charger();
    return s;
  }

  /** Mot de passe oublié : la clé de récupération ouvre le coffre, qui reçoit un nouveau mot de passe. */
  static async recuperer(api, identifiant, saisieCle, nouveauMotDePasse) {
    identifiant = normaliserIdentifiant(identifiant);
    verifierMotDePasse(nouveauMotDePasse);
    const r = await deriverCles(lireCleRecuperation(saisieCle));
    const rep = await api("POST", "/session/recuperation", { identifiant, acces_recup: r.acces });
    const brute = await ouvrirEnveloppe(r.enveloppe, rep.cle_recup, CTX_RECUP);
    const derivation = nouvelleDerivation();
    const mdp = await deriverDepuisMotDePasse(nouveauMotDePasse, derivation);
    await api("PUT", "/compte/acces", { derivation, acces: mdp.acces, cle_mdp: await envelopper(mdp.enveloppe, brute, CTX_MDP) });
    const s = new Session(api);
    await s.#ouvrir(identifiant, brute);
    await s.charger();
    return s;
  }

  /** Rouvre le coffre après un rechargement de la page, si la reprise et la session du serveur sont valides. */
  static async reprendre(api, reprise) {
    const r = await reprise.lire();
    if (!r) return null;
    try {
      const etat = await api("GET", "/session");
      if (!etat.ouverte || etat.recuperation || etat.identifiant !== r.identifiant) throw new Error("session");
      const s = new Session(api);
      await s.#ouvrir(r.identifiant, r.cleBrute);
      await s.charger();
      return s;
    } catch (e) {
      r.cleBrute.fill(0);
      await reprise.effacer();
      if (e instanceof ErreurApi && e.code === "reseau") throw e;
      return null;
    }
  }

  async #ouvrir(identifiant, brute) {
    this.identifiant = identifiant;
    this.cleBrute = brute;
    this.cle = await importerCleCoffre(brute);
  }

  // --- Lire et écrire ----------------------------------------------------------------------------

  async charger() {
    const { version, contenu } = await this.api("GET", "/coffre");
    this.version = version;
    this.donnees = contenu ? await dechiffrerCoffre(this.cle, this.identifiant, contenu) : coffreVide();
    this.base = copie(this.donnees);
    return this.donnees;
  }

  /** Écrit le coffre ; si un autre appareil a écrit entre-temps, relit, fusionne et réessaie une fois. */
  async enregistrer(fusionner = fusionnerParDefaut) {
    for (let essai = 0; essai < 2; essai++) {
      try {
        const contenu = await chiffrerCoffre(this.cle, this.identifiant, this.donnees);
        const { version } = await this.api("PUT", "/coffre", { version: this.version, contenu });
        this.version = version;
        this.base = copie(this.donnees);
        return version;
      } catch (e) {
        if (!(e instanceof ErreurApi) || e.statut !== 409 || essai > 0) throw e;
        const local = this.donnees;
        const base = this.base;
        const distant = await this.charger();
        this.donnees = fusionner(distant, local, base);
      }
    }
    return this.version;
  }

  /** Change les données (`fn` reçoit l'objet) et enregistre. */
  async modifier(fn) {
    await fn(this.donnees);
    this.donnees.maj_le = new Date().toISOString();
    return this.enregistrer();
  }

  /** Tout le coffre, en clair, pour la personne (droit à la portabilité). */
  exporter() {
    return JSON.stringify(
      { format: "piston-web-export", version: 1, identifiant: this.identifiant, exporte_le: new Date().toISOString(), donnees: this.donnees },
      null,
      2,
    );
  }

  // --- Le compte -----------------------------------------------------------------------------------

  async #accesActuel(motDePasse) {
    const { derivation } = await this.api("POST", "/derivation", { identifiant: this.identifiant });
    return (await deriverDepuisMotDePasse(motDePasse, derivation)).acces;
  }

  async changerMotDePasse(ancien, nouveau) {
    verifierMotDePasse(nouveau);
    const accesActuel = await this.#accesActuel(ancien);
    const derivation = nouvelleDerivation();
    const mdp = await deriverDepuisMotDePasse(nouveau, derivation);
    await this.api("PUT", "/compte/acces", {
      acces_actuel: accesActuel,
      derivation,
      acces: mdp.acces,
      cle_mdp: await envelopper(mdp.enveloppe, this.cleBrute, CTX_MDP),
    });
  }

  /** Remplace la clé de récupération (l'ancienne ne vaut plus) ; rend la nouvelle, à montrer une fois. */
  async nouvelleCleRecuperation(motDePasse) {
    const accesActuel = await this.#accesActuel(motDePasse);
    const recup = aleatoire(32);
    const r = await deriverCles(recup);
    await this.api("PUT", "/compte/recuperation", {
      acces_actuel: accesActuel,
      acces_recup: r.acces,
      cle_recup: await envelopper(r.enveloppe, this.cleBrute, CTX_RECUP),
    });
    return formaterCleRecuperation(recup);
  }

  async supprimerCompte(motDePasse) {
    await this.api("DELETE", "/compte", { acces: await this.#accesActuel(motDePasse) });
    this.oublier();
  }

  async deconnecter() {
    try {
      await this.api("DELETE", "/session");
    } finally {
      this.oublier();
    }
  }

  /** Efface de la mémoire la clé et le contenu du coffre. */
  oublier() {
    if (this.cleBrute) this.cleBrute.fill(0);
    this.cleBrute = null;
    this.cle = null;
    this.donnees = null;
    this.base = null;
    this.version = 0;
  }
}
