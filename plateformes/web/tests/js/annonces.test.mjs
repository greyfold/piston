// Les annonces dans le navigateur : empreinte, texte, pré-tri, ingestion, décisions et recherche par le relais.
// Les valeurs attendues viennent du code de l'app de bureau (fingerprint.py, sources/base.py, prefilter.py).
import { test } from "node:test";
import assert from "node:assert/strict";

import * as A from "../../public/js/annonces.js";

const PROFIL = { recherche: { cantons: ["VD", "GE"], postes: [{ intitule: "Product Owner", variantes: ["Chef de projet"] }] } };

test("empreinte identique à fingerprint.py", async () => {
  assert.equal(await A.empreinte("Exemple SA", "Chef·fe de projet digital (H/F) 80-100%"), "a906340ea3fd");
  assert.equal(await A.empreinte("Société Générale", "Responsable Produit"), "134c7b54e350");
});

test("HTML d'une annonce en texte structuré, comme html_vers_texte", () => {
  assert.equal(A.htmlVersTexte("<h2>Ton rôle</h2><p>Tu <b>pilotes</b> &amp; tu&nbsp;livres.</p><ul><li>Un</li><li>Deux</li></ul><script>alert(1)</script>"),
    "### Ton rôle\n\nTu **pilotes** & tu livres.\n\n- Un\n\n- Deux");
  assert.equal(A.htmlVersTexte(""), "");
});

test("motif des familles identique à profil.familles_en_motif", () => {
  const ps = A.postes(PROFIL);
  assert.equal(A.famillesEnMotif(A.motsPostes(ps)),
    "\\b(product(?:s|e|es|aux|ale|ales)?|owner(?:s|e|es|aux|ale|ales)?)\\b|(?=.*\\bchef\\b)(?=.*\\bprojet\\b)");
});

test("pré-tri : mêmes décisions que prefilter.evaluer", () => {
  const r = A.reglesEffectives(PROFIL);
  const cas = [
    [{ titre: "Product Owner Senior", texte: "Nous cherchons. Allemand courant indispensable.", canton: "VD" }, "allemand-exige"],
    [{ titre: "Product Owner", texte: "Mission de 6 mois, contrat à durée déterminée.", canton: "VD" }, "contrat-cdd"],
    [{ titre: "Product Owner", texte: "CDD de 2 ans renouvelable.", canton: "VD" }, null],
    [{ titre: "Chef de projet IT", texte: "Poste fixe.", canton: "ZH" }, "canton"],
    [{ titre: "Chef de projet IT", texte: "Poste fixe.", canton: "GE", taux_max: 60 }, "taux"],
    [{ titre: "Cheffe de cuisine", texte: "Poste fixe.", canton: "VD" }, "hors-familles"],
    [{ titre: "Stagiaire product owner", texte: "", canton: "VD" }, "niveau-junior"],
    [{ titre: "Projektleiter (m/w/d)", texte: "", canton: "VD" }, "titre-allemand"],
    [{ titre: "Product Owner", texte: "German B2 is an asset.", canton: "VD" }, null],
    [{ titre: "Product Owner", texte: "Poste fixe.", canton: "VD", entreprise: "Adecco" }, "employeur-regie"],
  ];
  for (const [f, attendu] of cas) {
    const regle = A.evaluer({ entreprise: "Exemple", ...f }, r);
    assert.equal(regle ? regle.id : null, attendu, f.titre + " · " + f.texte);
  }
});

test("pré-tri : une règle désactivée par le profil n'écarte plus, les mots exclus s'ajoutent", () => {
  const p = structuredClone(PROFIL);
  p.exclusions = { desactivees: ["employeur-regie"], mots_titre: ["owner senior"] };
  const r = A.reglesEffectives(p);
  assert.equal(A.evaluer({ entreprise: "Adecco", titre: "Product Owner", texte: "", canton: "VD" }, r), null);
  assert.equal(A.evaluer({ entreprise: "X", titre: "Product Owner Senior", texte: "", canton: "VD" }, r).id, "titre-profil");
});

