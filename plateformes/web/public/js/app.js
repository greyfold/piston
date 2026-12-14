// Les écrans du compte (connexion, création, clé de récupération, mot de passe oublié), puis l'application
// ouverte : menu latéral et vues (vues.js) choisies par l'adresse (#/offres, #/recherche/identite…).
// Aucune donnée personnelle dans le DOM au-delà de l'écran affiché ; la clé du coffre ne vit qu'en mémoire.

import { creerApi, ErreurApi } from "./api.js";
import { ErreurCrypto, MOT_DE_PASSE_MIN } from "./crypto.js";
import { normaliserIdentifiant, Session } from "./coffre.js";
import { Reprise } from "./reprise.js";
import { enregistrerEtape, ProfilInvalide } from "./profil.js";
import { fournisseur, nettoyerCle, prefixeDouteux, testerCle } from "./ia.js";
import { icone, poserIcones, vueAujourdhui, vueClesIa, vueEtape, vueRecherche } from "./vues.js";
import { vueConsommation, vueParcours } from "./vues_parcours.js";
import { executer, MoteurImpossible, noter } from "./moteur.js";
import * as parcours from "./parcours.js";
import { LectureImpossible, texteDuFichier } from "./lecture.js";
import * as annonces from "./annonces.js";
import { vueAjoutAnnonce, vueAnnonce, vueOffres, vueSources } from "./vues_annonces.js";
import * as evaluation from "./evaluation.js";
import * as dossier from "./dossier.js";
import { nomFichier, remplirModele } from "./word.js";

const api = creerApi();
const INACTIVITE_MS = 30 * 60 * 1000;   // coffre refermé après 30 minutes sans rien faire
let session = null;
let minuterie = null;
const ui = { ajout: null, filtres: {}, occupe: null, piece: "cv" };   // ajout : le formulaire ouvert de « Ton parcours » ; filtres : ceux d'Offres   // état de l'écran « Ton parcours » : le genre du formulaire d'ajout ouvert

const $ = (sel, racine = document) => racine.querySelector(sel);
const $$ = (sel, racine = document) => [...racine.querySelectorAll(sel)];

// --- Messages ------------------------------------------------------------------------------------

const MESSAGES = {
  identifiants_incorrects: "Pseudonyme ou mot de passe incorrect.",
  identifiant_pris: "Ce pseudonyme est déjà pris : choisis-en un autre.",
  identifiant_invalide: "Pseudonyme : 3 à 64 caractères, lettres minuscules, chiffres, « . », « _ » ou « - ».",
  trop_de_requetes: "Trop d'essais : attends quelques minutes avant de recommencer.",
  mot_de_passe_court: `Le mot de passe doit faire ${MOT_DE_PASSE_MIN} caractères au moins.`,
  mots_de_passe_differents: "Les deux mots de passe ne sont pas identiques.",
  conditions_a_accepter: "Pour créer ton compte, accepte les conditions d'utilisation.",
  cle_recuperation_invalide: "Cette clé de récupération n'a pas le bon format (52 caractères).",
  cle_incorrecte: "Impossible d'ouvrir le coffre avec cette clé.",
  coffre_illisible: "Le coffre n'a pas pu être déchiffré.",
  reseau: "Le serveur ne répond pas. Vérifie ta connexion, puis réessaie.",
  coffre_trop_grand: "Ton coffre dépasse la taille permise.",
};

const phrase = (m) => m.charAt(0).toUpperCase() + m.slice(1) + (/[.!?]$/.test(m) ? "" : ".");

function texteErreur(e) {
  if (e instanceof MoteurImpossible) return e.message;
  if (e instanceof evaluation.EvaluationImpossible || e instanceof dossier.DossierImpossible) return phrase(e.message);
  if (e instanceof parcours.ParcoursInvalide || e instanceof LectureImpossible || e instanceof annonces.RouteCassee) return phrase(e.message);
  if (e instanceof ProfilInvalide) return e.message.charAt(0).toUpperCase() + e.message.slice(1) + ".";
  if (e instanceof ErreurApi && e.code === "trop_de_requetes" && Number.isInteger(e.details.reessayer_dans)) {
    const min = Math.max(1, Math.ceil(e.details.reessayer_dans / 60));
    return `Trop d'essais : réessaie dans ${min} minute${min > 1 ? "s" : ""}.`;
  }
  if (e && typeof e.code === "string" && e.code in MESSAGES) return MESSAGES[e.code];
  if (e instanceof ErreurCrypto) return "Le chiffrement a échoué dans ce navigateur.";
  console.error(e);   // erreur inattendue : gardée dans la console pour la comprendre
  return "Une erreur est survenue. Réessaie dans un moment.";
}

function montrerErreur(formulaire, e) {
  const zone = $("[data-erreur]", formulaire);
  zone.textContent = typeof e === "string" ? e : texteErreur(e);
  zone.hidden = false;
}

function effacerErreur(formulaire) {
  const zone = $("[data-erreur]", formulaire);
  if (zone) {
    zone.hidden = true;
    zone.textContent = "";
  }
}

// Message après une action (macro flash_message) : un succès se referme seul, un refus reste jusqu'à sa croix.
let delaiFlash = null;
function flash(texte, ok = true) {
  const f = $("[data-flash]");
  f.hidden = true;
  f.classList.toggle("ko", !ok);
  f.setAttribute("role", ok ? "status" : "alert");
  f.querySelector(":scope > svg.icone").replaceWith(icone(ok ? "coche" : "info"));
  $("[data-flash-texte]", f).textContent = texte;
  f.hidden = false;
  clearTimeout(delaiFlash);
  if (ok) delaiFlash = setTimeout(() => { f.hidden = true; }, 5000);
}

// --- Écrans --------------------------------------------------------------------------------------

