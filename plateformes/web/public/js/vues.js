// Les écrans de l'application ouverte, dessinés avec les composants Nexus de l'app de bureau : mêmes classes et
// même structure HTML que les gabarits (_menu_lateral.html, profil_etapes.html, profil.html,
// _champs_profil.html, _questions_criteres.html, macros ligne_lien, champ_puces, champ_lignes, etat_vide).
// Tout est construit par le DOM (textContent) : aucune donnée de la personne ne passe par innerHTML.

import DEF from "./definitions.js";
import { etape, etapesACompleter, valeurChamp, decomposerTelephone } from "./profil.js";
import { FOURNISSEURS, ETATS, masquerCle } from "./ia.js";

const SVG = "http://www.w3.org/2000/svg";

/** L'icône Lucide `nom` (macro icone()) : le tracé vient de definitions.js, généré depuis _macros.html. */
export function icone(nom, classe = "icone") {
  const s = document.createElementNS(SVG, "svg");
  for (const [k, v] of Object.entries({
    class: classe, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "2",
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
  })) s.setAttribute(k, v);
  s.innerHTML = DEF.icones[nom] || "";   // tracé constant de l'application, jamais une saisie
  return s;
}

/** Un élément : h("div", {class: "champ"}, enfant, "texte", …). Les attributs à `false`/`null` sont omis. */
export function h(tag, attrs = {}, ...enfants) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v === null || v === undefined) continue;
    if (k === "dataset") Object.assign(e.dataset, v);
    else if (k === "texte") e.textContent = v;
    else e.setAttribute(k, v === true ? "" : String(v));
  }
  for (const x of enfants.flat(Infinity)) {
    if (x === null || x === undefined || x === false) continue;
    e.append(x instanceof Node ? x : document.createTextNode(String(x)));
  }
  return e;
}

/** Les icônes posées en HTML statique : <span data-icone="nom"></span> devient l'icône. */
export function poserIcones(racine = document) {
  for (const p of racine.querySelectorAll("[data-icone]")) {
    p.replaceWith(icone(p.dataset.icone, p.dataset.classe || "icone"));
  }
}

// --- Composants ----------------------------------------------------------------------------------

/** En-tête d'une page de réglage (macro entete_reglage) ; `retour` : [href, libellé] (lien .retour). */
export function entete(titre, intro, retour = null) {
  return [
    retour ? h("a", { class: "retour", href: retour[0] }, icone("precedent"), " ", retour[1]) : null,
    h("h1", { tabindex: "-1" }, titre),
    intro ? h("p", { class: "muet" }, intro) : null,
  ];
}

/** Ligne de réglage qui ouvre une page (macro ligne_lien). */
export function ligneLien(href, nom, nomIcone, description, aCompleter = false, statut = null) {
  return h("li", {}, h("a", { class: "reglage-ligne", href },
    icone(nomIcone),
    h("span", { class: "texte" },
      h("span", { class: "titre" }, nom,
        aCompleter ? [" ", h("span", { class: "puce nouvelle" }, "à compléter")] : null,
        statut ? [" ", h("span", { class: `puce ${statut[0]}` }, statut[1])] : null),
      h("span", { class: "description" }, description)),
    icone("suivant")));
}

/** État vide (macro etat_vide). */
export function etatVide(nomIcone, titre, description, ...actions) {
  return h("div", { class: "etat-vide" },
    h("div", { class: "pastille-vide", "aria-hidden": "true" }, icone(nomIcone)),
    h("h2", { class: "titre-vide" }, titre),
    description ? h("p", {}, description) : null,
    actions.length ? h("div", { class: "actions-vide" }, actions) : null);
}

// --- Champs (macros champ_puces, champ_lignes et _champs_profil.html) ------------------------------

