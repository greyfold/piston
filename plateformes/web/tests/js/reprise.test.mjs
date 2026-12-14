// Recharger la page : la clé du coffre est retrouvée sans être jamais écrite en clair, et seulement à temps.
import { test } from "node:test";
import assert from "node:assert/strict";

import { Reprise } from "../../public/js/reprise.js";
import { Session } from "../../public/js/coffre.js";

function stockage() {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), m };
}
function depot() {
  const m = new Map();
  return { lire: async (id) => m.get(id), ecrire: async (id, v) => m.set(id, v), effacer: async (id) => m.delete(id), toutes: async () => [...m], m };
}

test("garder puis lire : même clé ; rien en clair ; clé d'onglet non exportable", async () => {
  const st = stockage();
  const dp = depot();
  const r = new Reprise({ stockage: st, depot: dp });
  const cle = crypto.getRandomValues(new Uint8Array(32));
  assert.equal(await r.garder("ami.test", cle), true);
  const brut = [...st.m.values()].join("");
  assert.ok(!brut.includes(btoa(String.fromCharCode(...cle))), "la clé n'est pas en clair dans sessionStorage");
  const [[, rangee]] = [...dp.m];
  assert.equal(rangee.cle.extractable, false);
  const lu = await r.lire();
  assert.equal(lu.identifiant, "ami.test");
  assert.deepEqual([...lu.cleBrute], [...cle]);
});

test("expirée, sans clé d'onglet, ou falsifiée : rien, et tout est effacé", async () => {
  let t = 1000;
  const st = stockage();
  const dp = depot();
  const r = new Reprise({ stockage: st, depot: dp, dureeMs: 100, maintenant: () => t });
  await r.garder("ami.test", new Uint8Array(32));
  t = 1050;
  r.prolonger();
  t = 1120;
  assert.ok(await r.lire(), "prolongée par l'activité");
  t = 1300;
  assert.equal(await r.lire(), null);
  assert.equal(st.m.size, 0);
  assert.equal(dp.m.size, 0);

  await r.garder("ami.test", new Uint8Array(32));
  const e = JSON.parse(st.getItem("piston-reprise"));
  st.setItem("piston-reprise", JSON.stringify({ ...e, identifiant: "autre" }));
  assert.equal(await r.lire(), null, "lié au pseudonyme");

  await r.garder("ami.test", new Uint8Array(32));
  dp.m.clear();
  assert.equal(await r.lire(), null, "sessionStorage seul ne suffit pas");
  assert.equal(await new Reprise({ stockage: null, depot: null }).lire(), null);
});

test("Session.reprendre : seulement si la session du serveur est ouverte pour le même pseudonyme", async () => {
  const st = stockage();
  const r = new Reprise({ stockage: st, depot: depot() });
  const cle = crypto.getRandomValues(new Uint8Array(32));
  const api = (etat) => async (m, chemin) => (chemin === "/session" ? etat : { version: 0, contenu: null });
  await r.garder("ami.test", cle);
  const s = await Session.reprendre(api({ ouverte: true, identifiant: "ami.test" }), r);
  assert.ok(s.ouverte);
  assert.equal(s.identifiant, "ami.test");
  await r.garder("ami.test", cle);
  assert.equal(await Session.reprendre(api({ ouverte: false }), r), null);
  assert.equal(st.m.size, 0, "session close : reprise effacée");
  await r.garder("ami.test", cle);
  assert.equal(await Session.reprendre(api({ ouverte: true, identifiant: "autre" }), r), null);
  await r.garder("ami.test", cle);
  assert.equal(await Session.reprendre(api({ ouverte: true, identifiant: "ami.test", recuperation: true }), r), null);
});
