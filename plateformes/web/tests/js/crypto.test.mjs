// Tests du chiffrement (node --test plateformes/web/tests/js) : sans réseau, sans dépendance.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  aleatoire, chiffrerCoffre, dechiffrerCoffre, depuisB64url, deriverCles, deriverDepuisMotDePasse,
  envelopper, ErreurCrypto, formaterCleRecuperation, importerCleCoffre, lireCleRecuperation,
  nouvelleDerivation, ouvrirEnveloppe, verifierMotDePasse, versB64url,
} from "../../public/js/crypto.js";

// Dérivation allégée pour les tests (le minimum permis) : la vraie fait 600 000 itérations.
const derivationRapide = () => ({ ...nouvelleDerivation(), iterations: 100000 });

test("base64url : aller-retour, sans « + / = », refus des formats faux", () => {
  for (const n of [0, 1, 2, 3, 16, 32, 65536]) {
    const o = aleatoire(n);
    const t = versB64url(o);
    assert.match(t, /^[A-Za-z0-9_-]*$/);
    assert.deepEqual(depuisB64url(t), o);
  }
  for (const faux of ["a+b", "a/b", "ab=", "a", null, 42]) {
    assert.throws(() => depuisB64url(faux), ErreurCrypto, String(faux));
  }
});

test("la clé d'accès : 32 octets en base64url, stable pour un même mot de passe et un même sel", async () => {
  const d = derivationRapide();
  const a = await deriverDepuisMotDePasse("une phrase assez longue", d);
  const b = await deriverDepuisMotDePasse("une phrase assez longue", d);
  assert.match(a.acces, /^[A-Za-z0-9_-]{43}$/, "le format attendu par le serveur");
  assert.equal(a.acces, b.acces);
  assert.notEqual(a.acces, (await deriverDepuisMotDePasse("une phrase assez longuE", d)).acces);
  assert.notEqual(a.acces, (await deriverDepuisMotDePasse("une phrase assez longue", derivationRapide())).acces, "autre sel");
});

test("Unicode : un même mot de passe saisi composé ou décomposé donne la même clé", async () => {
  const d = derivationRapide();
  const compose = await deriverDepuisMotDePasse("café crème brûlée", d);
  const decompose = await deriverDepuisMotDePasse("café crème brûlée", d);
  assert.equal(compose.acces, decompose.acces);
});

test("la clé d'enveloppe ne peut pas sortir du navigateur", async () => {
  const { enveloppe } = await deriverCles(aleatoire(32));
  assert.equal(enveloppe.extractable, false);
  await assert.rejects(globalThis.crypto.subtle.exportKey("raw", enveloppe));
});

test("dérivations refusées : algorithme inconnu, itérations trop faibles, sel absent", async () => {
  for (const d of [
    { algo: "MD5", iterations: 600000, sel: versB64url(aleatoire(16)) },
    { algo: "PBKDF2-SHA256", iterations: 1000, sel: versB64url(aleatoire(16)) },
    { algo: "PBKDF2-SHA256", iterations: 600000 },
    null,
  ]) {
    await assert.rejects(deriverDepuisMotDePasse("une phrase assez longue", d), ErreurCrypto);
  }
});

test("mot de passe : 12 caractères au moins (comptés en caractères, pas en octets)", () => {
  assert.throws(() => verifierMotDePasse("court"), ErreurCrypto);
  assert.throws(() => verifierMotDePasse(""), ErreurCrypto);
  verifierMotDePasse("douze carac.");
  verifierMotDePasse("éééééééééééé");
  assert.throws(() => verifierMotDePasse("ééééééééééé"), ErreurCrypto);
});

test("enveloppe : s'ouvre avec la bonne clé et le bon contexte seulement", async () => {
  const k1 = (await deriverCles(aleatoire(32))).enveloppe;
  const k2 = (await deriverCles(aleatoire(32))).enveloppe;
  const secret = aleatoire(32);
  const e = await envelopper(k1, secret, "cle-mdp");
  assert.match(e, /^[A-Za-z0-9_-]{40,255}$/, "le format attendu par le serveur");
  assert.deepEqual(await ouvrirEnveloppe(k1, e, "cle-mdp"), secret);
  await assert.rejects(ouvrirEnveloppe(k2, e, "cle-mdp"), { code: "cle_incorrecte" });
  await assert.rejects(ouvrirEnveloppe(k1, e, "cle-recup"), { code: "cle_incorrecte" }, "contexte échangé");
  const altere = e.slice(0, -2) + (e.at(-2) === "A" ? "B" : "A") + e.at(-1);
  await assert.rejects(ouvrirEnveloppe(k1, altere, "cle-mdp"), { code: "cle_incorrecte" }, "un octet changé");
  assert.notEqual(await envelopper(k1, secret, "cle-mdp"), e, "nonce neuf à chaque fois");
});

test("coffre : chiffré, compressé, lié au pseudonyme", async () => {
  const cle = await importerCleCoffre(aleatoire(32));
  const donnees = { profil: { nom: "Prénom Nom", avs: "756.0000.0000.00" }, annonces: Array.from({ length: 200 }, (_, i) => ({ id: i, titre: "Responsable logistique" })) };
  const t = await chiffrerCoffre(cle, "ami.test", donnees);
  assert.match(t, /^[A-Za-z0-9_-]+$/);
  assert.ok(!t.includes("Prénom") && !t.includes("756"), "rien de lisible");
  assert.ok(t.length < JSON.stringify(donnees).length / 4, "compressé");
  assert.deepEqual(await dechiffrerCoffre(cle, "ami.test", t), donnees);
  await assert.rejects(dechiffrerCoffre(cle, "autre", t), { code: "coffre_illisible" }, "coffre recopié sur un autre compte");
  await assert.rejects(dechiffrerCoffre(await importerCleCoffre(aleatoire(32)), "ami.test", t), { code: "coffre_illisible" });
  await assert.rejects(dechiffrerCoffre(cle, "ami.test", "AA" + t.slice(2)), ErreurCrypto, "format inconnu");
});

test("clé de récupération : 52 caractères par groupes de 4, saisie tolérante", () => {
  for (let i = 0; i < 50; i++) {
    const o = aleatoire(32);
    const t = formaterCleRecuperation(o);
    assert.match(t, /^([0-9A-HJKMNP-TV-Z]{4}-){12}[0-9A-HJKMNP-TV-Z]{4}$/);
    assert.deepEqual(lireCleRecuperation(t), o);
    assert.deepEqual(lireCleRecuperation(t.toLowerCase().replace(/-/g, " ")), o, "minuscules et espaces");
    assert.deepEqual(lireCleRecuperation(t.replace(/0/g, "O").replace(/1/g, "l")), o, "O pour 0, l pour 1");
  }
  assert.throws(() => lireCleRecuperation("ABCD"), { code: "cle_recuperation_invalide" });
  assert.throws(() => lireCleRecuperation("U".repeat(52)), { code: "cle_recuperation_invalide" });
});
