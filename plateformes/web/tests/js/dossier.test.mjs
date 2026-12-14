// La note d'une annonce, le dossier de candidature et son Word, avec une IA simulée.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import * as E from "../../public/js/evaluation.js";
import * as D from "../../public/js/dossier.js";
import { conformer } from "../../public/js/moteur.js";
import { corpsWord, crc32, ecrireZip, nomFichier, remplirModele } from "../../public/js/word.js";
import { lireZip } from "../../public/js/lecture.js";

const PARCOURS = { elements: [{ id: 1, genre: "poste", titre: "Cheffe de projet", organisation: "Exemple SA", debut: "01.2020", fin: "", detail: "", citation: "Cheffe de projet", source: "cv" }], echanges: [], documents: [], suivant: 2 };

function donnees() {
  return {
    profil: {
      identite: { prenom: "Alex", nom: "Martin", ville: "Lausanne", civilite: "Madame" },
      recherche: { cantons: ["VD"], niveau: "Senior", postes: [{ intitule: "Product Owner", variantes: [] }] },
      evaluation: { criteres: { trajet: "45", teletravail: "2", contrats: ["cdi"] }, angles: ["Bâtisseuse", "Pilote"] },
    },
    parcours: structuredClone(PARCOURS),
    annonces: [{ empreinte: "e1", entreprise: "Exemple SA", titre: "Product Owner", lieu: "Lausanne VD", statut: "nouvelle", texte: "Nous cherchons un·e Product Owner.", texte_origine: "plateforme", langue: "fr" }],
  };
}

const REPONSE = (g, p, extra = {}) => ({
  perimetre: "dans", perimetre_motif: "Product Owner, le poste visé.", note_globale: g, adequation_profil: p,
  pour: ["a", "b", "c", "d"], contre: [" ", "x"], arbitrage: " À voir. ", angle: "Pilote", resume: "Bon profil.",
  criteres: [{ critere: "trajet", etat: "ok", note: "Lausanne." }], exigences: [{ exigence: "Scrum", couverture: "oui", categorie: "competences", appui: "E-1" }],
  categories: [{ categorie: "langues", demande: false, note: 70, synthese: "", atouts: ["x"], ecarts: [] },
    { categorie: "competences", demande: true, note: 130, synthese: " ok ", atouts: ["1", "2", "3", "4", "5"], ecarts: [] },
    { categorie: "competences", demande: true, note: 10, synthese: "doublon", atouts: [], ecarts: [] }],
  alertes: [], ...extra,
});

test("avis : mêmes seuils qu'evaluation.avis", () => {
  assert.equal(E.avis(70, 60).cle, "oui");
  assert.equal(E.avis(70, 60, [{ etat: "ko" }]).cle, "peut-etre");
  assert.equal(E.avis(45, 40).cle, "peut-etre");
  assert.equal(E.avis(20, 65).cle, "peut-etre");
  assert.equal(E.avis(20, 30).cle, "non");
  assert.equal(E.avis(80, 40).divergence, true);
});

test("critères du profil en phrases, comme profil.lignes_criteres", () => {
  assert.deepEqual(E.lignesCriteres({ trajet: "45", teletravail: "5", taux_min: 80, contrats: ["cdi"], encadrement: "non", deplacements: "occasionnels" }), [
    "trajet : 45 minutes au plus", "télétravail : entièrement à distance", "taux d'activité : 80 à 100 %",
    "contrat : durée indéterminée seulement", "encadrement : pas d'équipe à encadrer", "déplacements : occasionnels seulement"]);
  assert.deepEqual(E.lignesCriteres(null), []);
  assert.equal(E.region({ recherche: { cantons: ["VD", "GE"] } }), "Suisse romande");
  assert.equal(E.region({ recherche: { cantons: ["ZH", "VD"] } }), "Suisse");
});

