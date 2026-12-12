// Tests du coffre contre un faux serveur en mémoire, qui suit les mêmes règles que l'API PHP.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as crypto from "../../public/js/crypto.js";
import { creerApi, ErreurApi } from "../../public/js/api.js";
import { fusionnerParDefaut, Session } from "../../public/js/coffre.js";


/** Un faux serveur : garde ce que le vrai garderait, et note tout ce qu'il reçoit. */
function fauxServeur() {
  const etat = { comptes: new Map(), sessions: new Map(), recu: [] };
  let suivante = 0;
  const reponse = (statut, corps) => new Response(corps === undefined ? null : JSON.stringify(corps), { status: statut });
  const fetchFn = async (url, init) => {
    const chemin = url.replace(/^\/api/, "");
    const corps = init.body ? JSON.parse(init.body) : {};
    etat.recu.push({ methode: init.method, chemin, corps, entetes: init.headers });
    if (init.headers["X-Piston"] !== "1") return reponse(403, { erreur: "entete_manquante" });
    const jeton = etat.jeton;
    const s = jeton && etat.sessions.get(jeton);
    const ouvrir = (id, recuperation = false) => {
      etat.jeton = "j" + ++suivante;
      etat.sessions.set(etat.jeton, { id, recuperation });
    };
    const route = `${init.method} ${chemin}`;
    switch (route) {
      case "POST /derivation": {
        const c = etat.comptes.get(corps.identifiant);
        return reponse(200, { derivation: c ? c.derivation : { algo: "PBKDF2-SHA256", iterations: 100000, sel: "AAAAAAAAAAAAAAAAAAAAAA" } });
      }
      case "POST /comptes": {
        if (etat.comptes.has(corps.identifiant)) return reponse(409, { erreur: "identifiant_pris" });
        etat.comptes.set(corps.identifiant, { ...corps, version: 0, contenu: "" });
        ouvrir(corps.identifiant);
        return reponse(201, { version: 0 });
      }
      case "POST /session": {
        const c = etat.comptes.get(corps.identifiant);
        if (!c || c.acces !== corps.acces) return reponse(401, { erreur: "identifiants_incorrects" });
        ouvrir(corps.identifiant);
        return reponse(200, { cle_mdp: c.cle_mdp });
      }
      case "POST /session/recuperation": {
        const c = etat.comptes.get(corps.identifiant);
        if (!c || c.acces_recup !== corps.acces_recup) return reponse(401, { erreur: "identifiants_incorrects" });
        ouvrir(corps.identifiant, true);
        return reponse(200, { cle_recup: c.cle_recup });
      }
    }
    if (!s) return reponse(401, { erreur: "session_requise" });
    const c = etat.comptes.get(s.id);
    if (route === "PUT /compte/acces") {
      if (!s.recuperation && corps.acces_actuel !== c.acces) return reponse(401, { erreur: "identifiants_incorrects" });
      Object.assign(c, { derivation: corps.derivation, acces: corps.acces, cle_mdp: corps.cle_mdp });
      etat.sessions.clear();
      ouvrir(s.id);
      return reponse(200, { ok: true });
    }
    if (s.recuperation) return reponse(403, { erreur: "nouveau_mot_de_passe_requis" });
    switch (route) {
      case "GET /coffre": return reponse(200, { version: c.version, contenu: c.contenu });
      case "PUT /coffre":
        if (corps.version !== c.version) return reponse(409, { erreur: "version_depassee", version: c.version });
        c.contenu = corps.contenu;
        c.version++;
        return reponse(200, { version: c.version });
      case "PUT /compte/recuperation":
        if (corps.acces_actuel !== c.acces) return reponse(401, { erreur: "identifiants_incorrects" });
        Object.assign(c, { acces_recup: corps.acces_recup, cle_recup: corps.cle_recup });
        return reponse(200, { ok: true });
      case "DELETE /compte":
        if (corps.acces !== c.acces) return reponse(401, { erreur: "identifiants_incorrects" });
        etat.comptes.delete(s.id);
        etat.sessions.clear();
        return reponse(204);
      case "DELETE /session":
        etat.sessions.delete(jeton);
        return reponse(204);
    }
    return reponse(404, { erreur: "introuvable" });
  };
  return { etat, api: creerApi("", fetchFn) };
}

// Les comptes créés ici utilisent la vraie dérivation (600 000 itérations) : quelques secondes au total.
const MDP = "une phrase assez longue";

test("création : rien de secret ne part au serveur, la clé de récupération revient lisible", async () => {
  const { etat, api } = fauxServeur();
  const { session, cleRecuperation } = await Session.creer(api, "  Ami.Test ", MDP);
  assert.equal(session.identifiant, "ami.test", "pseudonyme normalisé comme le fait le serveur");
  assert.match(cleRecuperation, /^([0-9A-Z]{4}-){12}[0-9A-Z]{4}$/);
  const envoye = JSON.stringify(etat.recu);
  assert.ok(!envoye.includes(MDP), "mot de passe jamais envoyé");
  assert.ok(!envoye.includes(cleRecuperation.replace(/-/g, "")), "clé de récupération jamais envoyée");
  assert.ok(!envoye.includes(crypto.versB64url(session.cleBrute)), "clé du coffre jamais envoyée");
  assert.ok(etat.recu.every((r) => r.entetes["X-Piston"] === "1"));
  const c = etat.comptes.get("ami.test");
  assert.equal(c.version, 1, "coffre vide déjà chiffré et enregistré");
  assert.equal(c.derivation.iterations, 600000);
});