function aller(nom) {
  for (const e of $$("[data-ecran]")) e.hidden = e.dataset.ecran !== nom;
  const ecran = $(`[data-ecran="${nom}"]`);
  const formulaire = $("form", ecran);
  if (formulaire) effacerErreur(formulaire);
  const premier = ecran && $$("input:not([readonly]):not([type=checkbox])", ecran).find((i) => !i.value);
  if (premier) {
    premier.focus();
  } else if (ecran) {
    const titre = $("h1", ecran) || ecran;
    titre.setAttribute("tabindex", "-1");
    titre.focus();
  }
}

async function occupe(texte, travail) {
  const ecranPrecedent = $("[data-ecran]:not([hidden])");
  $("[data-attente-texte]").textContent = texte;
  for (const e of $$("[data-ecran]")) e.hidden = e.dataset.ecran !== "attente";
  try {
    return await travail();
  } catch (e) {
    for (const x of $$("[data-ecran]")) x.hidden = x !== ecranPrecedent;
    throw e;
  }
}

function valeurs(formulaire) {
  return Object.fromEntries(new FormData(formulaire).entries());
}

function verifierDeux(v) {
  if ((v.mdp || "").length < MOT_DE_PASSE_MIN) throw { code: "mot_de_passe_court" };
  if (v.mdp !== v.mdp2) throw { code: "mots_de_passe_differents" };
}

function viderMotsDePasse() {
  for (const i of $$("input[type=password]")) i.value = "";
}

// --- Coffre ouvert -------------------------------------------------------------------------------

const reprise = new Reprise({ dureeMs: INACTIVITE_MS });

function ouvrirCoffre(s) {
  session = s;
  reprise.garder(s.identifiant, s.cleBrute);
  viderMotsDePasse();
  $("[data-identifiant]").textContent = s.identifiant;
  modeApplication(true);
  afficher();
  surveillerInactivite();
}

function majVersion() {
  $("[data-version]").textContent = session ? `Coffre enregistré (version ${session.version}).` : "";
}

function fermerCoffre(message) {
  reprise.effacer();
  if (session) session.oublier();
  session = null;
  clearTimeout(minuterie);
  viderMotsDePasse();
  for (const d of $$("dialog[open]")) d.close();
  modeApplication(false);
  $("[data-vue-app]").replaceChildren();
  if (location.hash) history.replaceState(null, "", location.pathname);
  aller("connexion");
  if (message) flash(message);
}

// --- Application ouverte : menu latéral et vues --------------------------------------------------

/** Passe des cartes d'accueil (barre avec la marque) à l'application (menu latéral), ou l'inverse. */
function modeApplication(oui) {
  document.body.classList.toggle("accueil", !oui);
  $("header.barre-accueil").hidden = oui;
  const menu = $("body > aside.menu-lateral");
  if (oui && !menu) {
    const m = $("#modele-menu").content.firstElementChild.cloneNode(true);
    poserIcones(m);
    document.body.prepend(m);
  } else if (!oui && menu) {
    menu.remove();
  }
  if (oui) for (const e of $$("[data-ecran]")) e.hidden = true;
  else for (const v of $$("[data-vue-app], [data-vue]")) v.hidden = true;
}

const VUES = {
  aujourdhui: { titre: "Aujourd'hui", nav: "aujourdhui", rendre: vueAujourdhui },
  offres: { titre: "Offres", nav: "offres", rendre: (d) => vueOffres(d, ui.filtres, ui) },
  recherche: { titre: "Ma recherche", nav: "recherche", rendre: vueRecherche },
  parcours: { titre: "Ton parcours", nav: "parcours", rendre: (d) => vueParcours(d, ui) },
  sources: { titre: "Sources d'annonces", nav: "sources", rendre: vueSources },
  "cles-ia": { titre: "Clés d'IA", nav: "cles-ia", rendre: vueClesIa },
  consommation: { titre: "Consommation de l'IA", nav: "consommation", rendre: vueConsommation },
  compte: { titre: "Ton compte", nav: "compte", statique: true },
};

/** La vue de l'adresse : #/ (Aujourd'hui), #/offres, #/recherche, #/recherche/<étape>, #/cles-ia, #/compte… ;
 *  une adresse inconnue (dont l'ancienne #/reglages) mène à Aujourd'hui. */
