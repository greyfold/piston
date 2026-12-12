// Le chiffrement du coffre, dans le navigateur (WebCrypto, sans bibliothèque).
// Le même fichier se charge dans Node (tests) : il n'utilise que `globalThis.crypto` et les flux standard.
//
// Mot de passe ──PBKDF2-SHA256 (sel, itérations)──► matériau ──HKDF──┬─► clé d'accès (envoyée au serveur)
//                                                                     └─► clé d'enveloppe (reste ici)
// Clé de récupération (32 octets aléatoires) ──────────────HKDF──────┬─► clé d'accès de récupération
//                                                                     └─► clé d'enveloppe de récupération
// Clé du coffre (32 octets aléatoires) : enveloppée deux fois (AES-GCM), par chaque clé d'enveloppe.
// Coffre : JSON ─gzip─► AES-GCM (clé du coffre, données associées : le pseudonyme).

const subtle = globalThis.crypto.subtle;
const encodeur = new TextEncoder();
const decodeur = new TextDecoder();

export const DERIVATION_DEFAUT = Object.freeze({ algo: "PBKDF2-SHA256", iterations: 600000 });
export const ITERATIONS_MIN = 100000;
export const MOT_DE_PASSE_MIN = 12;
const FORMAT_COFFRE = 1;
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"; // base32 de Crockford : ni I, ni L, ni O, ni U

export class ErreurCrypto extends Error {
  constructor(code) {
    super(code);
    this.code = code;
  }
}

// --- Octets et textes --------------------------------------------------------------------------

export function aleatoire(n) {
  return globalThis.crypto.getRandomValues(new Uint8Array(n));
}

export function versB64url(octets) {
  let binaire = "";
  for (let i = 0; i < octets.length; i += 0x8000) {
    binaire += String.fromCharCode.apply(null, octets.subarray(i, i + 0x8000));
  }
  return btoa(binaire).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function depuisB64url(texte) {
  if (typeof texte !== "string" || !/^[A-Za-z0-9_-]*$/.test(texte) || texte.length % 4 === 1) {
    throw new ErreurCrypto("format_invalide");
  }
  const binaire = atob(texte.replace(/-/g, "+").replace(/_/g, "/") + "==".slice(0, (4 - (texte.length % 4)) % 4));
  const octets = new Uint8Array(binaire.length);
  for (let i = 0; i < binaire.length; i++) octets[i] = binaire.charCodeAt(i);
  return octets;
}

function concatener(...parts) {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let i = 0;
  for (const p of parts) {
    out.set(p, i);
    i += p.length;
  }
  return out;
}

// --- Dérivation --------------------------------------------------------------------------------

/** Clé d'accès (texte, pour le serveur) et clé d'enveloppe (CryptoKey, non exportable) d'un matériau secret. */
export async function deriverCles(materiel) {
  const base = await subtle.importKey("raw", materiel, "HKDF", false, ["deriveBits", "deriveKey"]);
  const param = (info) => ({ name: "HKDF", hash: "SHA-256", salt: encodeur.encode("piston-web-v1"), info: encodeur.encode(info) });
  const acces = new Uint8Array(await subtle.deriveBits(param("acces"), base, 256));
  const enveloppe = await subtle.deriveKey(param("enveloppe"), base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  return { acces: versB64url(acces), enveloppe };
}

/** Les mêmes clés, depuis un mot de passe et les paramètres de dérivation du compte. */
export async function deriverDepuisMotDePasse(motDePasse, derivation) {
  if (!derivation || derivation.algo !== "PBKDF2-SHA256" || !Number.isInteger(derivation.iterations)
      || derivation.iterations < ITERATIONS_MIN || typeof derivation.sel !== "string") {
    throw new ErreurCrypto("derivation_inconnue");
  }
  const base = await subtle.importKey("raw", encodeur.encode(motDePasse.normalize("NFC")), "PBKDF2", false, ["deriveBits"]);
  const bits = await subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt: depuisB64url(derivation.sel), iterations: derivation.iterations },
    base,
    256,
  );
  return deriverCles(new Uint8Array(bits));
}