export function champPuces(nom, libelle, options, cochees, id, { multiple = true, aide = "", ajout = false, exemple = "", requis = false } = {}) {
  return h("div", { class: "champ large" },
    h("fieldset", { class: "champ-puces", "aria-describedby": aide ? `${id}-aide` : null },
      h("legend", {}, libelle, requis ? [" ", h("span", { class: "requis" }, "*")] : null),
      options.length ? h("div", { class: "puces-cantons" }, options.map(([v, lib]) =>
        h("label", { class: "puce-canton" },
          h("input", { type: multiple ? "checkbox" : "radio", name: nom, value: v, checked: cochees.includes(v) }),
          h("span", {}, lib)))) : null,
      ajout ? [
        h("label", { class: "cache", for: `${id}-ajout` }, `Ajouter à « ${libelle} »`),
        h("input", { type: "text", class: "ajout-puces", id: `${id}-ajout`, name: `${nom}.ajout`, placeholder: exemple || "ajouter" }),
      ] : null),
    aide ? h("span", { class: "aide", id: `${id}-aide` }, aide) : null);
}

/** colonnes : [{cle, libelle, exemple, choix?, recherche?}] ; lignes : [[valeur, …]]. */
function champLignes(nom, libelle, colonnes, lignes, id, { aide = "", requis = false, ajout = "Ajouter une ligne", apres = "" } = {}) {
  const classes = ["champ-lignes"];
  if (colonnes.length === 1) classes.push("une-colonne");
  if (colonnes.length === 3) classes.push("trois-colonnes");
  if (colonnes[colonnes.length - 1].cle === "date") classes.push("date-fin");
  const toutes = lignes.concat([colonnes.map(() => "")]);
  return h("div", { class: "champ large", dataset: { champLignes: "" } },
    h("fieldset", { class: classes.join(" "), "aria-describedby": aide ? `${id}-aide` : null },
      h("legend", {}, libelle, requis ? [" ", h("span", { class: "requis" }, "*")] : null),
      h("div", { class: "lignes", dataset: { lignes: "" } },
        colonnes.length > 1 ? h("div", { class: "ligne-entete", "aria-hidden": "true" }, colonnes.map((c) => h("span", {}, c.libelle))) : null,
        toutes.map((valeurs, i) => {
          const vide = i === toutes.length - 1;
          return h("div", { class: "ligne-champs", dataset: { ligne: "" } },
            colonnes.map((col, j) => {
              const v = valeurs[j] || "";
              const nomChamp = nom + (col.cle ? "." + col.cle : "");
              if (col.choix) {
                return h("select", { name: nomChamp, "aria-label": col.libelle, "data-liste-recherche": col.recherche || null },
                  h("option", { value: "", selected: !v }, col.exemple),
                  col.choix.map((o) => h("option", { selected: o === v }, o)),
                  v && !col.choix.includes(v) ? h("option", { selected: true }, v) : null);
              }
              return h("input", {
                type: "text", name: nomChamp, value: v, "aria-label": col.libelle, placeholder: vide ? col.exemple : null,
                inputmode: col.cle === "date" ? "numeric" : null, spellcheck: "false",
              });
            }),
            h("button", { type: "button", class: "retirer-ligne", "data-retirer-ligne": true, "aria-label": "Retirer cette ligne" }, icone("fermer")));
        })),
      h("button", { type: "button", class: "discret petit ajouter-ligne", "data-ajouter-ligne": true, hidden: true }, icone("plus"), h("span", {}, ajout))),
    aide ? h("span", { class: "aide", id: `${id}-aide` }, aide) : null,
    apres ? h("span", { class: "aide" }, apres) : null);
}

const AUTOCOMPLETE = {
  "identite.prenom": "given-name", "identite.nom": "family-name", "identite.adresse": "street-address",
  "identite.npa": "postal-code", "identite.ville": "address-level2", "identite.pays": "country-name",
  "identite.telephone": "tel", "identite.email": "email", "identite.site": "url", "identite.civilite": "honorific-prefix",
};
const CLAVIER = { email: "email", tel: "tel", url: "url", nombre: "numeric" };
const AJOUTS = {
  "dossier.formations": "Ajouter un diplôme", "dossier.certifications": "Ajouter une certification",
  "dossier.langues": "Ajouter une langue", "recherche.entreprises": "Ajouter une entreprise",
};

function etiquette(c) {
  return h("label", { for: c.cle }, c.libelle, c.requis ? [" ", h("span", { class: "requis", title: "obligatoire" }, "*")] : null);
}