function afficher({ garderDefilement = false } = {}) {
  if (!session) return;
  const [nom = "", sous = ""] = location.hash.replace(/^#\/?/, "").split("/");
  let vue = VUES[nom || "aujourdhui"] || VUES.aujourdhui;
  let noeuds = null;
  let titre = vue.titre;
  let nav = vue.nav;
  if (nom === "recherche" && sous) {
    noeuds = vueEtape(sous, session.donnees);
    if (noeuds) titre = sous === "pretri" ? noeuds[1].textContent : `${noeuds[1].textContent} · Ma recherche`;
    if (sous === "pretri") nav = "pretri";
  } else if (nom === "annonce" && sous) {
    vue = VUES.offres;
    noeuds = vueAnnonce(session.donnees, sous, ui);
    const f = (session.donnees.annonces || []).find((x) => x.empreinte === sous);
    titre = f ? `${f.entreprise} · ${f.titre}` : "Annonce introuvable";
  } else if (nom === "offres" && sous === "ajout") {
    noeuds = vueAjoutAnnonce();
    titre = "Ajouter une annonce · Offres";
  }
  if (!noeuds && !vue.statique) noeuds = vue.rendre(session.donnees);
  const app = $("[data-vue-app]");
  const compte = $('[data-vue="compte"]');
  if (vue.statique) {
    app.hidden = true;
    app.replaceChildren();
    majVersion();
    compte.hidden = false;
  } else {
    compte.hidden = true;
    app.replaceChildren(...noeuds.flat(Infinity).filter(Boolean));
    app.hidden = false;
    if (window.PistonChamps) window.PistonChamps.preparer(app);
  }
  document.title = `${titre} · Piston`;
  for (const a of $$("aside.menu-lateral [data-nav]")) {
    const actif = a.dataset.nav === nav;
    a.classList.toggle("actif", actif);
    if (actif) a.setAttribute("aria-current", sous && nav !== "pretri" ? "true" : "page");
    else a.removeAttribute("aria-current");
  }
  // Écran étroit : le menu est une barre qui défile ; le lien de la page ouverte y reste visible.
  const barre = $("aside.menu-lateral nav");
  const ouvert = $("aside.menu-lateral a.actif");
  if (barre && ouvert && barre.scrollWidth > barre.clientWidth) {
    barre.scrollLeft = ouvert.offsetLeft - (barre.clientWidth - ouvert.offsetWidth) / 2;
  }
  if (!garderDefilement) {
    window.scrollTo(0, 0);
    const h1 = $("h1", vue.statique ? compte : app);
    if (h1) h1.focus({ preventScroll: true });
  }
}

window.addEventListener("hashchange", () => {
  ui.ajout = null;
  ui.piece = "cv";
  afficher();
});

/** Enregistre un changement du coffre ; une session expirée referme le coffre. */
async function modifierCoffre(fn) {
  try {
    await session.modifier(fn);
  } catch (e) {
    if (e instanceof ErreurApi && e.code === "session_requise") fermerCoffre("Ta session a expiré : reconnecte-toi.");
    throw e;
  }
}

// Une étape de « Ma recherche » : les champs validés comme dans l'app de bureau, puis enregistrés chiffrés.
$("[data-vue-app]").addEventListener("submit", async (ev) => {
  const f = ev.target.closest("form[data-etape]");
  if (!f) return;
  ev.preventDefault();
  effacerErreur(f);
  const bouton = $("button.go", f);
  bouton.disabled = true;
  f.setAttribute("aria-busy", "true");
  try {
    const profil = enregistrerEtape(session.donnees.profil || {}, f.dataset.etape, new FormData(f));
    await modifierCoffre((d) => { d.profil = profil; });
    afficher({ garderDefilement: true });
    flash("Enregistré.");
  } catch (e) {
    if (!session) return;
    montrerErreur(f, e);
    $("[data-erreur]", f).scrollIntoView({ block: "center" });
    bouton.disabled = false;
    f.removeAttribute("aria-busy");
  }
});

// --- Annonces ------------------------------------------------------------------------------------
// La recherche lit les sites d'emploi par le relais du serveur (CORS), au rythme d'une personne : une requête
// toutes les 0,8 s au plus. Elle travaille sur une copie, puis enregistre les annonces d'un coup.

let derniereRequete = 0;
async function relayer(methode, url, json = null) {
  const attente = 800 - (Date.now() - derniereRequete);
  if (attente > 0) await new Promise((r) => { setTimeout(r, attente); });
  derniereRequete = Date.now();
  const r = await api("POST", "/relais", json ? { methode, url, json } : { methode, url });
  const chemin = url.split("?")[0];
  if (r.statut >= 400) throw new annonces.RouteCassee(`${methode} ${chemin} → HTTP ${r.statut}`);
  try {
    return JSON.parse(r.corps);
  } catch {
    throw new annonces.RouteCassee(`${methode} ${chemin} → réponse non JSON`);
  }
}

let rechercheEnCours = false;
const FORMULAIRES_ANNONCES = {
  async rechercherAnnonces(f) {
    if (rechercheEnCours) return;
    rechercheEnCours = true;
    const attente = $("[data-attente]", f);
    try {
      const copie = structuredClone(session.donnees);
      const r = await annonces.rechercher(copie, relayer, (t) => { if (attente) attente.textContent = t; });
      await modifierCoffre((d) => {
        d.annonces = copie.annonces;
        d.recherche = copie.recherche;
      });
      ui.filtres = {};
      afficher();
      flash(r.nouvelles ? `${r.nouvelles} nouvelle${r.nouvelles > 1 ? "s" : ""} annonce${r.nouvelles > 1 ? "s" : ""}, dont ${r.nouvelles - r.ecartees} à trancher.`
        : "Aucune nouvelle annonce depuis la dernière recherche.", !r.erreurs.length || r.trouvees > 0);
    } finally {
      rechercheEnCours = false;
    }
  },

  async decision(f, ev) {
    const type = ev.submitter && ev.submitter.value;
    const fd = new FormData(f);
    await modifierCoffre((d) => {
      annonces.decider(d.annonces || [], f.dataset.decision, type, { raisons: fd.getAll("raisons"), note: fd.get("note") });
    });
    afficher({ garderDefilement: true });
    flash(`${annonces.DECISIONS[type].texte} : enregistré.`);
  },

  async ajoutAnnonce(f) {
    const v = valeurs(f);
    let fiche;
    await modifierCoffre(async (d) => {
      d.annonces ||= [];
      fiche = await annonces.ajouterALaMain(d.annonces, v);
      annonces.preTrier(d.annonces, d.profil, new Set([fiche.empreinte]));
    });
    location.hash = `#/annonce/${fiche.empreinte}`;
    flash(fiche.statut === "C" ? `Ajoutée, mais écartée par le pré-tri : ${fiche.motif}.` : "Annonce ajoutée.");
  },

  async sources(f) {
    const choisies = new FormData(f).getAll("sources");
    if (!choisies.length) throw new annonces.RouteCassee("garde au moins une source");
    await modifierCoffre((d) => { (d.recherche ||= {}).sources_actives = choisies; });
    flash("Enregistré.");
  },
};

$("[data-vue-app]").addEventListener("submit", (ev) => {
  const f = ev.target;
  const cle = Object.keys(FORMULAIRES_ANNONCES).find((k) => k in f.dataset);
  if (!cle) return;
  ev.preventDefault();
  envoyer(f, () => FORMULAIRES_ANNONCES[cle](f, ev));
});

// Filtres d'Offres : appliqués tout de suite (le texte, après une courte pause).
let delaiFiltre = null;
function filtrerOffres(f, garderFocus) {
  ui.filtres = valeurs(f);
  afficher({ garderDefilement: true });
  if (garderFocus) {
    const champ = $(`[data-filtres-offres] [name="${garderFocus}"]`);
    if (champ) {
      champ.focus();
      if (champ.setSelectionRange) champ.setSelectionRange(champ.value.length, champ.value.length);
    }
  }
}
$("[data-vue-app]").addEventListener("input", (ev) => {
  const f = ev.target.closest("form[data-filtres-offres]");
  if (!f || ev.target.name !== "q") return;
  clearTimeout(delaiFiltre);
  delaiFiltre = setTimeout(() => filtrerOffres(f, "q"), 250);
});
$("[data-vue-app]").addEventListener("change", (ev) => {
  const f = ev.target.closest("form[data-filtres-offres]");
  if (f && ev.target.tagName === "SELECT") filtrerOffres(f, ev.target.name);
});
$("[data-vue-app]").addEventListener("submit", (ev) => {
  if (ev.target.matches("form[data-filtres-offres]")) ev.preventDefault();
});

/** Une tâche d'IA sur une annonce : elle travaille sur une copie ; seuls l'annonce et la consommation reviennent. */
async function avecIAAnnonce(emp, travail) {
  const copie = structuredClone(session.donnees);
  const appels = [];
  const exec = async (t) => {
    const r = await executer(copie, t);
    appels.push([t.nom, r]);
    return r;
  };
  const resultat = await travail(copie, exec);
  for (const [nom, r] of appels) noter(copie, nom, r.fournisseur, r);
  const fiche = (copie.annonces || []).find((f) => f.empreinte === emp);
  await modifierCoffre((d) => {
    d.consommation = copie.consommation;
    const i = (d.annonces || []).findIndex((f) => f.empreinte === emp);
    if (i >= 0 && fiche) d.annonces[i] = fiche;
  });
  return resultat;
}

/** Une action longue de l'IA : un seul à la fois, l'écran le montre (ui.occupe). */
async function occuperIA(cle, travail) {
  if (ui.occupe) return;
  ui.occupe = cle;
  afficher({ garderDefilement: true });
  try {
    await travail();
  } finally {
    ui.occupe = null;
    if (session) afficher({ garderDefilement: true });
  }
}

const libelleAvis = (ev) => evaluation.avis(ev.note_globale, ev.adequation_profil, ev.criteres).libelle.toLowerCase();

async function evaluerUne(emp) {
  await occuperIA(`evaluer:${emp}`, async () => {
    const { ev, ecartee } = await avecIAAnnonce(emp, (copie, exec) => evaluation.evaluer(copie, emp, exec));
    flash(`Évaluée : ${ev.note_globale}/100, profil ${ev.adequation_profil} %, avis ${libelleAvis(ev)}.${ecartee ? " Hors de ta recherche selon l'IA : rangée dans les non." : ""}`);
  });
}

async function evaluerToutes() {
  const liste = (await evaluation.aEvaluer(session.donnees)).filter((f) => f.statut === "nouvelle");
  if (!liste.length) {
    flash("Rien à évaluer : chaque annonce à trancher a déjà sa note.");
    return;
  }
  await occuperIA("evaluer-toutes", async () => {
    let n = 0;
    let ecartees = 0;
    for (const f of liste) {
      const etat = $("[data-progres-evaluation]");
      if (etat) etat.textContent = `Évaluation ${n + 1} sur ${liste.length} : ${f.titre}`;
      try {
        const r = await avecIAAnnonce(f.empreinte, (copie, exec) => evaluation.evaluer(copie, f.empreinte, exec));
        n++;
        if (r.ecartee) ecartees++;
      } catch (e) {
        if (!session) return;
        flash(`${n} annonce${n > 1 ? "s" : ""} évaluée${n > 1 ? "s" : ""}, puis : ${texteErreur(e)}`, false);
        return;
      }
    }
    flash(`${n} annonce${n > 1 ? "s" : ""} évaluée${n > 1 ? "s" : ""}${ecartees ? `, dont ${ecartees} rangée${ecartees > 1 ? "s" : ""} dans les non par l'IA` : ""}.`);
  });
}

async function produireDossier(emp) {
  const f = session.donnees.annonces.find((x) => x.empreinte === emp);
  if (f && f.dossier && !await confirmer("Refaire le dossier ?", "L'IA réécrit l'analyse, le CV et la lettre ; la version actuelle est remplacée.", "Refaire")) return;
  await occuperIA(`dossier:${emp}`, async () => {
    await avecIAAnnonce(emp, (copie, exec) => dossier.produire(copie, emp, exec, (t) => {
      const etat = $("[data-progres-dossier]");
      if (etat) etat.textContent = `Préparation du dossier : ${t}…`;
    }));
    ui.piece = "cv";
    flash("Dossier prêt : relis le CV et la lettre avant de les envoyer.");
  });
}

async function telechargerPiece(emp, piece) {
  const f = session.donnees.annonces.find((x) => x.empreinte === emp);
  if (!f || !f.dossier) return;
  const r = await fetch(`/modeles/${piece === "cv" ? "CV" : "Lettre"}.docx`);
  if (!r.ok) throw new annonces.RouteCassee("le modèle Word n'a pas pu être chargé");
  const octets = await remplirModele(new Uint8Array(await r.arrayBuffer()), f.dossier.pieces[piece], piece);
  telecharger(nomFichier((session.donnees.profil || {}).identite || {}, f, piece), octets,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
}

async function actionAnnonce(b) {
  if (b.dataset.evaluer) return evaluerUne(b.dataset.evaluer);
  if ("evaluerToutes" in b.dataset) return evaluerToutes();
  if (b.dataset.produireDossier) return produireDossier(b.dataset.produireDossier);
  if (b.dataset.telechargerPiece) return telechargerPiece(b.dataset.empreinte, b.dataset.telechargerPiece);
  if (b.dataset.piece) {
    ui.piece = b.dataset.piece;
    afficher({ garderDefilement: true });
    const actif = $(`[data-piece="${ui.piece}"]`);
    if (actif) actif.focus();
    return;
  }
  if (b.dataset.filtreStatut) {
    ui.filtres = { statut: b.dataset.filtreStatut };
    if (location.hash === "#/offres") afficher();
    return;
  }
  if (b.dataset.oublierAnnonce) {
    const emp = b.dataset.oublierAnnonce;
    if (!await confirmer("Oublier cette annonce ?", "Elle disparaît de ton coffre ; une prochaine recherche pourra la retrouver comme nouvelle.", "Oublier")) return;
    await modifierCoffre((d) => { d.annonces = (d.annonces || []).filter((f) => f.empreinte !== emp); });
    location.hash = "#/offres";
    flash("Annonce oubliée.");
  }
}

// --- Ton parcours ---------------------------------------------------------------------------------
// Une tâche de l'IA travaille sur une copie du coffre : rien n'est écrit si elle échoue. Puis les rubriques
// qu'elle a changées (parcours, profil, consommation) sont enregistrées d'un coup.

const RUBRIQUES_IA = ["parcours", "profil", "consommation"];

async function avecIA(travail) {
  const copie = structuredClone(session.donnees);
  const appels = [];
  const exec = async (t) => {
    const r = await executer(copie, t);
    appels.push([t.nom, r]);
    return r;
  };
  const resultat = await travail(copie, exec);
  for (const [nom, r] of appels) noter(copie, nom, r.fournisseur, r);
  await modifierCoffre((d) => { for (const k of RUBRIQUES_IA) if (k in copie) d[k] = copie[k]; });
  return resultat;
}

/** Une modification simple de la base, enregistrée tout de suite. */
async function changerParcours(fn) {
  await modifierCoffre((d) => fn(parcours.dans(d)));
}

let reponseConfirmation = null;
function confirmer(titre, texte, bouton) {
  const d = $("#modale-confirmer");
  $("[data-confirmer-titre]", d).textContent = titre;
  $("[data-confirmer-texte]", d).textContent = texte;
  $("[data-confirmer-ok]", d).textContent = bouton;
  d.returnValue = "";
  d.showModal();
  return new Promise((resoudre) => {
    reponseConfirmation = resoudre;
  });
}
$("#modale-confirmer").addEventListener("close", (ev) => {
  if (reponseConfirmation) reponseConfirmation(ev.target.returnValue === "oui");
  reponseConfirmation = null;
});

function bilanImport(b) {
  const morceaux = [`${b.ajoutes} élément${b.ajoutes > 1 ? "s" : ""} rangé${b.ajoutes > 1 ? "s" : ""} dans ta base`];
  if (b.doublons) morceaux.push(`${b.doublons} déjà là`);
  const profil = Object.entries(b.profil || {}).map(([g, n]) => `${n} ${{ formation: "formation", certification: "certification", langue: "langue" }[g]}${n > 1 ? "s" : ""}`);
  if (profil.length) morceaux.push(`${profil.join(", ")} ajoutée${profil.length > 1 || Object.values(b.profil)[0] > 1 ? "s" : ""} à « Ma recherche »`);
  if (b.niveau) morceaux.push(`niveau visé : ${b.niveau}`);
  let t = morceaux.join(" ; ") + ".";
  if (b.ecartes.length) t += ` ${b.ecartes.length} passage${b.ecartes.length > 1 ? "s" : ""} écarté${b.ecartes.length > 1 ? "s" : ""} : introuvable${b.ecartes.length > 1 ? "s" : ""} mot pour mot dans ton CV.`;
  return t;
}

/** Envoi d'un formulaire de l'écran, bouton désactivé et erreur dans sa zone. */
async function envoyer(f, travail) {
  effacerErreur(f);
  const boutons = $$("button", f);
  boutons.forEach((b) => { b.disabled = true; });
  f.setAttribute("aria-busy", "true");
  const attente = $("[data-attente]", f);
  if (attente) attente.hidden = false;
  try {
    await travail();
  } catch (e) {
    if (!session) return;
    if (e instanceof ErreurApi && e.code === "session_requise") return;
    if (attente) attente.hidden = true;
    montrerErreur(f, e);
    boutons.forEach((b) => { b.disabled = false; });
    f.removeAttribute("aria-busy");
  }
}

const FORMULAIRES_PARCOURS = {
  async importCv(f) {
    const fichier = $("input[type=file]", f).files[0];
    const colle = $("textarea[name=texte]", f).value.trim();
    let texte;
    let nom;
    if (fichier) {
      texte = await texteDuFichier(fichier);
      nom = fichier.name;
    } else if (colle) {
      texte = colle;
      nom = "CV collé";
    } else {
      throw new parcours.ParcoursInvalide("choisis ton CV ou colle son texte");
    }
    const b = await avecIA((copie, exec) => parcours.importerCv(copie, texte, nom, exec).then((x) => x.bilan));
    afficher();
    flash(bilanImport(b));
  },

  async repondre(f) {
    const reponse = $("textarea[name=reponse]", f).value;
    const b = await avecIA((copie, exec) => parcours.repondre(copie, reponse, exec).then((x) => x.bilan));
    afficher({ garderDefilement: true });
    const champ = $("[data-repondre] textarea");
    if (champ) champ.focus();
    if (b.suivant) flash("Expérience approfondie : on passe à la suivante.");
    else if (b.ecartes.length) flash(`${b.ecartes.length} ajout${b.ecartes.length > 1 ? "s" : ""} écarté${b.ecartes.length > 1 ? "s" : ""} : introuvable${b.ecartes.length > 1 ? "s" : ""} mot pour mot dans ta réponse.`, false);
  },

  async modifierElement(f) {
    const v = valeurs(f);
    await changerParcours((pc) => parcours.modifier(pc, Number(f.dataset.modifierElement), v));
    afficher({ garderDefilement: true });
    flash("Enregistré.");
  },

  async ajoutElement(f) {
    const v = valeurs(f);
    const genre = v.genre;
    const parent = v.parent ? Number(v.parent) : null;
    const entretien = v.entretien === "oui";
    delete v.genre;
    delete v.parent;
    delete v.entretien;
    await changerParcours((pc) => parcours.ajouterALaMain(pc, genre, v, { parent, entretien }));
    ui.ajout = null;
    afficher();
    flash(parcours.CADRES.includes(genre) && entretien ? "Ajouté : réponds à sa première question." : "Ajouté à ta base.");
  },

  async viderParcours() {
    await changerParcours((pc) => parcours.vider(pc));
    afficher();
    flash("Ton parcours est vidé.");
  },
};

$("[data-vue-app]").addEventListener("submit", (ev) => {
  const f = ev.target;
  const cle = Object.keys(FORMULAIRES_PARCOURS).find((k) => k in f.dataset);
  if (!cle) return;
  ev.preventDefault();
  envoyer(f, () => FORMULAIRES_PARCOURS[cle](f));
});

$("[data-vue-app]").addEventListener("change", async (ev) => {
  const t = ev.target;
  if ("fichier" in t.dataset) {
    const nom = t.closest("form") && $("[data-nom-fichier]", t.closest("form"));
    if (nom) nom.textContent = t.files[0] ? t.files[0].name : "Choisir mon CV";
  } else if ("genreAjout" in t.dataset) {
    ui.ajout = t.value;
    afficher({ garderDefilement: true });
    const g = $("#ajout-genre");
    if (g) g.focus();
  } else if (t.dataset.modeleIa) {
    const id = t.dataset.modeleIa;
    try {
      await modifierCoffre((d) => { d.cles_ia[id].modele = t.value; });
      afficher({ garderDefilement: true });
      flash(`${fournisseur(id).nom} utilisera ${t.value}.`);
    } catch (e) {
      if (session) flash(texteErreur(e), false);
    }
  } else if ("importerParcours" in t.dataset && t.files[0]) {
    const fichier = t.files[0];
    t.value = "";
    try {
      const texte = await fichier.text();
      const pc = parcours.dans(session.donnees);
      let remplacer = false;
      if (pc.elements.length) {
        remplacer = await confirmer("Remplacer ta base ?", `Oui : ses ${pc.elements.length} éléments et leurs entretiens sont remplacés par le contenu du fichier. Annuler : le fichier s'ajoute à ta base.`, "Remplacer ma base");
      }
      let n = 0;
      await changerParcours((x) => { n = parcours.importerExport(x, texte, remplacer); });
      afficher();
      flash(`${n} élément${n > 1 ? "s" : ""} repris du fichier.`);
    } catch (e) {
      if (session) flash(texteErreur(e), false);
    }
  }
});

$("[data-vue-app]").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey) && ev.target.matches("[data-repondre] textarea")) {
    ev.preventDefault();
    ev.target.form.requestSubmit();
  }
});

