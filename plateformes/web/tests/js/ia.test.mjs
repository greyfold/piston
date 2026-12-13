// Clés d'IA : nettoyage, masque, et test auprès du fournisseur (fetch simulé : aucun appel réseau).
import { test } from "node:test";
import assert from "node:assert/strict";

import { FOURNISSEURS, masquerCle, nettoyerCle, prefixeDouteux, testerCle } from "../../public/js/ia.js";

const reponse = (status) => async () => new Response("{}", { status });

test("quatre fournisseurs, chacun avec l'adresse de création de clé", () => {
  assert.deepEqual(FOURNISSEURS.map((f) => f.id), ["anthropic", "openai", "gemini", "xai"]);
  for (const f of FOURNISSEURS) assert.match(f.ou, /^https:\/\//);
});

test("une clé collée est nettoyée ; ce qui n'en a pas l'air est refusé", () => {
  assert.equal(nettoyerCle("  sk-ant-api03-abc\n" + "d".repeat(30) + " "), "sk-ant-api03-abc" + "d".repeat(30));
  assert.equal(nettoyerCle("court"), "");
  assert.equal(nettoyerCle("<script>alert(1)</script>" + "x".repeat(20)), "");
  assert.equal(nettoyerCle(null), "");
});

test("le masque ne montre que le début reconnaissable et les quatre derniers caractères", () => {
  const cle = "sk-ant-api03-" + "s".repeat(40) + "WXYZ";
  assert.equal(masquerCle(cle), "sk-ant-…WXYZ");
  assert.ok(!masquerCle(cle).includes("ssss"));
  assert.equal(masquerCle("abc"), "••••");
});

test("une clé d'un autre fournisseur est reconnue à son préfixe", () => {
  assert.equal(prefixeDouteux("anthropic", "xai-" + "a".repeat(30)), "Grok");
  assert.equal(prefixeDouteux("openai", "sk-proj-" + "a".repeat(30)), null);
  assert.equal(prefixeDouteux("gemini", "inconnu" + "a".repeat(30)), "");
});

test("le test d'une clé distingue valide, quota, refus et fournisseur injoignable", async () => {
  const cle = "sk-ant-" + "k".repeat(40);
  assert.equal((await testerCle("anthropic", cle, reponse(200))).etat, "valide");
  assert.equal((await testerCle("anthropic", cle, reponse(429))).etat, "limitee");
  assert.equal((await testerCle("openai", cle, reponse(401))).etat, "refusee");
  assert.equal((await testerCle("gemini", cle, reponse(400))).etat, "refusee");
  assert.equal((await testerCle("xai", cle, reponse(500))).etat, "injoignable");
  assert.equal((await testerCle("xai", cle, async () => { throw new TypeError("Failed to fetch"); })).etat, "injoignable");
  await assert.rejects(() => testerCle("inconnu", cle, reponse(200)));
});

test("l'appel part vers le seul fournisseur, sans cookie, avec la clé dans son en-tête", async () => {
  const vus = [];
  const espion = async (url, options) => { vus.push([url, options]); return new Response("{}", { status: 200 }); };
  await testerCle("anthropic", "sk-ant-CLE", espion);
  await testerCle("openai", "sk-CLE", espion);
  await testerCle("gemini", "AIzaCLE", espion);
  const [[u1, o1], [u2, o2], [u3, o3]] = vus;
  assert.equal(new URL(u1).host, "api.anthropic.com");
  assert.equal(o1.headers["x-api-key"], "sk-ant-CLE");
  assert.equal(o1.headers["anthropic-dangerous-direct-browser-access"], "true");
  assert.equal(o1.credentials, "omit");
  assert.equal(new URL(u2).host, "api.openai.com");
  assert.equal(o2.headers.Authorization, "Bearer sk-CLE");
  assert.equal(new URL(u3).host, "generativelanguage.googleapis.com");
  assert.ok(!u3.includes("AIzaCLE"), "la clé Gemini ne va pas dans l'adresse");
  assert.equal(o3.headers["x-goog-api-key"], "AIzaCLE");
});

test("un fournisseur qui ne répond pas est abandonné après le délai", async () => {
  const lent = (url, { signal }) => new Promise((_, rejeter) => signal.addEventListener("abort", () => rejeter(new Error("abort"))));
  assert.equal((await testerCle("openai", "sk-x", lent, 20)).etat, "injoignable");
});