function controleSimple(c, v) {
  const aide = c.aide ? `${c.cle}-aide` : null;
  if (c.type === "choix") {
    const option = (o) => h("option", { selected: o === v }, o);
    return h("select", { id: c.cle, name: c.cle, autocomplete: AUTOCOMPLETE[c.cle] || null, required: c.requis || null, "aria-describedby": aide },
      h("option", { value: "", selected: !v }, c.vide || "—"),
      c.en_tete ? [
        h("optgroup", { label: "Les plus fréquentes" }, c.en_tete.map(option)),
        h("optgroup", { label: "Tous les pays" }, c.choix.map((o) => h("option", { selected: o === v && !c.en_tete.includes(o) }, o))),
      ] : c.choix.map(option),
      v && !c.choix.includes(v) ? h("option", { selected: true }, v) : null);
  }
  if (c.type === "tel") {
    // PhoneField (Nexus) : indicatif à gauche, numéro mis en forme à droite (champs.js).
    const { pays, numero } = decomposerTelephone(v);
    return h("div", { class: "telephone", dataset: { telephone: "" } },
      h("div", { class: "indicatif" },
        h("span", { class: "iso", "aria-hidden": "true" }, pays),
        h("span", { class: "code", "aria-hidden": "true" }, "+" + DEF.indicatifs[pays]),
        icone("chevron", "chevron"),
        h("select", { id: `${c.cle}-pays`, name: `${c.cle}_pays`, "aria-label": "Indicatif du pays" },
          Object.entries(DEF.indicatifs).map(([code, ind]) =>
            h("option", { value: code, "data-indicatif": ind, selected: code === pays }, `${code} (+${ind})`)))),
      h("input", { type: "tel", id: c.cle, inputmode: "tel", autocomplete: "tel-national", value: numero, "aria-describedby": aide }),
      h("input", { type: "hidden", name: c.cle, value: v }));
  }
  if (c.prefixe) {
    return h("div", { class: "avec-prefixe" },
      h("span", { class: "prefixe", "aria-hidden": "true" }, c.prefixe.replace("https://www.", "")),
      h("input", {
        type: "text", id: c.cle, name: c.cle, value: v, placeholder: c.exemple || null, inputmode: "url", spellcheck: "false",
        autocapitalize: "off", "aria-label": `${c.libelle} (après ${c.prefixe})`, "aria-describedby": aide,
      }));
  }
  return h("input", {
    type: "text", id: c.cle, name: c.cle, value: v, placeholder: c.exemple || null, inputmode: CLAVIER[c.type] || null,
    autocomplete: AUTOCOMPLETE[c.cle] || null, spellcheck: ["email", "url", "nombre"].includes(c.type) ? "false" : null,
    autocapitalize: ["email", "url", "nombre"].includes(c.type) ? "off" : null, required: c.requis || null, "aria-describedby": aide,
  });
}

/** Les critères non négociables (macro champs_criteres de _questions_criteres.html). */
function champsCriteres(v, id = "profil") {
  return h("div", { class: "grille-champs" }, DEF.criteres.map((c) => {
    const val = v && c.cle in v ? v[c.cle] : null;
    const titre = c.section ? h("h3", { class: "section-base" }, c.section) : null;
    let champ;
    if (c.type === "un") {
      champ = champPuces(`critere.${c.cle}`, c.libelle, [["", c.vide]].concat(c.choix), [val === null ? "" : String(val)],
        `${id}-${c.cle}`, { multiple: false, aide: c.aide || "" });
    } else if (c.type === "plusieurs") {
      champ = champPuces(`critere.${c.cle}`, c.libelle, c.choix, val || [], `${id}-${c.cle}`, { aide: c.aide || "" });
    } else if (c.type === "liste") {
      const items = (typeof val === "string" ? val.split("\n") : val || []).filter(Boolean);
      champ = champPuces(`critere.${c.cle}`, c.libelle, items.map((x) => [x, x]), items, `${id}-${c.cle}`,
        { aide: c.aide || "", ajout: true, exemple: c.exemple });
    } else {
      const large = c.type === "texte" && !c.cle.endsWith("_depuis");
      champ = h("div", { class: "champ" + (large ? " large" : "") },
        h("label", { for: `${id}-${c.cle}` }, c.libelle),
        h("input", {
          type: "text", id: `${id}-${c.cle}`, name: `critere.${c.cle}`, value: val === null ? "" : val, placeholder: c.exemple || null,
          inputmode: c.type === "nombre" ? "numeric" : null, spellcheck: c.type === "nombre" ? "false" : null,
          "aria-describedby": c.aide ? `${id}-${c.cle}-aide` : null,
        }),
        c.aide ? h("span", { class: "aide", id: `${id}-${c.cle}-aide` }, c.aide) : null);
    }
    return [titre, champ];
  }));
}

