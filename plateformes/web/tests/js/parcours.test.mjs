// Ton parcours : vérification des citations, import du CV, entretien, ajouts à la main, export (IA simulée).
import { test } from "node:test";
import assert from "node:assert/strict";
import { deflateRawSync } from "node:zlib";

import * as P from "../../public/js/parcours.js";
import { lireZip } from "../../public/js/lecture.js";

const CV = `Camille Exemple
Expérience
Cheffe de projet, Entreprise Alpha, Lausanne, 03.2019 – aujourd'hui
• Piloté la migration de 12 sites vers une plateforme commune
• Réduit les délais de livraison de 30 %
Formation
Master en gestion, Université de Lausanne, 2014 – 2016
Langues : Anglais (C1), Allemand (B2)`;

const el = (o) => ({ ref: "", parent: "", organisation: "", lieu: "", debut: "", fin: "", detail: "", ...o });
const REPONSE_IMPORT = {
  niveau: "Senior",
  elements: [
    el({ ref: "C1", genre: "poste", titre: "Cheffe de projet", organisation: "Entreprise Alpha", lieu: "Lausanne", debut: "03.2019", citation: "Cheffe de projet, Entreprise Alpha, Lausanne, 03.2019" }),
    el({ ref: "C2", parent: "C1", genre: "realisation", titre: "Piloté la migration de 12 sites vers une plateforme commune", citation: "Piloté la migration de 12 sites vers une plateforme commune" }),
    el({ ref: "C3", parent: "C1", genre: "realisation", titre: "Réduit les délais de livraison de 45 %", citation: "Réduit les délais de livraison de 45 %" }),
    el({ ref: "C4", genre: "formation", titre: "Master en gestion", organisation: "Université de Lausanne", debut: "2014", fin: "2016", detail: "mention", citation: "Master en gestion, Université de Lausanne" }),
    el({ ref: "C5", parent: "C4", genre: "projet", titre: "Mémoire", citation: "Master en gestion" }),
    el({ ref: "C6", genre: "langue", titre: "Anglais", detail: "C1", citation: "Anglais (C1)" }),
    el({ ref: "C7", parent: "C9", genre: "realisation", titre: "Orpheline", citation: "Piloté la migration" }),
  ],
};
const executerFaux = (objet, recu = []) => async (t) => { recu.push(t); return { objet: structuredClone(objet), entree: 1, sortie: 1, modele: "m", fournisseur: "anthropic" }; };

test("une citation est ancrée mot pour mot, ou presque, sans chiffre étranger", () => {
  assert.ok(P.ancre("Piloté la migration de 12 sites", CV));
  assert.ok(P.ancre("« Piloté  la migration de 12 sites »", CV));
  assert.ok(!P.ancre("Piloté la migration de 15 sites", CV));
  assert.ok(!P.ancre("ab", CV));
  assert.deepEqual(P.nombres("15 000 francs et 3'500"), ["15000", "3500"]);
  assert.deepEqual(P.chiffresAbsents("12 sites, 99 %", CV), ["99"]);
});

test("l'import range le CV, écarte l'invention et remplit le profil", async () => {
  const donnees = { profil: { identite: { prenom: "Camille" } } };
  const recu = [];
  const { bilan } = await P.importerCv(donnees, CV, "cv.pdf", executerFaux(REPONSE_IMPORT, recu));
  assert.match(recu[0].consigne, /CV de Camille/);
  assert.match(recu[0].contexte, /^<cv>/);
  assert.equal(bilan.ajoutes, 4);                       // poste, une réalisation, la formation, la langue
  assert.deepEqual(bilan.ecartes.sort(), ["Orpheline", "Réduit les délais de livraison de 45 %"].sort());
  const pc = donnees.parcours;
  const formation = pc.elements.find((e) => e.genre === "formation");
  assert.equal(formation.detail, "");                   // une formation reste une ligne
  assert.ok(!pc.elements.some((e) => e.titre === "Mémoire"));
  assert.equal(pc.documents.length, 1);
  assert.deepEqual(donnees.profil.dossier.formations, ["Master en gestion | Université de Lausanne | 2016"]);
  assert.equal(donnees.profil.recherche.niveau, "Senior");
  assert.deepEqual(bilan.profil, { formation: 1, langue: 1 });
});

test("un CV importé deux fois ne double rien ; un niveau déjà choisi reste", async () => {
  const donnees = { profil: { recherche: { niveau: "Cadre" } } };
  await P.importerCv(donnees, CV, "cv", executerFaux(REPONSE_IMPORT));
  const { bilan } = await P.importerCv(donnees, CV, "cv", executerFaux(REPONSE_IMPORT));
  assert.equal(bilan.ajoutes, 0);
  assert.equal(bilan.doublons, 4);
  assert.equal(donnees.profil.recherche.niveau, "Cadre");
  assert.deepEqual(bilan.profil, {});
});

