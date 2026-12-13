// « Ma recherche » : les mêmes formes et les mêmes contrôles que profil.enregistrer de l'app de bureau.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  DEF, ProfilInvalide, convertir, decomposerTelephone, enregistrerEtape, etape, etapesACompleter, lire, moisAnnee,
  normaliserCriteres, normaliserPostes, poser, retirer, sansMontants, valeurChamp,
} from "../../public/js/profil.js";

const formulaire = (paires) => {
  const f = new FormData();
  for (const [k, v] of paires) f.append(k, v);
  return f;
};
const champ = (cle) => DEF.etapes.flatMap((e) => e.champs).find((c) => c.cle === cle);

test("la définition exportée reprend les étapes du bureau, sans les champs de formulaire", () => {
  assert.deepEqual(DEF.etapes.map((e) => e.id), ["identite", "recherche", "pretri", "criteres", "formation", "certifications", "langues", "objectifs"]);
  const cles = DEF.etapes.flatMap((e) => e.champs.map((c) => c.cle));
  assert.ok(!cles.includes("identite.date_naissance") && !cles.includes("identite.nationalite"));
  assert.ok(DEF.cantons.some(([k]) => k === "VS"));
  assert.equal(DEF.indicatifs.CH, "41");
  assert.ok(DEF.icones.suivant.startsWith("<path"));
  // Aucun texte propre à l'ordinateur dans ce qui s'affiche sur le web.
  const textes = JSON.stringify(DEF.etapes) + JSON.stringify(DEF.criteres);
  assert.doesNotMatch(textes, /ton (PC|Mac|ordinateur)|passage du matin|tri du matin|machine virtuelle/);
});

test("lire, poser et retirer suivent les clés pointées et nettoient les dictionnaires vides", () => {
  const p = {};
  poser(p, "identite.prenom", "Alex");
  assert.equal(lire(p, "identite.prenom"), "Alex");
  assert.equal(lire(p, "identite.nom", "?"), "?");
  retirer(p, "identite.prenom");
  assert.deepEqual(p, {});
  retirer(p, "absent.tout.a.fait");
});

test("identité : obligatoires, e-mail, téléphone normalisé, LinkedIn réduit à la fin de l'adresse", () => {
  assert.throws(() => enregistrerEtape({}, "identite", formulaire([])),
    (e) => e instanceof ProfilInvalide && /Prénom : obligatoire.*E-mail : obligatoire/.test(e.message));
  assert.throws(() => enregistrerEtape({}, "identite", formulaire([
    ["identite.prenom", "Alex"], ["identite.nom", "Exemple"], ["identite.ville", "Sion"], ["identite.email", "non"],
  ])), /E-mail : adresse invalide/);
  const p = enregistrerEtape({ autre: 1 }, "identite", formulaire([
    ["identite.prenom", "  Alex  "], ["identite.nom", "Exemple"], ["identite.ville", "Sion"], ["identite.email", "a@b.ch"],
    ["identite.telephone", "079 123 45 67"], ["identite.linkedin", "https://ch.linkedin.com/in/alex-exemple/?x=1"],
    ["identite.site", "exemple.ch"], ["identite.civilite", ""],
  ]));
  assert.equal(p.autre, 1);
  assert.equal(p.identite.prenom, "Alex");
  assert.equal(p.identite.telephone, "+41 791234567");
  assert.equal(p.identite.linkedin, "https://www.linkedin.com/in/alex-exemple");
  assert.equal(p.identite.site, "https://exemple.ch");
  assert.ok(!("civilite" in p.identite));
  assert.equal(valeurChamp(p, champ("identite.linkedin")), "alex-exemple");
});

test("une civilité hors liste est refusée", () => {
  assert.throws(() => convertir(champ("identite.civilite"), "Docteur"), /choisir dans la liste/);
});