async function actionParcours(b) {
  const d = b.dataset;
  if ("ouvrirAjout" in d) {
    ui.ajout = d.ouvrirAjout;
    afficher({ garderDefilement: true });
    const g = $("#ajout-titre");
    if (g) g.focus();
  } else if ("fermerAjout" in d) {
    ui.ajout = null;
    afficher({ garderDefilement: true });
  } else if ("passerEntretien" in d) {
    await changerParcours((pc) => parcours.passer(pc));
    afficher();
  } else if (d.reprendreElement) {
    await changerParcours((pc) => parcours.reprendre(pc, Number(d.reprendreElement)));
    afficher();
  } else if (d.retirerElement) {
    const ok = await confirmer(`Retirer « ${d.titre} » ?`, d.enfants ? "Ce qui est rangé dessous et son entretien partent avec lui." : "Il est retiré de ta base.", "Retirer");
    if (!ok) return;
    await changerParcours((pc) => parcours.retirer(pc, Number(d.retirerElement)));
    afficher({ garderDefilement: true });
    flash("Retiré de ta base.");
  } else if ("exporterParcours" in d) {
    telecharger(`piston-parcours-${new Date().toISOString().slice(0, 10)}.json`, parcours.exporter(parcours.dans(session.donnees)), "application/json");
  }
}

