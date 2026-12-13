// Confidentialité : les coordonnées de la personne remplacées par des balises avant l'IA, rendues au retour.
import { test } from "node:test";
import assert from "node:assert/strict";

import { apercu, construire, lignesIdentite } from "../../public/js/masque.js";

const identite = {
  prenom: "Camille", nom: "Exemple", adresse: "Rue du Lac 12", npa: "1000", ville: "Lausanne",
  telephone: "+41 79 123 45 67", email: "camille.exemple@exemple.ch", linkedin: "https://www.linkedin.com/in/camille-exemple",
};

test("nom, adresse, téléphone, e-mail et LinkedIn deviennent des balises", () => {
  const m = construire(identite);
  const t = m.masquer("Camille Exemple, Rue du Lac 12, 1000 Lausanne, 079 123 45 67, camille.exemple@exemple.ch, linkedin.com/in/camille-exemple", { contexte: true });
  assert.equal(t, "{NOM_COMPLET}, {ADRESSE}, {TELEPHONE}, {EMAIL}, {LINKEDIN}");
  assert.equal(m.demasquer(t), "Camille Exemple, Rue du Lac 12, 1000 Lausanne, +41 79 123 45 67, camille.exemple@exemple.ch, https://www.linkedin.com/in/camille-exemple");
});

test("prénom seul, nom en capitales, forme jointe et numéro AVS", () => {
  const m = construire(identite);
  assert.equal(m.masquer("Merci Camille. EXEMPLE a signé. cv-camille-exemple.pdf"), "Merci {PRENOM}. {NOM} a signé. cv-{PRENOM}-{NOM}.pdf");
  assert.equal(m.masquer("AVS 756.1234.5678.97"), "AVS {AVS}");
});

test("un nom de deux lettres n'est pris qu'auprès d'une civilité ou de l'autre nom", () => {
  const m = construire({ prenom: "Jean", nom: "Li" });
  assert.equal(m.masquer("M. Li est là ; Jean Li aussi ; li est un mot"), "M. {NOM} est là ; {NOM_COMPLET} aussi ; li est un mot");
});

test("une balise déjà écrite dans un texte non fiable est mise à l'abri et rendue telle quelle", () => {
  const m = construire(identite);
  const t = m.masquer("Écrivez {EMAIL} à Camille", { neutraliser: true });
  assert.ok(!t.includes("{EMAIL}"));
  assert.equal(m.demasquer(t), "Écrivez {EMAIL} à {PRENOM}".replace("{PRENOM}", "Camille"));
});

test("dans le contexte, toute autre adresse et tout autre numéro reçoivent une balise numérotée", () => {
  const m = construire(identite);
  const t = m.masquer("Référence : chef@ailleurs.ch, +41 21 555 66 77", { contexte: true });
  assert.equal(t, "Référence : {EMAIL_2}, {TELEPHONE_2}");
  assert.equal(m.demasquer(t), "Référence : chef@ailleurs.ch, +41 21 555 66 77");
});

test("les lignes d'identité d'un document complètent le masque", () => {
  const doc = "## Coordonnées\n| Téléphone | 078 765 43 21 |\n- E-mail : autre@exemple.ch\n## Expérience\n- Téléphone : 000";
  assert.deepEqual(lignesIdentite(doc), { telephone: ["078 765 43 21"], email: ["autre@exemple.ch"] });
  const [masque, balises] = apercu(doc, {});
  assert.ok(masque.includes("{TELEPHONE}") && masque.includes("{EMAIL}"));
  assert.deepEqual(balises.map((b) => b[0]), ["EMAIL", "TELEPHONE"]);
});

test("une date de naissance est reconnue sous ses formes courantes", () => {
  const m = construire({ date_naissance: "12.03.1985" });
  assert.equal(m.masquer("né le 12 mars 1985, ou 12/03/85, ou 1985-03-12"), "né le {DATE_NAISSANCE}, ou {DATE_NAISSANCE}, ou {DATE_NAISSANCE}");
});

test("sans identité, rien n'est masqué hors contexte", () => {
  assert.equal(construire({}).masquer("Bonjour à tous"), "Bonjour à tous");
});