/** Un champ du profil, avec sa valeur dans `p`. */
export function champProfil(c, p) {
  const v = valeurChamp(p, c);
  const titre = c.section ? h("h3", { class: "section-base" }, c.section) : null;
  let corps;
  if (c.type === "liste_choix") {
    corps = champPuces(c.cle, c.libelle, v.map((x) => [x, x]), v, c.cle, { aide: c.aide, ajout: true, exemple: c.exemple, requis: c.requis });
  } else if (c.type === "cantons") {
    corps = champPuces(c.cle, c.libelle, DEF.cantons, v, c.cle, { aide: c.aide, requis: c.requis });
  } else if (c.type === "postes") {
    corps = champLignes(c.cle, c.libelle, [
      { cle: "intitule", libelle: "Intitulé", exemple: "Chef de projet" },
      { cle: "variantes", libelle: "Autres intitulés, séparés par des virgules", exemple: "Responsable de projet, Project manager" },
    ], v.map((x) => [x.intitule, x.variantes.join(", ")]), c.cle, { aide: c.aide, requis: c.requis, ajout: "Ajouter un poste" });
  } else if (c.type === "lignes") {
    corps = champLignes(c.cle, c.libelle, c.colonnes, v, c.cle, { aide: c.aide, requis: c.requis, ajout: AJOUTS[c.cle] || "Ajouter une ligne" });
  } else if (c.type === "liste") {
    corps = champLignes(c.cle, c.libelle, [{ cle: "", libelle: c.libelle, exemple: c.exemple }], v.map((x) => [x]), c.cle,
      { aide: c.aide, requis: c.requis, ajout: AJOUTS[c.cle] || "Ajouter une ligne" });
  } else if (c.type === "criteres") {
    corps = [c.aide ? h("p", { class: "champ-intro" }, c.aide) : null, champsCriteres(v)];
  } else if (c.type === "regles") {
    // Une règle par pilule, un champ par groupe (Langue, Niveau, Contrat…) : _champs_profil.html.
    corps = [h("p", { class: "champ-intro" }, `${c.libelle}. ${c.aide || ""}`),
      DEF.pretri.au_choix.map(([groupe, rs], i) => champPuces(c.cle, groupe,
        rs.map(([id, libelle, limite]) => [id, libelle + (limite ? " · limite" : "")]), v, `${c.cle}-${i + 1}`))];
  } else {
    corps = h("div", { class: "champ" + (c.large ? " large" : "") },
      etiquette(c), controleSimple(c, v),
      c.aide ? h("div", { class: "aide", id: `${c.cle}-aide` }, c.aide) : null);
  }
  return [titre, corps];
}

// --- Vues ----------------------------------------------------------------------------------------