const ETATS_FLASH = {
  valide: (f) => `Clé ${f.nom} valide, enregistrée dans ton coffre.`,
  limitee: (f) => `Clé ${f.nom} enregistrée ; ${f.editeur} limite les appels pour l'instant (quota ou crédit).`,
  injoignable: (f) => `Clé ${f.nom} enregistrée, mais ${f.editeur} n'a pas répondu : teste-la plus tard.`,
};

function ouvrirModale(id, fid) {
  const d = document.getElementById(id);
  const f = fournisseur(fid);
  $$("input:not([type=hidden])", d).forEach((i) => { i.value = ""; });
  $("input[name=fournisseur]", d).value = fid;
  for (const x of $$("[data-nom-ia]", d)) x.textContent = f.nom;
  for (const x of $$("[data-editeur-ia]", d)) x.textContent = f.editeur;
  const lien = $("[data-lien-ia]", d);
  if (lien) lien.href = f.ou;
  effacerErreur($("form", d));
  d.showModal();
}

function relancerMinuterie() {
  clearTimeout(minuterie);
  if (session) minuterie = setTimeout(() => fermerCoffre("Coffre refermé après 30 minutes d'inactivité."), INACTIVITE_MS);
  if (session) reprise.prolonger();
}
for (const ev of ["pointerdown", "keydown"]) document.addEventListener(ev, relancerMinuterie, { passive: true });

