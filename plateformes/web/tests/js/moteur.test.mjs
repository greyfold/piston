// Le passage vers l'IA : appel par fournisseur (fetch simulé), masquage, remise en forme, consommation.
import { test } from "node:test";
import assert from "node:assert/strict";

import { appeler, choisirModele, ErreurIA, jsonDans, modelesDeLaListe } from "../../public/js/ia.js";
import { conformer, executer, MoteurImpossible, noter } from "../../public/js/moteur.js";

const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json" } });
const SCHEMA = { type: "object", properties: { note: { type: "integer", minimum: 0, maximum: 100 }, mots: { type: "array", items: { type: "string" } } },
  required: ["note", "mots"], additionalProperties: false };
const T = { consigne: "Consigne", contexte: "Contexte", message: "Message", schema: SCHEMA };

test("les modèles de la liste du fournisseur, et le plus capable choisi par défaut", () => {
  const a = modelesDeLaListe("anthropic", { data: [{ id: "claude-sonnet-5-5" }, { id: "claude-opus-5-5" }, { id: "claude-haiku-5-5" }] });
  assert.equal(choisirModele("anthropic", a), "claude-opus-5-5");
  const o = modelesDeLaListe("openai", { data: [{ id: "gpt-4o" }, { id: "gpt-5" }, { id: "gpt-5-mini" }, { id: "text-embedding-3" }, { id: "gpt-5-2025-08-07" }] });
  assert.deepEqual(o, ["gpt-5", "gpt-4o"]);
  assert.equal(choisirModele("openai", o), "gpt-5");
  const g = modelesDeLaListe("gemini", { models: [
    { name: "models/gemini-2.5-flash", supportedGenerationMethods: ["generateContent"] },
    { name: "models/gemini-2.5-pro", supportedGenerationMethods: ["generateContent"] },
    { name: "models/embedding-001", supportedGenerationMethods: ["embedContent"] }] });
  assert.equal(choisirModele("gemini", g), "gemini-2.5-pro");
  assert.equal(choisirModele("xai", []), "");
});

test("Anthropic : en-têtes du navigateur, schéma imposé, contexte en cache, jetons comptés", async () => {
  let vu;
  const r = await appeler("anthropic", "sk-ant-x", "claude-opus-5-5", T, async (url, init) => {
    vu = { url, init, corps: JSON.parse(init.body) };
    return json({ model: "claude-opus-5-5", stop_reason: "end_turn", content: [{ type: "thinking", thinking: "" }, { type: "text", text: '{"note": 72, "mots": ["a"]}' }],
      usage: { input_tokens: 10, cache_read_input_tokens: 5, output_tokens: 7 } });
  });
  assert.equal(vu.url, "https://api.anthropic.com/v1/messages");
  assert.equal(vu.init.headers["anthropic-dangerous-direct-browser-access"], "true");
  assert.equal(vu.init.credentials, "omit");
  assert.deepEqual(vu.corps.output_config.format, { type: "json_schema", schema: SCHEMA });
  assert.equal(vu.corps.system[1].cache_control.type, "ephemeral");
  assert.equal(vu.corps.fallbacks, "default");
  assert.deepEqual(r, { objet: { note: 72, mots: ["a"] }, entree: 15, sortie: 7, modele: "claude-opus-5-5" });
});

test("OpenAI, Gemini et Grok : la forme de leur API", async () => {
  const appels = [];
  const f = async (url, init) => {
    appels.push([url, JSON.parse(init.body), init.headers]);
    if (url.includes("googleapis")) return json({ candidates: [{ content: { parts: [{ text: "réflexion", thought: true }, { text: '{"note":1,"mots":[]}' }] } }], usageMetadata: { promptTokenCount: 3, candidatesTokenCount: 2 } });
    return json({ model: "m", choices: [{ message: { content: '```json\n{"note":2,"mots":[]}\n```' }, finish_reason: "stop" }], usage: { prompt_tokens: 4, completion_tokens: 1 } });
  };
  assert.equal((await appeler("openai", "sk-x", "gpt-5", T, f)).objet.note, 2);
  assert.equal((await appeler("gemini", "AIza", "gemini-2.5-pro", T, f)).objet.note, 1);
  assert.equal((await appeler("xai", "xai-x", "grok-4", T, f)).objet.note, 2);
  assert.equal(appels[0][0], "https://api.openai.com/v1/chat/completions");
  assert.equal(appels[0][1].response_format.json_schema.strict, true);
  assert.match(appels[1][0], /models\/gemini-2\.5-pro:generateContent$/);
  assert.equal(appels[1][2]["x-goog-api-key"], "AIza");
  assert.ok(!JSON.stringify(appels[1][1].generationConfig.responseJsonSchema).includes("additionalProperties"));
  assert.equal(appels[2][0], "https://api.x.ai/v1/chat/completions");
});

test("un schéma refusé (400) : la tâche repart une fois sans lui", async () => {
  const corps = [];
  const r = await appeler("xai", "xai-x", "grok-4", T, async (u, init) => {
    corps.push(JSON.parse(init.body));
    return corps.length === 1 ? json({ error: "schema" }, 400) : json({ choices: [{ message: { content: '{"note":5,"mots":[]}' } }] });
  });
  assert.equal(r.objet.note, 5);
  assert.equal(corps[1].response_format.type, "json_object");
});