/** Aujourd'hui : la checklist « Bien démarrer » tant qu'il reste à faire, puis l'état vide des annonces. */
export function vueAujourdhui(donnees) {
  const manquants = etapesACompleter(donnees.profil);
  const cleIa = Object.values(donnees.cles_ia || {}).some((x) => x && x.cle && x.etat !== "refusee");
  const taches = [
    ["recherche", "Remplir « Ma recherche »", "Les postes, les cantons et ce qui compte pour toi : ce que l'application cherche et note.", "5 min", "#/recherche", !manquants.length],
    ["ia", "Ajouter ta clé d'IA", "Claude, ChatGPT, Gemini ou Grok : l'IA note les annonces et prépare tes dossiers, à tes frais, sans abonnement ici.", "2 min", "#/cles-ia", cleIa],
    ["parcours", "Importer ton CV", "L'IA le range dans ta base d'expérience, puis te pose quelques questions : c'est la matière de tes dossiers.", "5 min", "#/parcours", Boolean(donnees.parcours && donnees.parcours.elements.length)],
  ];
  const faits = taches.filter((t) => t[5]).length;
  const progression = h("i");
  progression.style.width = `${Math.round((100 * faits) / taches.length)}%`;
  return [
    h("h1", { tabindex: "-1" }, "Aujourd'hui"),
    faits < taches.length ? h("section", { class: "carte premiers-pas", "aria-labelledby": "premiers-pas-titre" },
      h("div", { class: "tete" }, h("div", {},
        h("h2", { id: "premiers-pas-titre" }, "Bien démarrer"),
        h("p", { class: "muet petit" }, `${faits} sur ${taches.length} fait${faits > 1 ? "s" : ""}. Le reste rend la note des annonces et tes dossiers plus justes.`))),
      h("div", { class: "progression", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(taches.length), "aria-valuenow": String(faits), "aria-label": "Bien démarrer" }, progression),
      h("ul", { class: "checklist" }, taches.map(([id, libelle, pourquoi, duree, lien, fait]) =>
        h("li", { class: fait ? "fait" : null, dataset: { tache: id } },
          h("span", { class: "coche", "aria-hidden": "true" }, fait ? icone("coche") : null),
          h("span", { class: "texte" },
            h("span", { class: "libelle" }, libelle, fait ? h("span", { class: "cache" }, " (fait)") : null),
            h("span", { class: "pourquoi" }, pourquoi)),
          fait ? null : [h("span", { class: "duree" }, duree), h("a", { class: "bouton petit", href: lien }, "Commencer")])))) : null,
    resumeAnnonces(donnees),
  ];
}

/** Les annonces à trancher et les oui en cours, ou l'invitation à lancer une recherche. */
function resumeAnnonces(donnees) {
  const liste = donnees.annonces || [];
  const compte = (statuts) => liste.filter((f) => statuts.includes(f.statut)).length;
  const aTrancher = compte(["nouvelle", "A"]);
  const oui = compte(["retenue"]);
  if (!liste.length) {
    return etatVide("recherche", "Pas encore d'annonce", "Lance une recherche dans Offres : Piston lit les sites d'emploi pour tes postes et tes cantons.",
      h("a", { class: "bouton go", href: "#/offres" }, "Aller aux offres"));
  }
  const ligne = (n, un, plusieurs, filtre) => h("li", {}, h("a", { class: "reglage-ligne", href: "#/offres", dataset: { filtreStatut: filtre } },
    icone("recherche"), h("span", { class: "texte" }, h("span", { class: "titre" }, `${n} ${n > 1 ? plusieurs : un}`)), icone("suivant")));
  return h("section", { class: "carte", "aria-labelledby": "annonces-titre" },
    h("h2", { class: "titre-carte", id: "annonces-titre" }, "Tes annonces"),
    aTrancher || oui ? h("ul", { class: "reglages-liste" },
      aTrancher ? ligne(aTrancher, "annonce à trancher", "annonces à trancher", "nouvelle") : null,
      oui ? ligne(oui, "oui à préparer", "oui à préparer", "retenue") : null)
      : h("p", { class: "muet" }, "Rien à trancher pour l'instant. Une nouvelle recherche, dans Offres, en trouvera peut-être d'autres."));
}