function surveillerInactivite() {
  relancerMinuterie();
}

function montrerCle(cle, suite) {
  $("[data-cle-recuperation]").value = cle;
  $("[data-cle-rangee]").checked = false;
  $("[data-cle-continuer]").disabled = true;
  $("[data-copie-faite]").textContent = "";
  $("[data-formulaire=cle]").onsubmit = (ev) => {
    ev.preventDefault();
    $("[data-cle-recuperation]").value = "";
    suite();
  };
  aller("cle");
}

function telecharger(nom, texte, type) {
  const url = URL.createObjectURL(new Blob([texte], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = nom;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// --- Formulaires ---------------------------------------------------------------------------------

const ACTIONS = {
  async connexion(f, v) {
    const s = await occupe("Ouverture du coffre…", () => Session.connecter(api, v.identifiant, v.mdp));
    ouvrirCoffre(s);
  },

  async creation(f, v) {
    verifierDeux(v);
    // Accepter les conditions n'est enregistré nulle part : la case n'est qu'un passage obligé.
    if (v.conditions !== "oui") throw { code: "conditions_a_accepter" };
    const { session: s, cleRecuperation } = await occupe("Création du compte et chiffrement du coffre…", () =>
      Session.creer(api, v.identifiant, v.mdp));
    viderMotsDePasse();
    session = s;
    montrerCle(cleRecuperation, () => {
      history.replaceState(null, "", "#/");
      ouvrirCoffre(s);
    });
  },

  async recuperation(f, v) {
    verifierDeux(v);
    const s = await occupe("Ouverture du coffre avec ta clé…", () => Session.recuperer(api, v.identifiant, v.cle, v.mdp));
    $("#recuperation-cle").value = "";
    ouvrirCoffre(s);
    flash("Nouveau mot de passe enregistré.");
  },

  async mdp(f, v) {
    verifierDeux(v);
    await session.changerMotDePasse(v.ancien, v.mdp);
    f.closest("dialog").close();
    viderMotsDePasse();
    flash("Mot de passe changé. Les autres appareils sont déconnectés.");
  },

  async recup(f, v) {
    const cle = await session.nouvelleCleRecuperation(v.mdp);
    f.closest("dialog").close();
    viderMotsDePasse();
    modeApplication(false);
    montrerCle(cle, () => {
      modeApplication(true);
      afficher();
      flash("Nouvelle clé de récupération en place.");
    });
  },

  async cle_ia(f, v) {
    const four = fournisseur(v.fournisseur);
    const cle = nettoyerCle(v.cle);
    if (!cle) throw "Cette clé n'a pas l'air complète : copie-la en entier depuis le site du fournisseur.";
    const autre = prefixeDouteux(four.id, cle);
    if (autre) throw `Cette clé ressemble à une clé ${autre} : ajoute-la sur la ligne ${autre}.`;
    const { etat, modeles = [], modele = "" } = await testerCle(four.id, cle);
    if (etat === "refusee") throw `${four.editeur} refuse cette clé : vérifie-la, ou crée-en une nouvelle.`;
    const maintenant = new Date().toISOString();
    await modifierCoffre((d) => {
      d.cles_ia = d.cles_ia || {};
      d.cles_ia[four.id] = { cle, etat, modeles, modele, ajoutee_le: maintenant, testee_le: maintenant };
      d.ia = d.ia || {};
      if (!d.ia.fournisseur || !d.cles_ia[d.ia.fournisseur]) d.ia.fournisseur = four.id;
    });
    f.closest("dialog").close();
    f.reset();
    afficher({ garderDefilement: true });
    flash(ETATS_FLASH[etat](four));
  },

  async retirer_ia(f, v) {
    const four = fournisseur(v.fournisseur);
    await modifierCoffre((d) => {
      if (d.cles_ia) delete d.cles_ia[four.id];
      if (d.ia && d.ia.fournisseur === four.id) {
        const reste = Object.keys(d.cles_ia || {});
        if (reste.length) d.ia.fournisseur = reste[0];
        else delete d.ia.fournisseur;
      }
    });
    f.closest("dialog").close();
    afficher({ garderDefilement: true });
    flash(`Clé ${four.nom} retirée de ton coffre.`);
  },

  async supprimer(f, v) {
    await session.supprimerCompte(v.mdp);
    session = null;
    f.closest("dialog").close();
    fermerCoffre("Ton compte et ton coffre sont effacés.");
  },
};

for (const f of $$("form[data-formulaire]")) {
  const action = ACTIONS[f.dataset.formulaire];
  if (!action) continue;
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    effacerErreur(f);
    const boutons = $$("button", f);
    boutons.forEach((b) => { b.disabled = true; });
    f.setAttribute("aria-busy", "true");
    try {
      const v = valeurs(f);
      if ("identifiant" in v) v.identifiant = normaliserIdentifiant(v.identifiant);
      await action(f, v);
    } catch (e) {
      if (e instanceof ErreurApi && e.code === "session_requise") return fermerCoffre("Ta session a expiré : reconnecte-toi.");
      montrerErreur(f, e);
    } finally {
      boutons.forEach((b) => { b.disabled = false; });
      f.removeAttribute("aria-busy");
      if (f.dataset.formulaire === "cle") $("[data-cle-continuer]").disabled = !$("[data-cle-rangee]").checked;
    }
  });
}

// --- Boutons -------------------------------------------------------------------------------------

document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("button, a");
  if (!b) return;
  const ACTIONS_ANNONCES = ["filtreStatut", "oublierAnnonce", "evaluer", "evaluerToutes", "produireDossier", "telechargerPiece", "piece"];
  if (session && ACTIONS_ANNONCES.some((k) => k in b.dataset)) {
    if ("piece" in b.dataset) ev.preventDefault();
    try {
      await actionAnnonce(b);
    } catch (e) {
      if (session) flash(texteErreur(e), false);
    }
    return;
  }
  const ACTIONS_PARCOURS = ["ouvrirAjout", "fermerAjout", "passerEntretien", "reprendreElement", "retirerElement", "exporterParcours"];
  if (session && ACTIONS_PARCOURS.some((k) => k in b.dataset)) {
    try {
      await actionParcours(b);
      return;
    } catch (e) {
      if (session) flash(texteErreur(e), false);
      return;
    }
  }
  if (b.dataset.aller) {
    const ecran = b.dataset.aller;
    const id = $("[data-ecran]:not([hidden]) input[name=identifiant]");
    const cible = $(`[data-ecran="${ecran}"] input[name=identifiant]`);
    if (id && cible && !cible.value) cible.value = id.value;
    aller(ecran);
  } else if (b.dataset.ajouterIa) {
    ouvrirModale("modale-cle-ia", b.dataset.ajouterIa);
  } else if (b.dataset.retirerIa) {
    ouvrirModale("modale-retirer-ia", b.dataset.retirerIa);
  } else if (b.dataset.utiliserIa && session) {
    const four = fournisseur(b.dataset.utiliserIa);
    try {
      await modifierCoffre((d) => { d.ia = { ...(d.ia || {}), fournisseur: four.id }; });
      afficher({ garderDefilement: true });
      flash(`L'IA passe par ${four.nom}.`);
    } catch (e) {
      if (session) flash(texteErreur(e), false);
    }
  } else if (b.dataset.testerIa && session) {
    const four = fournisseur(b.dataset.testerIa);
    const k = session.donnees.cles_ia[four.id];
    b.disabled = true;
    b.setAttribute("aria-busy", "true");
    try {
      const { etat, modeles, modele } = await testerCle(four.id, k.cle);
      await modifierCoffre((d) => {
        const x = d.cles_ia[four.id];
        Object.assign(x, { etat, testee_le: new Date().toISOString() });
        if (modeles && modeles.length) {
          x.modeles = modeles;
          if (!modeles.includes(x.modele)) x.modele = modele;
        }
      });
      afficher({ garderDefilement: true });
      flash({ valide: `Clé ${four.nom} valide.`, limitee: `Clé ${four.nom} valide, mais ${four.editeur} limite les appels pour l'instant.`,
        refusee: `${four.editeur} refuse cette clé : remplace-la.`, injoignable: `${four.editeur} n'a pas répondu : réessaie plus tard.` }[etat],
        etat === "valide" || etat === "limitee");
    } catch (e) {
      if (session) flash(texteErreur(e), false);
    } finally {
      b.disabled = false;
      b.removeAttribute("aria-busy");
    }
  } else if (b.dataset.ouvrir) {
    const d = document.getElementById(b.dataset.ouvrir);
    $$("input", d).forEach((i) => { i.value = ""; });
    effacerErreur($("form", d));
    d.showModal();
  } else if ("fermerModale" in b.dataset) {
    b.closest("dialog").close();
  } else if ("fermerFlash" in b.dataset) {
    $("[data-flash]").hidden = true;
  } else if ("copierCle" in b.dataset) {
    const champ = $("[data-cle-recuperation]");
    try {
      await navigator.clipboard.writeText(champ.value);
      $("[data-copie-faite]").textContent = "Copiée.";
    } catch {
      champ.select();
      $("[data-copie-faite]").textContent = "Sélectionnée : copie-la avec Ctrl+C.";
    }
  } else if ("telechargerCle" in b.dataset) {
    const id = session ? session.identifiant : "piston";
    telecharger(`piston-cle-recuperation-${id}.txt`,
      `Clé de récupération Piston\nPseudonyme : ${id}\nClé : ${$("[data-cle-recuperation]").value}\n`, "text/plain");
  } else if ("exporter" in b.dataset && session) {
    telecharger(`piston-export-${session.identifiant}-${new Date().toISOString().slice(0, 10)}.json`, session.exporter(), "application/json");
  } else if ("deconnecter" in b.dataset && session) {
    try {
      await session.deconnecter();
    } finally {
      fermerCoffre("Tu es déconnecté.");
    }
  }
});

$("[data-cle-rangee]").addEventListener("change", (ev) => {
  $("[data-cle-continuer]").disabled = !ev.target.checked;
});

// --- Démarrage -----------------------------------------------------------------------------------

poserIcones();
// Après un rechargement, la reprise de l'onglet rouvre le coffre (reprise.js). Sinon, une session encore ouverte
// côté serveur ne suffit pas : on propose de rouvrir le coffre avec le mot de passe, pseudonyme déjà rempli.

(async () => {
  try {
    const s = await Session.reprendre(api, reprise);
    if (s) {
      ouvrirCoffre(s);
      return;
    }
  } catch {
    // serveur injoignable : on retombe sur l'écran de connexion
  }
  try {
    const s = await api("GET", "/session");
    if (s.ouverte && s.recuperation) {
      await api("DELETE", "/session");
    } else if (s.ouverte) {
      $("#connexion-identifiant").value = s.identifiant;
    }
  } catch {
    // serveur injoignable : l'écran de connexion le dira à l'envoi
  }
  aller("connexion");
})();
