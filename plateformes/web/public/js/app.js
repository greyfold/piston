// Les écrans du compte : connexion, création, clé de récupération, mot de passe oublié, coffre ouvert.
// Aucune donnée personnelle dans le DOM au-delà de l'écran affiché ; la clé du coffre ne vit qu'en mémoire.

import { creerApi, ErreurApi } from "./api.js";
import { ErreurCrypto, MOT_DE_PASSE_MIN } from "./crypto.js";
import { normaliserIdentifiant, Session } from "./coffre.js";

const api = creerApi();
const INACTIVITE_MS = 30 * 60 * 1000;   // coffre refermé après 30 minutes sans rien faire
let session = null;
let minuterie = null;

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
  cle_recuperation_invalide: "Cette clé de récupération n'a pas le bon format (52 caractères).",
  cle_incorrecte: "Impossible d'ouvrir le coffre avec cette clé.",
  coffre_illisible: "Le coffre n'a pas pu être déchiffré.",
  reseau: "Le serveur ne répond pas. Vérifie ta connexion, puis réessaie.",
  coffre_trop_grand: "Ton coffre dépasse la taille permise.",
};

function texteErreur(e) {
  if (e instanceof ErreurApi && e.code === "trop_de_requetes" && Number.isInteger(e.details.reessayer_dans)) {
    const min = Math.max(1, Math.ceil(e.details.reessayer_dans / 60));
    return `Trop d'essais : réessaie dans ${min} minute${min > 1 ? "s" : ""}.`;
  }
  if (e && typeof e.code === "string" && e.code in MESSAGES) return MESSAGES[e.code];
  if (e instanceof ErreurCrypto) return "Le chiffrement a échoué dans ce navigateur.";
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

let delaiFlash = null;
function flash(texte) {
  const f = $("[data-flash]");
  $("[data-flash-texte]", f).textContent = texte;
  f.hidden = false;
  clearTimeout(delaiFlash);
  delaiFlash = setTimeout(() => { f.hidden = true; }, 5000);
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

function ouvrirCoffre(s) {
  session = s;
  viderMotsDePasse();
  $("[data-identifiant]").textContent = s.identifiant;
  majVersion();
  aller("coffre");
  surveillerInactivite();
}

function majVersion() {
  $("[data-version]").textContent = session ? `Coffre enregistré (version ${session.version})` : "";
}

function fermerCoffre(message) {
  if (session) session.oublier();
  session = null;
  clearTimeout(minuterie);
  viderMotsDePasse();
  for (const d of $$("dialog[open]")) d.close();
  aller("connexion");
  if (message) flash(message);
}

function relancerMinuterie() {
  clearTimeout(minuterie);
  if (session) minuterie = setTimeout(() => fermerCoffre("Coffre refermé après 30 minutes d'inactivité."), INACTIVITE_MS);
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
    const { session: s, cleRecuperation } = await occupe("Création du compte et chiffrement du coffre…", () =>
      Session.creer(api, v.identifiant, v.mdp));
    viderMotsDePasse();
    session = s;
    montrerCle(cleRecuperation, () => ouvrirCoffre(s));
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
    montrerCle(cle, () => {
      aller("coffre");
      flash("Nouvelle clé de récupération en place.");
    });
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
  if (b.dataset.aller) {
    const ecran = b.dataset.aller;
    const id = $("[data-ecran]:not([hidden]) input[name=identifiant]");
    const cible = $(`[data-ecran="${ecran}"] input[name=identifiant]`);
    if (id && cible && !cible.value) cible.value = id.value;
    aller(ecran);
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
// Une session encore ouverte côté serveur ne suffit pas : la clé du coffre a été oubliée avec la page.
// On propose de la rouvrir avec le mot de passe, pseudonyme déjà rempli.

(async () => {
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