test("langue : allemand reconnu sur un texte assez long, null sinon", () => {
  const de = "Wir sind ein Unternehmen und suchen für unsere Abteilung eine Person mit Erfahrung. ".repeat(6);
  assert.equal(A.langue(de), "de");
  assert.equal(A.langue("Bonjour"), null);
});

const brut = (id, titre, texte = "extrait", extra = {}) => ({
  source: "jobup", id_source: id, entreprise: "Exemple SA", titre, lieu: "Lausanne VD", canton: "VD", url: `https://www.jobup.ch/x/${id}`,
  texte, requetes: ["Product Owner"], publiee_le: "2026-12-01", ...extra,
});

test("ingestion : une annonce vue ne revient jamais, même sur un autre site", async () => {
  const liste = [];
  let b = await A.ingerer(liste, [brut("1", "Product Owner (H/F)")]);
  assert.equal(b.nouvelles.length, 1);
  b = await A.ingerer(liste, [{ ...brut("9", "Product Owner"), source: "jobs-ch" }]);
  assert.equal(b.nouvelles.length, 0);
  assert.equal(liste.length, 1);
  assert.deepEqual(liste[0].sources, ["jobup", "jobs-ch"]);
  assert.equal(liste[0].occurrences, 2);
  // Le texte complet remplace l'extrait.
  await A.ingerer(liste, [brut("1", "Product Owner (H/F)", "texte complet", { detail_charge: true })]);
  assert.equal(liste[0].texte, "texte complet");
  assert.equal(liste[0].texte_origine, "plateforme");
  // Sans intitulé : ignorée.
  b = await A.ingerer(liste, [brut("2", "  ")]);
  assert.equal(b.nouvelles.length + b.revues.length, 0);
});

test("ingestion : une annonce expirée qui réapparaît repasse à trancher", async () => {
  const liste = [];
  await A.ingerer(liste, [brut("1", "Product Owner")]);
  liste[0].statut = "expiree";
  const b = await A.ingerer(liste, [brut("1", "Product Owner")]);
  assert.deepEqual(b.reapparues, [liste[0].empreinte]);
  assert.equal(liste[0].statut, "nouvelle");
});

test("décisions et ajout à la main", async () => {
  const liste = [];
  await assert.rejects(A.ajouterALaMain(liste, { titre: "", entreprise: "X" }), A.RouteCassee);
  await assert.rejects(A.ajouterALaMain(liste, { titre: "PO", entreprise: "X", url: "javascript:alert(1)" }), A.RouteCassee);
  const f = await A.ajouterALaMain(liste, { titre: "Product Owner", entreprise: "Exemple", texte: "Le poste.", url: "https://exemple.ch/poste" });
  assert.equal(f.statut, "nouvelle");
  A.decider(liste, f.empreinte, "go", { raisons: ["angle fort"], note: "  très   bien  " });
  assert.equal(f.statut, "retenue");
  assert.equal(f.raison_note, "très bien");
  A.decider(liste, f.empreinte, "candidature");
  assert.equal(f.statut, "candidature");
  assert.ok(f.postulee_le);
  assert.throws(() => A.decider(liste, f.empreinte, "inconnue"), A.RouteCassee);
  assert.throws(() => A.decider(liste, "absente", "go"), A.RouteCassee);
});

test("alléger : le texte d'une écartée n'est pas gardé, les plus anciennes écartées sont oubliées", () => {
  const liste = Array.from({ length: A.ANNONCES_MAX + 5 }, (_, i) => ({
    empreinte: `e${i}`, statut: i < 10 ? "C" : "nouvelle", texte: "x", revue_le: `2026-01-${String(1 + (i % 28)).padStart(2, "0")}`,
  }));
  const r = A.alleger(liste);
  assert.equal(r.length, A.ANNONCES_MAX);
  assert.ok(r.every((f) => f.statut !== "C" || f.texte === ""));
});