export function vueReglages(donnees) {
  const manquants = etapesACompleter(donnees.profil).length > 0;
  const groupes = [
    ["Toi", [
      ["#/recherche", "Ma recherche", "identite", "Ce que l'application sait de toi pour chercher, trier et écrire tes dossiers.", manquants],
      ["#/parcours", "Ton parcours", "base", "Expériences, formations et compétences, tirées de ton CV et de tes mots ; export et import d'un fichier.", !(donnees.parcours && donnees.parcours.elements.length)],
    ]],
    ["Annonces", [
      ["#/sources", "Sources d'annonces", "globe", "Les sites d'emploi que Piston lit pour toi.", false],
      ["#/recherche/pretri", "Pré-tri", "pretri", "Les annonces et les intitulés écartés d'office, avant toute note.", false],
    ]],
    ["IA", [
      ["#/cles-ia", "Clés d'IA", "ia", "Ta clé Claude, ChatGPT, Gemini ou Grok, chiffrée dans ton coffre.", false],
      ["#/consommation", "Consommation de l'IA", "consommation", "Les jetons que l'IA a utilisés pour toi, par tâche et par modèle.", false],
    ]],
    ["Compte", [["#/compte", "Ton compte", "cadenas", "Mot de passe, clé de récupération, export et suppression.", false]]],
  ];
  return [
    ...entete("Réglages", "Ton profil, tes sources d'annonces, l'IA et ton compte."),
    groupes.map(([titre, lignes], i) => h("section", { class: "groupe-reglages", "aria-labelledby": `groupe-${i + 1}` },
      h("h2", { class: "section-base", id: `groupe-${i + 1}` }, titre),
      h("ul", { class: "reglages-liste" }, lignes.map((l) => ligneLien(...l))))),
  ];
}

/** Ma recherche : ses étapes en lignes de réglage (profil_etapes.html). */
export function vueRecherche(donnees) {
  const manquants = etapesACompleter(donnees.profil);
  return [
    ...entete("Ma recherche", "Ce que l'application sait de toi pour chercher, trier et écrire tes dossiers ; chiffré dans ton coffre.", ["#/reglages", "Réglages"]),
    h("ul", { class: "reglages-liste" }, DEF.etapes.map((e) =>
      ligneLien(`#/recherche/${e.id}`, e.titre, e.id, e.resume, manquants.includes(e.id)))),
  ];
}

/** Une étape de « Ma recherche » (profil.html). */
export function vueEtape(id, donnees) {
  const e = etape(id);
  if (!e) return null;
  return [
    ...entete(e.titre, e.intro, ["#/recherche", "Ma recherche"]),
    h("form", { class: "carte profil", autocomplete: "on", novalidate: true, dataset: { etape: id } },
      h("div", { class: "flash ko", "data-erreur": true, role: "alert", hidden: true }),
      h("div", { class: "grille-champs" }, e.champs.map((c) => champProfil(c, donnees.profil || {}))),
      h("div", { class: "boutons pied" }, h("button", { class: "go" }, "Enregistrer"))),
  ];
}

const lienSite = (url, texte) => h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, texte);