test("connexion sur un autre appareil : même coffre ; mauvais mot de passe : refusé", async () => {
  const { etat, api } = fauxServeur();
  const { session } = await Session.creer(api, "ami.test", MDP);
  await session.modifier((d) => { d.profil.ville = "Exempleville"; });
  assert.ok(!etat.comptes.get("ami.test").contenu.includes("Exempleville"), "stocké chiffré");
  const autre = await Session.connecter(api, "ami.test", MDP);
  assert.equal(autre.donnees.profil.ville, "Exempleville");
  await assert.rejects(Session.connecter(api, "ami.test", "pas le bon mot de passe"), (e) => e instanceof ErreurApi && e.statut === 401);
  await assert.rejects(Session.connecter(api, "personne", MDP), (e) => e instanceof ErreurApi && e.statut === 401);
});

test("mot de passe oublié : la clé de récupération rouvre le coffre et pose le nouveau mot de passe", async () => {
  const { api } = fauxServeur();
  const { session, cleRecuperation } = await Session.creer(api, "ami.test", MDP);
  await session.modifier((d) => { d.annonces.push({ titre: "Gardée" }); });
  const neuf = "un tout nouveau mot de passe";
  const r = await Session.recuperer(api, "ami.test", cleRecuperation.toLowerCase(), neuf);
  assert.equal(r.donnees.annonces[0].titre, "Gardée");
  await assert.rejects(Session.connecter(api, "ami.test", MDP), (e) => e.statut === 401, "ancien mot de passe mort");
  assert.equal((await Session.connecter(api, "ami.test", neuf)).donnees.annonces.length, 1);
  await assert.rejects(Session.recuperer(api, "ami.test", crypto.formaterCleRecuperation(crypto.aleatoire(32)), neuf), (e) => e.statut === 401);
  await assert.rejects(Session.recuperer(api, "ami.test", cleRecuperation, "court"), { code: "mot_de_passe_court" });
});

test("changer de mot de passe, puis de clé de récupération", async () => {
  const { api } = fauxServeur();
  const { session, cleRecuperation } = await Session.creer(api, "ami.test", MDP);
  await assert.rejects(session.changerMotDePasse("faux mot de passe !", "nouveau mot de passe"), (e) => e.statut === 401);
  await session.changerMotDePasse(MDP, "nouveau mot de passe");
  const s2 = await Session.connecter(api, "ami.test", "nouveau mot de passe");
  const nouvelle = await s2.nouvelleCleRecuperation("nouveau mot de passe");
  assert.notEqual(nouvelle, cleRecuperation);
  await assert.rejects(Session.recuperer(api, "ami.test", cleRecuperation, "encore un autre mdp"), (e) => e.statut === 401, "ancienne clé morte");
  await Session.recuperer(api, "ami.test", nouvelle, "encore un autre mdp");
});

test("deux appareils écrivent en même temps : relecture, fusion, aucune perte", async () => {
  const { api } = fauxServeur();
  const { session: a } = await Session.creer(api, "ami.test", MDP);
  const b = await Session.connecter(api, "ami.test", MDP);
  await a.modifier((d) => { d.profil = { metier: "logistique" }; });
  await b.modifier((d) => { d.cles_ia = { claude: "clé-fictive" }; });   // b part de la version 1 : conflit
  const c = await Session.connecter(api, "ami.test", MDP);
  assert.deepEqual(c.donnees.profil, { metier: "logistique" }, "l'écriture de a est gardée");
  assert.deepEqual(c.donnees.cles_ia, { claude: "clé-fictive" }, "celle de b aussi");
  assert.deepEqual(fusionnerParDefaut({ a: 2, b: 1 }, { a: 1, b: 2 }, { a: 1, b: 1 }), { a: 2, b: 2 }, "trois voies");
  assert.deepEqual(fusionnerParDefaut({ a: 1, b: 1 }, { a: 1 }, { a: 1, b: 1 }), { a: 1 }, "rubrique retirée ici");
});

test("export : tout le coffre en clair, pour la personne", async () => {
  const { api } = fauxServeur();
  const { session } = await Session.creer(api, "ami.test", MDP);
  await session.modifier((d) => { d.profil.metier = "logistique"; });
  const e = JSON.parse(session.exporter());
  assert.equal(e.format, "piston-web-export");
  assert.equal(e.identifiant, "ami.test");
  assert.equal(e.donnees.profil.metier, "logistique");
});

test("suppression et déconnexion : la clé est effacée de la mémoire", async () => {
  const { etat, api } = fauxServeur();
  const { session } = await Session.creer(api, "ami.test", MDP);
  const brute = session.cleBrute;
  await assert.rejects(session.supprimerCompte("faux mot de passe !"), (e) => e.statut === 401);
  await session.supprimerCompte(MDP);
  assert.equal(etat.comptes.size, 0);
  assert.ok(brute.every((o) => o === 0), "octets de la clé mis à zéro");
  assert.equal(session.ouverte, false);
  const { session: s2 } = await Session.creer(api, "autre.test", MDP);
  await s2.deconnecter();
  assert.equal(s2.donnees, null);
  await assert.rejects(Session.connecter(api, "ami.test", MDP), (e) => e.statut === 401);
});

test("réseau coupé : erreur « reseau », pas de plantage", async () => {
  const api = creerApi("", async () => { throw new TypeError("Failed to fetch"); });
  await assert.rejects(Session.connecter(api, "ami.test", MDP), { code: "reseau" });
});