test("fenêtre de recherche entre 2 et 14 jours", () => {
  assert.equal(A.fenetre(null), 14);
  assert.equal(A.fenetre(new Date().toISOString()), 2);
  assert.equal(A.fenetre(new Date(Date.now() - 5 * 86400000).toISOString()), 6);
  assert.equal(A.fenetre("2020-01-01T00:00:00Z"), 14);
});

test("recherche complète par un relais simulé : Job-Room et jobup, doublons, pré-tri, erreurs signalées", async () => {
  const appels = [];
  const relayer = async (methode, url, json) => {
    appels.push([methode, url.split("?")[0], json]);
    if (url.includes("job-room.ch") && url.includes("_search")) {
      return [
        { jobAdvertisement: { id: "jr1", createdTime: "2026-12-10T08:00:00", jobContent: {
          jobDescriptions: [{ title: "Product <em>Owner</em>", description: "Extrait" }], company: { name: "Exemple SA" },
          location: { city: "Lausanne", cantonCode: "VD" }, employment: { workloadPercentageMin: 80, workloadPercentageMax: 100, permanent: true } } } },
        { jobAdvertisement: { id: "jr2", jobContent: { jobDescriptions: [{ title: "Product Owner", description: "x" }], company: { name: "jobup" } } } },
        { jobAdvertisement: { id: "jr3", jobContent: { jobDescriptions: [{ title: "Cheffe de cuisine", description: "x" }], company: { name: "Auberge" }, location: { cantonCode: "VD" } } } },
      ];
    }
    if (url.includes("job-room.ch")) {
      return { id: "jr1", jobContent: { jobDescriptions: [{ title: "Product Owner", description: "Texte complet de l'annonce" }], company: { name: "Exemple SA" } } };
    }
    if (url.includes("jobs.ch")) throw new A.RouteCassee("GET jobs.ch → HTTP 503");
    if (url.includes("/search/job/")) return { job_id: "u1", title: "Product Owner", company_name: "Exemple SA", template_text: "<p>Texte jobup</p>" };
    return { documents: [{ job_id: "u1", title: "Product Owner", company_name: "Exemple SA", place: "Lausanne", locations: [{ cantonCode: "VD" }], initial_publication_date: new Date().toISOString(), preview: "aperçu" }], num_pages: 1 };
  };
  const donnees = { profil: structuredClone(PROFIL) };
  const r = await A.rechercher(donnees, relayer);
  // jr1 et u1 sont la même annonce (même employeur, même intitulé) ; jr2 vient de jobup par Job-Room ; jr3 est hors des postes.
  assert.equal(donnees.annonces.length, 2);
  const po = donnees.annonces.find((f) => f.titre === "Product Owner");
  assert.deepEqual(po.sources.sort(), ["job-room", "jobup"]);
  assert.equal(po.statut, "nouvelle");
  assert.equal(donnees.annonces.find((f) => f.titre === "Cheffe de cuisine").statut, "C");
  assert.equal(r.a_trier, 1);
  assert.ok(r.erreurs.some((e) => e.startsWith("jobs-ch")));
  assert.ok(donnees.recherche.derniere);
  // Job-Room : page et taille dans l'adresse, mots-clés et cantons dans le corps.
  const jr = appels.find(([m, u]) => m === "POST" && u.endsWith("_search"));
  assert.deepEqual(jr[2], { keywords: ["Product Owner"], cantonCodes: ["VD", "GE"], onlineSince: 14 });
  // Les cantons par leur nom pour jobup.
  assert.ok(appels.some(([, u]) => u === "https://www.jobup.ch/api/v1/public/search"));
});

test("recherche impossible sans postes ni cantons", async () => {
  await assert.rejects(A.rechercher({ profil: {} }, async () => []), A.RouteCassee);
});