test("clé refusée, quota, refus, réseau et réponse coupée : des erreurs dites en clair", async () => {
  const essai = (f) => appeler("anthropic", "k", "claude-opus-5-5", T, f).then(() => null, (e) => e);
  assert.equal((await essai(async () => json({}, 401))).code, "cle");
  assert.equal((await essai(async () => json({}, 429))).code, "quota");
  assert.equal((await essai(async () => json({ stop_reason: "refusal", content: [] }))).code, "refus");
  assert.equal((await essai(async () => { throw new TypeError("Failed to fetch"); })).code, "reseau");
  const coupe = await essai(async () => json({ stop_reason: "max_tokens", content: [{ type: "text", text: '{"note": 1' }] }));
  assert.equal(coupe.code, "format");
  assert.match(coupe.message, /coupée/);
  assert.ok((await essai(async () => json({}, 500))) instanceof ErreurIA);
  await assert.rejects(appeler("anthropic", "k", "", T, async () => json({})), /Aucun modèle/);
});

test("erreurs du fournisseur : crédit épuisé, modèle inconnu, message rendu sans la clé ; second essai réduit", async () => {
  const essai = (f, id = "anthropic") => appeler(id, "sk-ant-secret", "claude-opus-5-5", T, f).then(() => null, (e) => e);
  let n = 0;
  const credit = await essai(async () => {
    n++;
    return json({ type: "error", error: { type: "invalid_request_error", message: "Your credit balance is too low to access the Anthropic API." } }, 400);
  });
  assert.equal(credit.code, "credit");
  assert.equal(n, 1, "pas de second essai inutile");
  assert.match(credit.message, /n'a pas de crédit d'API.*Claude Pro/);
  assert.equal((await essai(async () => json({ error: { message: "model: claude-x not found" } }, 404))).code, "modele");
  const autre = await essai(async () => json({ error: { message: "max_tokens: too large for sk-ant-secret" } }, 400));
  assert.equal(autre.code, "fournisseur");
  assert.match(autre.message, /erreur \(400\) : « max_tokens: too large for … »/);
  assert.doesNotMatch(autre.message, /secret/);
  assert.equal((await essai(async () => json({ error: { code: "insufficient_quota", message: "You exceeded your current quota" } }, 429), "openai")).code, "credit");
  const corps = [];
  await appeler("anthropic", "k", "claude-opus-5-5", T, async (u, init) => {
    corps.push(JSON.parse(init.body));
    return corps.length === 1 ? json({ error: { message: "output_config: unsupported" } }, 400)
      : json({ content: [{ type: "text", text: '{"note":1,"mots":[]}' }], usage: {} });
  });
  assert.ok(corps[0].output_config && corps[0].fallbacks);
  assert.equal(corps[1].output_config, undefined);
  assert.equal(corps[1].fallbacks, undefined);
  assert.equal(corps[1].max_tokens, 8192);
});

test("jsonDans lit un objet nu, dans un bloc ou entouré de texte", () => {
  assert.deepEqual(jsonDans('{"a":1}'), { a: 1 });
  assert.deepEqual(jsonDans("Voici :\n```json\n{\"a\":2}\n```"), { a: 2 });
  assert.deepEqual(jsonDans('Bien sûr. {"a":3} Voilà.'), { a: 3 });
  assert.equal(jsonDans("rien"), null);
});

test("conformer remet la réponse à la forme du schéma", () => {
  assert.deepEqual(conformer(SCHEMA, { note: "130", mots: ["x", 3] }), { note: 100, mots: ["x", "3"] });
  assert.deepEqual(conformer(SCHEMA, { note: null }), { note: 0, mots: [] });
  assert.equal(conformer(SCHEMA, "texte"), undefined);
  const s = { type: "object", properties: { l: { type: "array", items: { type: "object", properties: { g: { type: "string", enum: ["a", "b"] } } } } } };
  assert.deepEqual(conformer(s, { l: [{ g: "a" }, { g: "z" }] }), { l: [{ g: "a" }]});
});

test("executer masque les coordonnées à l'aller et les rend au retour", async () => {
  const donnees = { ia: { fournisseur: "anthropic" }, cles_ia: { anthropic: { cle: "sk-ant-x", modele: "claude-opus-5-5" } },
    profil: { identite: { prenom: "Camille", nom: "Exemple", email: "camille@exemple.ch" } } };
  let recu;
  const r = await executer(donnees, { nom: "t", consigne: "Écris pour Camille Exemple.", contexte: "Contact : camille@exemple.ch", message: "Go",
    schema: { type: "object", properties: { lettre: { type: "string" } } } }, async (id, cle, modele, t) => {
    recu = t;
    return { objet: { lettre: "Signé {NOM_COMPLET}, {EMAIL}" }, entree: 1, sortie: 1, modele };
  });
  assert.ok(!JSON.stringify(recu).includes("Camille") && !JSON.stringify(recu).includes("camille@"));
  assert.match(recu.consigne, /Confidentialité/);
  assert.equal(r.objet.lettre, "Signé Camille Exemple, camille@exemple.ch");
  noter(donnees, "t", r.fournisseur, r);
  assert.equal(donnees.consommation.length, 1);
  assert.equal(donnees.consommation[0].fournisseur, "anthropic");
});

test("sans clé, le moteur le dit ; une erreur du fournisseur devient MoteurImpossible", async () => {
  await assert.rejects(executer({}, T), MoteurImpossible);
  const d = { ia: { fournisseur: "openai" }, cles_ia: { openai: { cle: "sk-x", modele: "gpt-5" } } };
  await assert.rejects(executer(d, T, async () => { throw new ErreurIA("quota", "limite"); }), (e) => e instanceof MoteurImpossible && e.message === "limite");
});