test("consigne : prénom, postes, critères ; aucun montant de salaire", () => {
  const c = E.consigne(donnees());
  assert.match(c, /pour Alex, qui cherche un poste senior en Suisse romande\. Postes visés : Product Owner\./);
  assert.match(c, /chacun des trois critères \(trajet : 45 minutes au plus, télétravail : 2 jours par semaine au moins, contrat : durée indéterminée seulement\)/);
  assert.doesNotMatch(c + JSON.stringify(E.schema(donnees().profil)), /salaire|CHF/i);
  assert.doesNotMatch(c, /%\(/);
});

test("évaluer : réponse mise en forme, avis non → rangée dans les non (passe 2), statut déjà tranché intact", async () => {
  const d = donnees();
  const appels = [];
  const exec = async (t) => {
    appels.push(t);
    return { objet: conformer(t.schema, REPONSE(20, 30)), modele: "m" };
  };
  const { ev, ecartee } = await E.evaluer(d, "e1", exec);
  assert.equal(ecartee, true);
  const f = d.annonces[0];
  assert.equal(f.statut, "C");
  assert.equal(f.passe_ecart, 2);
  assert.ok(f.limite);
  assert.equal(ev.pour.length, 3);
  assert.deepEqual(ev.contre, ["x"]);
  assert.equal(ev.arbitrage, "À voir.");
  assert.deepEqual(ev.categories.map((c) => [c.categorie, c.note, c.atouts.length]), [["competences", 100, 4], ["langues", 0, 0]]);
  assert.match(appels[0].message, /^<annonce>\nEntreprise : Exemple SA/);
  assert.match(appels[0].contexte, /# Parcours/);
  assert.ok(f.evaluation.empreinte_entree);
  // Une annonce déjà gardée n'est jamais écartée par l'IA.
  d.annonces[0].statut = "retenue";
  const r = await E.evaluer(d, "e1", exec);
  assert.equal(r.ecartee, false);
  assert.equal(d.annonces[0].statut, "retenue");
});

test("évaluer : sans parcours ni texte, refus clair ; à évaluer = sans note à jour", async () => {
  const d = donnees();
  d.parcours = { elements: [] };
  await assert.rejects(E.evaluer(d, "e1", async () => ({})), E.EvaluationImpossible);
  assert.deepEqual(await E.aEvaluer(d), []);
  const d2 = donnees();
  assert.equal((await E.aEvaluer(d2)).length, 1);
  d2.annonces[0].texte = "";
  await assert.rejects(E.evaluer(d2, "e1", async () => ({})), E.EvaluationImpossible);
});

test("dossier : trois pièces, chacune avec les précédentes ; consignes du bureau remplies", async () => {
  const d = donnees();
  const messages = [];
  const exec = async (t) => {
    messages.push(t);
    const piece = /Écris (\w+)\.md/.exec(t.message)[1];
    return { objet: { texte: piece === "CV" ? "```markdown\n# Alex Martin\n## Product Owner\nLausanne | {EMAIL}\n## Profil\nDix ans — de **pilotage**.\n```" : `${piece} : texte assez long pour passer le contrôle de longueur.` } };
  };
  const dos = await D.produire(d, "e1", exec);
  assert.deepEqual(Object.keys(dos.pieces), ["analyse", "cv", "lettre"]);
  assert.match(dos.pieces.cv, /^# Alex Martin\n/);
  assert.doesNotMatch(dos.pieces.cv, /—|```/);
  assert.equal(messages.length, 3);
  assert.match(messages[2].message, /<analyse\.md>[\s\S]*<cv\.md>/);
  assert.match(messages[0].consigne, /Accord au féminin/);
  assert.match(messages[0].contexte, /<document nom="Candidature ciblée\.md">/);
  assert.doesNotMatch(messages.map((m) => m.consigne + m.message).join(""), /%\(|salaire|Envoi\.md/);
  assert.match(messages[2].message, /« Lausanne, le 26 octobre 2026 »/);
});

test("dossier : une pièce vide arrête tout, sans rien écrire", async () => {
  const d = donnees();
  await assert.rejects(D.produire(d, "e1", async () => ({ objet: { texte: " " } })), D.DossierImpossible);
  assert.equal(d.annonces[0].dossier, undefined);
});

test("formater : gabarits Python", () => {
  assert.equal(D.formater("%(a)s et %(n)d %%", { a: "x", n: 2 }), "x et 2 %");
});

test("Word : corps du document, gras, puces, titre du poste, XML échappé", () => {
  const xml = corpsWord("# Alex\n## Product Owner\n## Expérience\n- **Scrum** & <tests>\ntexte\u0001", "cv");
  assert.match(xml, /<w:pStyle w:val="Title"\/>.*Alex/);
  assert.match(xml, /w:val="Heading1"\/><w:pBdr><w:bottom w:val="nil"\/><\/w:pBdr>/);
  assert.equal((xml.match(/<w:pBdr>/g) || []).length, 1);
  assert.match(xml, /<w:b\/><\/w:rPr><w:t xml:space="preserve">Scrum<\/w:t>/);
  assert.match(xml, /• /);
  assert.match(xml, /&amp; &lt;tests&gt;/);
  assert.doesNotMatch(xml, /\u0001/);
  assert.doesNotMatch(corpsWord("note de travail\n---\nMadame,", "lettre"), /note de travail/);
});

test("Word : archive valide, relue par le lecteur de ZIP", async () => {
  assert.equal(crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
  const zip = ecrireZip([["a.txt", new TextEncoder().encode("bonjour")]]);
  const relu = lireZip(zip);
  assert.equal(new TextDecoder().decode(await relu["a.txt"]()), "bonjour");
  const modele = new Uint8Array(readFileSync(new URL("../../public/modeles/CV.docx", import.meta.url)));
  const docx = await remplirModele(modele, "# Alex Martin\n## Product Owner\n- Une puce", "cv");
  const fichiers = lireZip(docx);
  assert.ok(fichiers["word/styles.xml"]);
  const xml = new TextDecoder().decode(await fichiers["word/document.xml"]());
  assert.match(xml, /<w:body><w:p>.*Alex Martin.*<w:sectPr/);
  assert.equal(nomFichier({ prenom: "Zoé", nom: "Müller" }, { entreprise: "Exemple SA", titre: "Product Owner (H/F)" }, "cv"), "Zoe-Muller-CV-Exemple-Product-Owner-H-F.docx");
});