export function nouvelleDerivation() {
  return { ...DERIVATION_DEFAUT, sel: versB64url(aleatoire(16)) };
}

export function verifierMotDePasse(motDePasse) {
  if (typeof motDePasse !== "string" || [...motDePasse].length < MOT_DE_PASSE_MIN) {
    throw new ErreurCrypto("mot_de_passe_court");
  }
}

// --- Enveloppes (la clé du coffre, chiffrée) ---------------------------------------------------

export async function envelopper(cle, octets, contexte) {
  const nonce = aleatoire(12);
  const chiffre = await subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: encodeur.encode(contexte) }, cle, octets);
  return versB64url(concatener(nonce, new Uint8Array(chiffre)));
}

export async function ouvrirEnveloppe(cle, texte, contexte) {
  const octets = depuisB64url(texte);
  try {
    const clair = await subtle.decrypt(
      { name: "AES-GCM", iv: octets.subarray(0, 12), additionalData: encodeur.encode(contexte) },
      cle,
      octets.subarray(12),
    );
    return new Uint8Array(clair);
  } catch {
    throw new ErreurCrypto("cle_incorrecte");
  }
}

// --- Le coffre ---------------------------------------------------------------------------------

export function importerCleCoffre(brute) {
  return subtle.importKey("raw", brute, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
}

async function transformer(octets, flux) {
  return new Uint8Array(await new Response(new Blob([octets]).stream().pipeThrough(flux)).arrayBuffer());
}

export async function chiffrerCoffre(cle, identifiant, donnees) {
  const compresse = await transformer(encodeur.encode(JSON.stringify(donnees)), new CompressionStream("gzip"));
  const nonce = aleatoire(12);
  const chiffre = await subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: encodeur.encode("coffre|" + identifiant) }, cle, compresse);
  return versB64url(concatener(Uint8Array.of(FORMAT_COFFRE), nonce, new Uint8Array(chiffre)));
}

export async function dechiffrerCoffre(cle, identifiant, texte) {
  const octets = depuisB64url(texte);
  if (octets[0] !== FORMAT_COFFRE) throw new ErreurCrypto("format_inconnu");
  let compresse;
  try {
    compresse = await subtle.decrypt(
      { name: "AES-GCM", iv: octets.subarray(1, 13), additionalData: encodeur.encode("coffre|" + identifiant) },
      cle,
      octets.subarray(13),
    );
  } catch {
    throw new ErreurCrypto("coffre_illisible");
  }
  return JSON.parse(decodeur.decode(await transformer(new Uint8Array(compresse), new DecompressionStream("gzip"))));
}

// --- La clé de récupération, lisible par une personne -------------------------------------------

/** 32 octets → 52 caractères base32, par groupes de quatre : « 7KQ2-MD9X-… ». */
export function formaterCleRecuperation(octets) {
  let bits = 0;
  let valeur = 0;
  let texte = "";
  for (const o of octets) {
    valeur = ((valeur << 8) | o) & 0xffff;
    bits += 8;
    while (bits >= 5) {
      texte += ALPHABET[(valeur >>> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  if (bits > 0) texte += ALPHABET[(valeur << (5 - bits)) & 31];
  return texte.match(/.{1,4}/g).join("-");
}

/** L'inverse, tolérant : minuscules, espaces, tirets, O pour 0, I et L pour 1. */
export function lireCleRecuperation(saisie) {
  const texte = String(saisie).toUpperCase().replace(/[\s-]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");
  if (texte.length !== 52) throw new ErreurCrypto("cle_recuperation_invalide");
  const octets = new Uint8Array(32);
  let bits = 0;
  let valeur = 0;
  let i = 0;
  for (const c of texte) {
    const v = ALPHABET.indexOf(c);
    if (v < 0) throw new ErreurCrypto("cle_recuperation_invalide");
    valeur = ((valeur << 5) | v) & 0xffff;
    bits += 5;
    if (bits >= 8) {
      if (i < 32) octets[i++] = (valeur >>> (bits - 8)) & 0xff;
      bits -= 8;
    }
  }
  return octets;
}
