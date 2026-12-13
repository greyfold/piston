// L'écran « Ton parcours » (parcours.html et reglages_parcours.html de l'app de bureau) : import du CV, entretien
// une question à la fois, puis la base, chaque élément dépliable pour être corrigé ou retiré.
// Tout par le DOM (textContent) : aucune donnée de la personne ne passe par innerHTML.

import { h, icone, entete } from "./vues.js";
import {
  arbre, CADRES, champsAjout, dans, etatEntretien, GENRES, progression,
} from "./parcours.js";
import { pret } from "./moteur.js";

const ORIGINES = { cv: "CV", entretien: "tes mots", saisie: "saisi", import: "importé" };
const dateFr = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("fr-CH");
};

function bandeauSansIa() {
  return h("div", { class: "bandeau attention" }, h("span", { class: "point" }),
    h("span", {}, "L'import du CV et l'entretien demandent ta clé d'IA. ", h("a", { href: "#/cles-ia" }, "Ajouter ma clé")));
}

/** Compositeur (Nexus AIComposer) : la saisie, l'envoi, l'avertissement et l'attente. */
function compositeur(placeholder, attente, detail, desactive) {
  return [
    h("div", { class: "compositeur" },
      h("label", { for: "reponse", class: "cache" }, "Ta réponse"),
      h("textarea", { id: "reponse", name: "reponse", rows: "3", required: true, disabled: desactive, placeholder,
        "aria-describedby": "reponse-raccourci reponse-avert" }),
      h("div", { class: "pied-compositeur" },
        h("div", { class: "gauche" }),
        h("div", { class: "droite" },
          h("span", { class: "raccourci", id: "reponse-raccourci" }, h("kbd", {}, "Ctrl"), h("kbd", {}, "↵"), " pour envoyer"),
          h("button", { class: "go envoyer", disabled: desactive }, "Répondre ", icone("envoyer"))))),
    h("p", { class: "avert-ia", id: "reponse-avert" }, "L'IA peut se tromper. Vérifie ce qu'elle range dans ta base."),
    h("div", { class: "statut-ia", "data-attente": true, role: "status", hidden: true },
      h("span", { class: "spinner", "aria-hidden": "true" }),
      h("div", {}, h("p", { class: "fort" }, attente), detail ? h("p", {}, detail) : null)),
  ];
}

/** Le fil des échanges (macro fil_entretien). */
function fil(echanges) {
  return h("ol", { class: "fil", "aria-label": "Échanges de l'entretien" }, echanges.map((x, i) => {
    const ap = x.appui;
    const dernier = i === echanges.length - 1 && x.reponse === null;
    return [
      h("li", { class: "message ia" + (dernier ? " courante" : "") },
        ap && ap.fixe ? h("span", { class: "badge-fixe" }, "Question de départ")
          : h("span", { class: "badge-ia" }, icone("modele"), "Question de l'IA"),
        h("p", {}, x.question),
        ap ? h("details", { class: "appuis" },
          h("summary", {}, icone("info"), h("span", {}, "Sur quoi s'appuie cette question"), icone("chevron", "icone chevron")),
          h("div", { class: "corps-appuis" },
            ap.pourquoi ? h("p", { class: "pourquoi" }, ap.pourquoi) : null,
            ap.appuis && ap.appuis.length ? h("dl", {}, ap.appuis.map((a) => h("div", {}, h("dt", {}, a.libelle), h("dd", {}, `« ${a.passage} »`))))
              : ap.fixe ? null : h("p", { class: "sans-appui" }, "Aucun passage cité n'a pu être retrouvé mot pour mot : vérifie la question toi-même."))) : null),
      x.reponse ? h("li", { class: "message moi" }, h("span", { class: "cache" }, "Ta réponse : "), h("p", {}, x.reponse)) : null,
    ];
  }));
}

function champ(id, libelle, nom, valeur, { long = false, exemple = "", requis = false } = {}) {
  return h("div", { class: "champ" },
    h("label", { for: id }, libelle, requis ? [" ", h("span", { class: "requis" }, "*")] : null),
    long ? h("textarea", { id, name: nom, rows: "3", placeholder: exemple || null }, valeur || "")
      : h("input", { type: "text", id, name: nom, value: valeur || "", placeholder: exemple || null, required: requis || null }));
}