test("le téléphone enregistré se redécompose en pays et chiffres", () => {
  assert.deepEqual(decomposerTelephone("+41 79 123 45 67"), { pays: "CH", numero: "791234567" });
  assert.deepEqual(decomposerTelephone("+33 6 12 34 56 78"), { pays: "FR", numero: "612345678" });
  assert.equal(decomposerTelephone("+1 415 555 0100").pays, "US");
  assert.deepEqual(decomposerTelephone(""), { pays: "CH", numero: "" });
});

test("recherche : cantons vérifiés, postes dédoublonnés d'une ligne à l'autre", () => {
  assert.throws(() => convertir(champ("recherche.cantons"), ["XX"]), /n'est pas une abréviation de canton/);
  const p = enregistrerEtape({}, "recherche", formulaire([
    ["recherche.cantons", "vs"], ["recherche.cantons", "VD"], ["recherche.cantons", "VS"],
    ["recherche.postes.intitule", "Chef de projet"], ["recherche.postes.variantes", "Responsable de projet, chef de projet"],
    ["recherche.postes.intitule", "CHEF DE PROJET"], ["recherche.postes.variantes", ""],
    ["recherche.postes.intitule", ""], ["recherche.postes.variantes", ""],
    ["recherche.entreprises", "Exemple SA"], ["recherche.entreprises", ""],
  ]));
  assert.deepEqual(p.recherche.cantons, ["VS", "VD"]);
  assert.deepEqual(p.recherche.postes, [{ intitule: "Chef de projet", variantes: ["Responsable de projet"] }]);
  assert.deepEqual(p.recherche.entreprises, ["Exemple SA"]);
  assert.ok(!("niveau" in p.recherche));
  assert.throws(() => enregistrerEtape({}, "recherche", formulaire([])), /Cantons : obligatoire ; Postes recherchés : obligatoire/);
});

test("normaliserPostes accepte une chaîne et ignore les postes vides", () => {
  assert.deepEqual(normaliserPostes(["Analyste", { intitule: " ", variantes: [] }]), [{ intitule: "Analyste", variantes: [] }]);
});

test("critères : choix vérifiés, taux bornés, listes depuis le champ d'ajout, montants retirés", () => {
  const p = enregistrerEtape({}, "criteres", formulaire([
    ["critere.trajet", "45"], ["critere.taux_min", "80"], ["critere.contrats", "cdi"], ["critere.contrats", "inconnu"],
    ["critere.secteurs_exclus.ajout", "tabac, armement;tabac"], ["critere.a_eviter", "un salaire sous CHF 90'000 et trop de réunions"],
  ]));
  const c = p.evaluation.criteres;
  assert.equal(c.trajet, "45");
  assert.equal(c.taux_min, 80);
  assert.equal(c.taux_max, 100);
  assert.deepEqual(c.secteurs_exclus, ["tabac", "armement"]);
  assert.doesNotMatch(c.a_eviter, /90|CHF/);
  assert.match(c.a_eviter, /trop de réunions/);
  assert.throws(() => normaliserCriteres({ trajet: "999" }), /choisir dans la liste/);
  assert.throws(() => normaliserCriteres({ taux_max: "80" }), /indique le minimum/);
  assert.throws(() => normaliserCriteres({ taux_min: "90", taux_max: "50" }), /le minimum avant le maximum/);
  assert.throws(() => normaliserCriteres({ heures_max: "abc" }), /un nombre entier/);
  assert.throws(() => enregistrerEtape({}, "criteres", formulaire([])), /Critères non négociables : obligatoire/);
});

test("sansMontants retire les montants, devise avant ou après", () => {
  assert.equal(sansMontants("au moins 120k CHF ou EUR 95'000, sinon rien"), "au moins ou sinon rien");
  assert.equal(sansMontants("3 jours de télétravail"), "3 jours de télétravail");
});

test("lignes : date en MM.AAAA, première colonne obligatoire, doublons retirés, langue alignée sur la liste", () => {
  assert.equal(moisAnnee("3/2024"), "03.2024");
  assert.equal(moisAnnee("2024-11"), "11.2024");
  assert.equal(moisAnnee("2020"), "2020");
  assert.equal(moisAnnee("13.2020"), null);
  const p = enregistrerEtape({}, "certifications", formulaire([
    ["dossier.certifications.titre", "Scrum Master"], ["dossier.certifications.organisme", "Scrum.org"], ["dossier.certifications.date", "3.2024"],
    ["dossier.certifications.titre", "scrum master"], ["dossier.certifications.organisme", "Autre"], ["dossier.certifications.date", ""],
  ]));
  assert.deepEqual(p.dossier.certifications, ["Scrum Master | Scrum.org | 03.2024"]);
  assert.throws(() => enregistrerEtape({}, "certifications", formulaire([
    ["dossier.certifications.titre", "X"], ["dossier.certifications.organisme", ""], ["dossier.certifications.date", "hier"],
  ])), /n'est pas une date MM.AAAA/);
  assert.throws(() => enregistrerEtape({}, "formation", formulaire([
    ["dossier.formations.titre", ""], ["dossier.formations.etablissement", "HES"], ["dossier.formations.date", ""],
  ])), /une ligne n'a pas de diplôme/);
  const l = enregistrerEtape({}, "langues", formulaire([
    ["dossier.langues.langue", "anglais"], ["dossier.langues.niveau", "Courant (C1)"], ["dossier.langues.attestation", "a | b"],
  ]));
  assert.deepEqual(l.dossier.langues, ["Anglais | Courant (C1) | a / b"]);
  assert.deepEqual(valeurChamp(l, champ("dossier.langues")), [["Anglais", "Courant (C1)", "a / b"]]);
});

test("objectifs : un nombre entier, et vide ou 0 ne garde rien", () => {
  assert.throws(() => enregistrerEtape({}, "objectifs", formulaire([["objectifs.semaine_min", "-2"]])), /un nombre entier/);
  const p = enregistrerEtape({ objectifs: { mois_min: 9 } }, "objectifs", formulaire([["objectifs.semaine_min", "3"], ["objectifs.mois_min", ""]]));
  assert.deepEqual(p.objectifs, { semaine_min: 3 });
  assert.deepEqual(enregistrerEtape(p, "objectifs", formulaire([["objectifs.semaine_min", "0"]])), {});
});

test("une étape inconnue est refusée, et le profil d'origine n'est jamais modifié", () => {
  assert.throws(() => enregistrerEtape({}, "absente", formulaire([])), /étape inconnue/);
  const origine = { identite: { prenom: "A" } };
  assert.throws(() => enregistrerEtape(origine, "identite", formulaire([["identite.prenom", ""]])));
  assert.deepEqual(origine, { identite: { prenom: "A" } });
  assert.equal(etape("absente"), null);
});

test("pré-tri : les règles décochées sont gardées comme dans l'app de bureau", () => {
  const ids = DEF.pretri.au_choix.flatMap(([, rs]) => rs.map((r) => r[0]));
  const cochees = ids.filter((i) => i !== "employeur-regie").map((i) => ["exclusions.regles", i]);
  let p = enregistrerEtape({}, "pretri", formulaire([...cochees, ["exclusions.mots_titre", "boulanger"]]));
  assert.deepEqual(p.exclusions.desactivees, ["employeur-regie"]);
  assert.deepEqual(p.exclusions.mots_titre, ["boulanger"]);
  assert.ok(!ids.includes("canton"));
  p = enregistrerEtape(p, "pretri", formulaire(ids.map((i) => ["exclusions.regles", i])));
  assert.equal(p.exclusions && p.exclusions.desactivees, undefined);
  // Aucun montant de salaire dans les règles exportées.
  assert.doesNotMatch(JSON.stringify(DEF.pretri), /salaire|CHF/i);
});

test("étapes à compléter : celles dont un champ obligatoire est vide", () => {
  assert.deepEqual(etapesACompleter({}), ["identite", "recherche", "criteres"]);
  const p = { identite: { prenom: "A", nom: "B", ville: "C", email: "a@b.ch" }, recherche: { cantons: ["VS"], postes: [{ intitule: "X", variantes: [] }] },
    evaluation: { criteres: { trajet: "45" } } };
  assert.deepEqual(etapesACompleter(p), []);
});