test("un CV vide ou démesuré est refusé avant tout appel", async () => {
  let appels = 0;
  const f = async () => { appels++; };
  await assert.rejects(P.importerCv({}, "court", "x", f), P.ParcoursInvalide);
  await assert.rejects(P.importerCv({}, "x".repeat(P.TEXTE_MAX + 1), "x", f), P.ParcoursInvalide);
  assert.equal(appels, 0);
});

test("la base : arbre trié, rendu E-n, règles d'ajout, retrait en cascade", () => {
  const pc = P.parcoursVide();
  const ancien = P.ajouter(pc, "poste", "Assistant", { debut: "2015", fin: "2018" });
  const recent = P.ajouter(pc, "poste", "Responsable", { debut: "01.2019" });
  const r = P.ajouter(pc, "realisation", "Lancé un service", { parent: recent });
  assert.throws(() => P.ajouter(pc, "projet", "Seul"), P.ParcoursInvalide);
  const f = P.ajouter(pc, "formation", "Bachelor", { fin: "2014", detail: "à ignorer" });
  assert.throws(() => P.ajouter(pc, "competence", "x", { parent: f }), P.ParcoursInvalide);
  assert.throws(() => P.ajouter(pc, "poste", "  "), P.ParcoursInvalide);
  const [[genre, , noeuds]] = P.arbre(pc);
  assert.equal(genre, "poste");
  assert.deepEqual(noeuds.map((n) => n.id), [recent, ancien]);   // le poste en cours d'abord
  assert.match(P.rendu(pc), new RegExp(`### \\[E-${recent}\\] Responsable \\| 01\\.2019 – aujourd'hui`));
  assert.match(P.documentParcours(pc), /^<document nom="Parcours">/);
  P.retirer(pc, recent);
  assert.equal(P.element(pc, r), null);
  assert.equal(P.documentParcours(P.parcoursVide()), "");
});