/** Un nœud de l'arbre : dépliable, corrigeable, retirable. */
function noeud(n) {
  const fin = n.fin ? ` – ${n.fin}` : n.debut && CADRES.includes(n.genre) ? " – aujourd'hui" : "";
  const meta = [n.organisation, n.debut ? n.debut + fin : ""].filter(Boolean).join(" · ");
  const id = n.id;
  return h("li", { class: `noeud ${n.genre}`, id: `element-${id}` },
    h("details", {},
      h("summary", {},
        h("span", { class: "genre" }, GENRES[n.genre]),
        h("span", { class: "titre-el" }, n.titre),
        meta ? h("span", { class: "meta" }, meta) : null,
        h("span", { class: `origine ${n.origine}` }, ORIGINES[n.origine] || n.origine),
        CADRES.includes(n.genre) && n.approfondi ? h("span", { class: "approfondi", title: "Entretien fait" }, icone("fin")) : null),
      h("div", { class: "corps-el" },
        n.detail ? h("p", { class: "detail" }, n.detail) : null,
        n.resultat ? h("p", {}, h("b", {}, "Résultat :"), " ", n.resultat) : null,
        n.citation && n.origine !== "saisie" && n.citation !== n.titre ? h("blockquote", {}, `« ${n.citation} »`) : null,
        h("form", { class: "edition", dataset: { modifierElement: String(id) } },
          champ(`t${id}`, "Intitulé", "titre", n.titre, { requis: true }),
          CADRES.includes(n.genre) || n.genre === "formation" || n.genre === "certification"
            ? [champ(`o${id}`, "Organisation", "organisation", n.organisation), champ(`l${id}`, "Lieu", "lieu", n.lieu)] : null,
          n.genre !== "competence" && n.genre !== "langue" ? h("div", { class: "deux" },
            champ(`d${id}`, "Début", "debut", n.debut, { exemple: "MM.AAAA" }),
            champ(`f${id}`, "Fin", "fin", n.fin, { exemple: "vide : en cours" })) : null,
          n.genre !== "formation" ? champ(`x${id}`, n.genre === "langue" ? "Niveau" : "Description", "detail", n.detail, { long: n.genre !== "langue" }) : null,
          n.genre === "realisation" ? champ(`r${id}`, "Résultat", "resultat", n.resultat) : null,
          h("div", { class: "actions-el" },
            h("button", { class: "go" }, "Enregistrer"),
            CADRES.includes(n.genre) && n.approfondi ? h("button", { type: "button", class: "lien-neutre", dataset: { reprendreElement: String(id) } }, "Reprendre l'entretien") : null,
            h("button", { type: "button", class: "lien-danger", dataset: { retirerElement: String(id), titre: n.titre, enfants: n.enfants.length ? "1" : "" } }, "Retirer"))))),
    n.enfants.length ? h("ul", {}, n.enfants.map(noeud)) : null);
}

/** Le formulaire d'ajout : le genre, puis ses champs ; un poste ou un engagement peut entrer en entretien. */
function formulaireAjout(pc, genre) {
  const parents = [];
  const parcourir = (n, prof) => {
    if (n.genre === "formation" || !(CADRES.includes(n.genre) || n.genre === "projet")) return;
    parents.push([n.id, `${"— ".repeat(prof)}${GENRES[n.genre]} : ${n.titre}`]);
    for (const x of n.enfants) parcourir(x, prof + 1);
  };
  for (const [, , ns] of arbre(pc)) for (const n of ns) parcourir(n, 0);
  const sousCadre = ["projet", "realisation", "competence"].includes(genre);
  return h("form", { class: "edition", dataset: { ajoutElement: "" } },
    h("div", { class: "champ" },
      h("label", { for: "ajout-genre" }, "Genre"),
      h("select", { id: "ajout-genre", name: "genre", dataset: { genreAjout: "" } },
        Object.entries(GENRES).map(([g, lib]) => h("option", { value: g, selected: g === genre,
          disabled: (g === "projet" || g === "realisation") && !parents.length ? true : null }, lib)))),
    sousCadre ? h("div", { class: "champ" },
      h("label", { for: "ajout-parent" }, "Rangé sous"),
      h("select", { id: "ajout-parent", name: "parent", required: genre !== "competence" || null },
        genre === "competence" ? h("option", { value: "" }, "Aucun : compétence générale") : null,
        parents.map(([id, lib]) => h("option", { value: String(id) }, lib)))) : null,
    champsAjout(genre).map((c) => champ(`ajout-${c.nom}`, c.libelle, c.nom, "", { long: c.long, exemple: c.exemple, requis: c.requis })),
    CADRES.includes(genre) ? h("label", { class: "petit" }, h("input", { type: "checkbox", name: "entretien", value: "oui", checked: true }),
      " Approfondir ensuite en entretien avec l'IA") : null,
    h("div", { class: "flash ko", "data-erreur": true, role: "alert", hidden: true }),
    h("div", { class: "actions-el" }, h("button", { class: "go" }, "Ajouter à ma base")));
}