/** Ce qu'est une clé d'IA, pourquoi un abonnement ne suffit pas, ce qu'elle coûte et comment l'obtenir. */
function aideClesIa(ouverte) {
  return h("details", { class: "carte", open: ouverte || null },
    h("summary", {}, h("span", { class: "titre-carte" }, "Comment ça marche, et combien ça coûte"), icone("chevron", "icone chevron")),
    h("h3", { class: "section-base" }, "Pourquoi une clé"),
    h("p", { class: "petit" }, "Piston est gratuit et n'a pas d'abonnement. L'IA (lire ton CV, noter les annonces, écrire tes dossiers) "
      + "tourne avec ta propre clé : ton fournisseur te facture directement ce que tu utilises, sans intermédiaire ni marge."),
    h("h3", { class: "section-base" }, "Un abonnement ne suffit pas"),
    h("p", { class: "petit" }, "Les abonnements (", FOURNISSEURS.map((f) => f.abonnement).join(", "), ") valent pour le site et "
      + "les applications du fournisseur, pas pour les autres applications. Une clé d'API se paie à part, avec du crédit acheté "
      + "d'avance sur la console du fournisseur. Les fournisseurs ne permettent pas à un site comme Piston d'utiliser ton "
      + "abonnement à ta place."),
    h("h3", { class: "section-base" }, "Ce que ça coûte"),
    h("p", { class: "petit" }, "Quelques centimes par CV lu ou par dossier écrit, souvent moins d'un centime par annonce notée. "
      + "Quelques francs de crédit suffisent pour des semaines de recherche. Pour dépenser moins, choisis un modèle plus léger "
      + "dans la liste de ta clé (", FOURNISSEURS.map((f) => `${f.nom} : ${f.econome}`).join(" ; "), "). "
      + "Le détail de tes appels est dans Réglages › « Consommation de l'IA »."),
    h("h3", { class: "section-base" }, "Obtenir une clé, en quatre étapes"),
    h("ol", { class: "petit" },
      h("li", {}, "Ouvre la console du fournisseur (lien « créer une clé » ci-dessous). Tu peux t'y connecter avec la même adresse que ton abonnement, mais sa facturation est séparée."),
      h("li", {}, "Ajoute du crédit dans sa page de facturation, et fixe si tu veux une limite de dépense mensuelle."),
      h("li", {}, "Crée une clé d'API et copie-la (elle ne se montre qu'une fois)."),
      h("li", {}, "Ici, « Ajouter » sur la ligne du fournisseur : la clé est testée, puis chiffrée dans ton coffre.")),
    h("ul", { class: "petit" }, FOURNISSEURS.map((f) => h("li", {}, h("b", {}, `${f.nom} (${f.editeur}) : `),
      lienSite(f.facturation, "facturation"), " · ", lienSite(f.ou, "créer une clé"),
      f.gratuit ? " · offre gratuite avec des limites ; sur cette offre, Google peut se servir de ce que tu envoies pour améliorer ses produits." : null))),
    h("p", { class: "petit muet" }, "Avant l'envoi, ton nom et tes coordonnées sont remplacés par des balises ; ton parcours et le texte "
      + "des annonces partent chez le fournisseur choisi, selon ses propres conditions."));
}

/** Clés d'IA : une ligne par fournisseur, et l'explication (ouverte tant qu'aucune clé n'est ajoutée). */
export function vueClesIa(donnees) {
  const cles = donnees.cles_ia || {};
  const choisi = (donnees.ia || {}).fournisseur;
  return [
    ...entete("Clés d'IA", "Ta clé reste chiffrée dans ton coffre : le serveur de Piston ne la voit jamais, seul ton fournisseur la reçoit.", ["#/reglages", "Réglages"]),
    aideClesIa(!Object.keys(cles).length),
    h("ul", { class: "reglages-liste" }, FOURNISSEURS.map((f) => {
      const k = cles[f.id];
      const etat = k && ETATS[k.etat];
      const utilisee = k && (choisi === f.id || (!choisi && Object.keys(cles)[0] === f.id));
      return h("li", { dataset: { fournisseur: f.id } }, h("div", { class: "reglage-ligne" },
        icone("ia"),
        h("span", { class: "texte" },
          h("span", { class: "titre" }, f.nom,
            etat ? [" ", h("span", { class: `puce ${etat.puce}` }, etat.texte)] : [" ", h("span", { class: "puce" }, "absente")],
            utilisee ? [" ", h("span", { class: "puce B" }, "utilisée")] : null),
          h("span", { class: "description" }, k ? `${f.editeur} · ${masquerCle(k.cle)}${k.modele ? ` · ${k.modele}` : " · modèle inconnu : teste la clé"}` : `${f.editeur} · pas de clé`)),
        k ? h("div", { class: "boutons" },
          k.modeles && k.modeles.length > 1 ? [
            h("label", { class: "cache", for: `modele-${f.id}` }, `Modèle ${f.nom}`),
            h("select", { id: `modele-${f.id}`, "aria-label": `Modèle ${f.nom}`, dataset: { modeleIa: f.id } }, k.modeles.map((m) => h("option", { selected: m === k.modele }, m))),
          ] : null,
          utilisee ? null : h("button", { type: "button", class: "lien-neutre petit", dataset: { utiliserIa: f.id } }, "Utiliser"),
          h("button", { type: "button", class: "petit", dataset: { testerIa: f.id } }, "Tester"),
          h("button", { type: "button", class: "lien-danger petit", dataset: { retirerIa: f.id } }, "Retirer"))
          : h("button", { type: "button", class: "petit", dataset: { ajouterIa: f.id } }, "Ajouter")));
    })),
  ];
}