test("l'entretien : question de départ, tour rangé et vérifié, passage au suivant", async () => {
  const donnees = { parcours: P.parcoursVide(), profil: { identite: { prenom: "Camille" } } };
  const pc = donnees.parcours;
  const poste = P.ajouter(pc, "poste", "Cheffe de projet", { organisation: "Alpha" });
  const etat = P.etatEntretien(pc);
  assert.equal(etat.element.id, poste);
  assert.match(etat.echanges[0].question, /Parle-moi de ton poste « Cheffe de projet » chez Alpha/);
  assert.equal(etat.echanges[0].appui.fixe, true);

  const reponse = "J'ai conduit le projet Atlas avec 4 personnes et livré en 6 mois.";
  const tour = {
    ajouts: [
      { ref: "N1", parent: `E-${poste}`, genre: "projet", titre: "Projet Atlas", detail: "équipe de 4", resultat: "", debut: "", fin: "", citation: "conduit le projet Atlas avec 4 personnes" },
      { ref: "N2", parent: "N1", genre: "realisation", titre: "Livré Atlas en 6 mois", detail: "", resultat: "livré en 6 mois", debut: "", fin: "", citation: "livré en 6 mois" },
      { ref: "N3", parent: "N1", genre: "realisation", titre: "Économisé 20 %", detail: "", resultat: "20 %", debut: "", fin: "", citation: "économisé 20 %" },
    ],
    precisions: [{ element: `E-${poste}`, detail: "Équipe de 4 personnes", citation: "avec 4 personnes" }],
    question: "Comment as-tu constaté le résultat ?", pourquoi: "Le résultat n'est pas encore prouvé.",
    appuis: [{ source: "réponse", passage: "livré en 6 mois" }, { source: "réponse", passage: "inventé de toutes pièces" }],
    suffisant: false,
  };
  const recu = [];
  const { bilan } = await P.repondre(donnees, reponse, executerFaux(tour, recu));
  assert.match(recu[0].message, /<derniere_reponse>\nJ'ai conduit/);
  assert.deepEqual(bilan.ajoutes, ["Projet Atlas", "Livré Atlas en 6 mois"]);
  assert.deepEqual(bilan.ecartes, ["Économisé 20 %"]);
  assert.equal(P.element(pc, poste).detail, "Équipe de 4 personnes");
  const atlas = pc.elements.find((e) => e.titre === "Projet Atlas");
  assert.equal(pc.elements.find((e) => e.titre === "Livré Atlas en 6 mois").parent, atlas.id);
  const suite = P.etatEntretien(pc);
  const derniere = suite.echanges[suite.echanges.length - 1];
  assert.equal(derniere.question, "Comment as-tu constaté le résultat ?");
  assert.equal(derniere.appui.appuis.length, 1);       // le passage introuvable est écarté

  await P.repondre(donnees, "Par le client.", executerFaux({ ...tour, ajouts: [], precisions: [], question: "", appuis: [], suffisant: true }));
  assert.equal(P.element(pc, poste).approfondi, true);
  assert.equal(P.etatEntretien(pc).element, null);
  await assert.rejects(P.repondre(donnees, "encore", executerFaux(tour)), /terminé/);
  P.reprendre(pc, poste);
  assert.equal(P.etatEntretien(pc).element.id, poste);
  P.passer(pc);
  assert.equal(P.etatEntretien(pc).element, null);
});

test("une réponse vide n'appelle pas l'IA ; un échec de l'IA ne garde rien", async () => {
  const donnees = { parcours: P.parcoursVide() };
  P.ajouter(donnees.parcours, "poste", "Poste");
  await assert.rejects(P.repondre(donnees, "  ", async () => assert.fail()), /vide/);
  const avant = JSON.stringify(donnees);
  P.etatEntretien(donnees.parcours);
  const instantane = JSON.stringify(donnees);
  await assert.rejects(P.repondre(donnees, "réponse", async () => { throw new Error("réseau"); }));
  assert.equal(JSON.stringify(donnees), instantane);
  assert.ok(avant.length <= instantane.length);
});

test("ajout à la main : un poste entre en entretien, sauf si on ne le veut pas", () => {
  const pc = P.parcoursVide();
  const a = P.ajouterALaMain(pc, "poste", { titre: "Poste A", organisation: "X" });
  assert.equal(P.etatEntretien(pc).element.id, a);
  const b = P.ajouterALaMain(pc, "engagement", { titre: "Bénévole" }, { entretien: false });
  assert.equal(P.element(pc, b).approfondi, true);
  assert.deepEqual(P.champsAjout("langue").map((c) => c.nom), ["titre", "detail"]);
  assert.deepEqual(P.champsAjout("inconnu"), []);
});

test("export puis import : la base revient, parents compris ; un fichier étranger est refusé", () => {
  const pc = P.parcoursVide();
  const p = P.ajouter(pc, "poste", "Poste", { debut: "2020" });
  P.ajouter(pc, "realisation", "Fait", { parent: p });
  pc.documents.push({ id: 99, nom: "cv", texte: "texte", importe_le: "2026-01-01" });
  const autre = P.parcoursVide();
  assert.equal(P.importerExport(autre, P.exporter(pc)), 2);
  const r = autre.elements.find((e) => e.titre === "Fait");
  assert.equal(P.element(autre, r.parent).titre, "Poste");
  assert.equal(autre.documents.length, 1);
  assert.equal(P.importerExport(autre, P.exporter(pc), true), 2);
  assert.equal(autre.elements.length, 2);
  assert.throws(() => P.importerExport(autre, '{"format":"autre"}'), P.ParcoursInvalide);
  assert.throws(() => P.importerExport(autre, "pas du json"), P.ParcoursInvalide);
});

test("l'archive d'un Word se lit, fichiers stockés ou compressés", async () => {
  const enc = new TextEncoder();
  const fichiers = [["word/document.xml", enc.encode("<w:document>Bonjour</w:document>"), 8], ["a.txt", enc.encode("brut"), 0]];
  const locaux = [];
  const centraux = [];
  let decalage = 0;
  for (const [nom, contenu, methode] of fichiers) {
    const donnees = methode === 8 ? new Uint8Array(deflateRawSync(contenu)) : contenu;
    const n = enc.encode(nom);
    const l = new Uint8Array(30 + n.length + donnees.length);
    const v = new DataView(l.buffer);
    v.setUint32(0, 0x04034b50, true); v.setUint16(8, methode, true); v.setUint32(18, donnees.length, true);
    v.setUint32(22, contenu.length, true); v.setUint16(26, n.length, true);
    l.set(n, 30); l.set(donnees, 30 + n.length);
    const c = new Uint8Array(46 + n.length);
    const w = new DataView(c.buffer);
    w.setUint32(0, 0x02014b50, true); w.setUint16(10, methode, true); w.setUint32(20, donnees.length, true);
    w.setUint32(24, contenu.length, true); w.setUint16(28, n.length, true); w.setUint32(42, decalage, true);
    c.set(n, 46);
    locaux.push(l); centraux.push(c); decalage += l.length;
  }
  const tailleCentral = centraux.reduce((s, c) => s + c.length, 0);
  const fin = new Uint8Array(22);
  const f = new DataView(fin.buffer);
  f.setUint32(0, 0x06054b50, true); f.setUint16(8, 2, true); f.setUint16(10, 2, true); f.setUint32(12, tailleCentral, true); f.setUint32(16, decalage, true);
  const tout = new Uint8Array(decalage + tailleCentral + 22);
  let p = 0;
  for (const x of [...locaux, ...centraux, fin]) { tout.set(x, p); p += x.length; }
  const zip = lireZip(tout);
  assert.equal(new TextDecoder().decode(await zip["word/document.xml"]()), "<w:document>Bonjour</w:document>");
  assert.equal(new TextDecoder().decode(await zip["a.txt"]()), "brut");
  assert.throws(() => lireZip(new Uint8Array(30)), /archive/);
});