function formulaireImport(ia, titre = "Importer mon CV") {
  return h("form", { class: "formulaire-import", dataset: { importCv: "" } },
    h("label", { class: "depot" },
      h("input", { type: "file", name: "fichier", accept: ".pdf,.docx,.txt,.md,application/pdf", dataset: { fichier: "" } }),
      icone("dossier"),
      h("span", {}, h("b", { dataset: { nomFichier: "" } }, "Choisir mon CV"), h("span", { class: "muet petit" }, "PDF, Word (.docx) ou texte : lu dans ton navigateur"))),
    h("details", { class: "coller" },
      h("summary", {}, "Ou colle le texte de ton CV", icone("chevron", "icone chevron")),
      h("textarea", { name: "texte", rows: "10", "aria-label": "Texte du CV" })),
    h("div", { class: "etat-tache", "data-attente": true, hidden: true },
      h("span", { class: "spinner", "aria-hidden": "true" }),
      h("div", {}, h("p", { class: "fort" }, "L'IA range ton CV…"), h("p", {}, "Une à deux minutes. Garde cette page ouverte."))),
    h("div", { class: "flash ko", "data-erreur": true, role: "alert", hidden: true }),
    h("div", { class: "actions-accueil" }, h("span", {}), h("button", { class: "go grand", disabled: !ia }, titre)));
}

/** Ton parcours. `ui` : { ajout: genre | null } (état de l'écran gardé par app.js). */
export function vueParcours(donnees, ui = {}) {
  const pc = dans(donnees);
  const ia = pret(donnees);
  const vide = pc.elements.length === 0;
  const etat = vide ? { element: null } : etatEntretien(pc);
  const e = etat.element;
  const n = pc.elements.length;
  const tete = entete("Ton parcours", vide
    ? "L'IA range ton CV, puis te pose des questions, expérience après expérience, pour faire ressortir tes réalisations. Cette base, avec tes mots, sert ensuite à noter les annonces et à écrire tes CV et tes lettres."
    : "", ["#/reglages", "Réglages"]);

  const ajout = ui.ajout ? h("section", { class: "carte", "aria-labelledby": "ajout-titre" },
    h("h2", { id: "ajout-titre" }, "Ajouter un élément"), formulaireAjout(pc, ui.ajout),
    h("p", {}, h("button", { type: "button", class: "lien-neutre", dataset: { fermerAjout: "" } }, "Annuler"))) : null;

  if (vide) {
    return [h("div", { class: "parcours-page centree" }, tete, ia ? null : bandeauSansIa(),
      ajout || h("section", { class: "carte-accueil import-cv", "aria-labelledby": "import-titre" },
        h("h2", { id: "import-titre" }, "Importe ton CV"),
        h("p", { class: "intro" }, "Rien n'est résumé : chaque puce devient une réalisation, mot pour mot. Tes formations restent une ligne : intitulé, école, dates. Ton CV ne passe pas par le serveur de Piston : ton navigateur le lit, puis l'envoie à ton IA, coordonnées masquées."),
        formulaireImport(ia),
        h("div", { class: "plus-tard" },
          h("p", { class: "fort" }, "Pas de CV ?"),
          h("p", {}, "Construis ta base en conversation : tu ajoutes tes expériences une à une, et l'IA te pose ses questions sur chacune."),
          h("p", {}, h("button", { type: "button", class: "bouton", dataset: { ouvrirAjout: "poste" } }, "Construire ma base en conversation")))))];
  }

  const [faits, total] = progression(pc);
  const barre = h("i");
  barre.style.width = `${total ? Math.round((100 * faits) / total) : 0}%`;
  const entretien = e ? h("section", { class: "carte", "aria-labelledby": "entretien-titre" },
    h("div", { class: "tete-entretien" }, h("div", {},
      h("p", { class: "surtitre" }, `Entretien · ${GENRES[e.genre].toLowerCase()} ${etat.rang} sur ${etat.total}`),
      h("h2", { id: "entretien-titre" }, e.titre, e.organisation ? [" ", h("span", { class: "muet" }, `· ${e.organisation}`)] : null))),
    h("div", { class: "progression", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(total), "aria-valuenow": String(faits), "aria-label": "Entretien" }, barre),
    fil(etat.echanges),
    ia ? null : bandeauSansIa(),
    h("form", { dataset: { repondre: "" } },
      compositeur("Réponds avec tes mots : ils sont gardés tels quels.", "L'IA range ta réponse…", "Et prépare la question suivante.", !ia),
      h("div", { class: "flash ko", "data-erreur": true, role: "alert", hidden: true }),
      h("div", { class: "actions-entretien" }, h("button", { type: "button", class: "lien-neutre petit", dataset: { passerEntretien: "" } }, "Passer à l'expérience suivante")))) : null;

  return [h("div", { class: "parcours-page centree" }, tete, entretien, ajout,
    h("section", { class: "base-page", id: "base", "aria-labelledby": "base-titre" },
      h("div", { class: "tete-entretien" }, h("h2", { id: "base-titre" }, "Ta base"),
        h("span", { class: "compte-volet" }, `${n} élément${n > 1 ? "s" : ""}`)),
      h("p", { class: "petit muet" }, "Ce qui est rangé, et d'où ça vient : ", h("span", { class: "origine cv" }, "CV"), " ton CV, ",
        h("span", { class: "origine entretien" }, "tes mots"), " tes réponses, ", h("span", { class: "origine saisie" }, "saisi"),
        " ajouté à la main. Corrige ou retire ce qui n'est pas juste."),
      ui.ajout ? null : h("button", { type: "button", class: "bouton discret petit bouton-ajout", dataset: { ouvrirAjout: "poste" } }, icone("plus"), h("span", {}, "Ajouter un élément")),
      arbre(pc).map(([, titre, noeuds]) => [h("h3", { class: "section-base" }, titre), h("ul", { class: "arbre" }, noeuds.map(noeud))]),
      pc.documents.length ? h("details", { class: "ajout-base" },
        h("summary", {}, `CV d'origine${pc.documents.length > 1 ? `s (${pc.documents.length})` : ""}`, icone("chevron", "icone chevron")),
        pc.documents.map((d) => [h("p", { class: "petit muet" }, `${d.nom}, importé le ${dateFr(d.importe_le)}`), h("pre", { class: "cv-origine" }, d.texte)])) : null,
      h("details", { class: "ajout-base" },
        h("summary", {}, "Importer un autre CV", icone("chevron", "icone chevron")),
        h("p", { class: "petit muet" }, "Ce qui est déjà dans ta base n'est pas ajouté une deuxième fois."),
        formulaireImport(ia, "Importer ce CV")),
      h("details", { class: "ajout-base" },
        h("summary", {}, "Exporter ou importer un fichier", icone("chevron", "icone chevron")),
        h("p", { class: "petit" }, "Un fichier JSON avec tes éléments, tes entretiens et ton CV d'origine, à garder ou à reprendre ailleurs."),
        h("div", { class: "actions-el" },
          h("button", { type: "button", class: "bouton petit", dataset: { exporterParcours: "" } }, icone("exporter"), " Exporter"),
          h("label", { class: "bouton petit" }, icone("importer"), " Importer un fichier",
            h("input", { type: "file", class: "cache", accept: ".json,application/json", dataset: { importerParcours: "" } })))),
      h("details", { class: "ajout-base" },
        h("summary", {}, "Repartir de zéro", icone("chevron", "icone chevron")),
        h("form", { class: "edition", dataset: { viderParcours: "" } },
          h("p", { class: "petit" }, "Retire toute la base, l'entretien et le CV importé. Rien ne se récupère ensuite."),
          h("label", { class: "petit" }, h("input", { type: "checkbox", name: "confirmer", value: "oui", required: true }), " Je veux vider mon parcours"),
          h("div", { class: "actions-el" }, h("button", { class: "lien-danger" }, "Vider le parcours")))))) ];
}

/** Consommation de l'IA : les jetons par tâche et par modèle (reglages_consommation.html). */
export function vueConsommation(donnees) {
  const liste = donnees.consommation || [];
  const NOMS = { "parcours-import": "Import du CV", "parcours-entretien": "Entretien", evaluation: "Note d'annonce",
    dossier: "Dossier de candidature", "postes-proposes": "Postes proposés" };
  const parTache = new Map();
  for (const x of liste) {
    const k = `${NOMS[x.tache] || x.tache}\u0000${x.modele || x.fournisseur}`;
    const v = parTache.get(k) || { appels: 0, entree: 0, sortie: 0 };
    v.appels++;
    v.entree += x.entree || 0;
    v.sortie += x.sortie || 0;
    parTache.set(k, v);
  }
  const nombre = (n) => n.toLocaleString("fr-CH");
  return [
    ...entete("Consommation de l'IA", "Les jetons que ton IA a utilisés pour toi, par tâche et par modèle. Ton fournisseur te les facture sur ton compte chez lui ; Piston ne voit rien de cette facture.", ["#/reglages", "Réglages"]),
    liste.length ? h("div", {}, h("div", { class: "tableau" }, h("table", {},
      h("thead", {}, h("tr", {}, ["Tâche", "Modèle", "Appels", "Jetons lus", "Jetons écrits"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", {}, [...parTache].map(([k, v]) => {
        const [tache, modele] = k.split("\u0000");
        return h("tr", {}, h("td", {}, tache), h("td", {}, modele), h("td", {}, nombre(v.appels)), h("td", {}, nombre(v.entree)), h("td", {}, nombre(v.sortie)));
      })))),
    h("p", { class: "petit muet" }, `Les ${nombre(liste.length)} derniers appels, depuis le ${dateFr(liste[0].le)}.`))
      : h("p", { class: "muet" }, "Aucun appel à l'IA pour l'instant."),
  ];
}
