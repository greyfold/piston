// Écrire dans le CV ou la lettre (onglet Dossier, _dossier.html) : un seul éditeur, quel que soit le format. La pièce
// s'affiche sur la page du Word (/dossier/<empreinte>/edition/<pièce>) et la feuille entière s'écrit, comme dans un
// traitement de texte : Entrée, Retour arrière, une sélection sur plusieurs paragraphes se comportent comme
// d'habitude. Seul le gras se met en forme (le bouton ou ⌘B) : le Word n'a pas d'autre effet. Coller colle du texte
// seul. Tout s'enregistre au fil de l'écriture, une seconde après la dernière frappe (cinq au plus pendant qu'on
// écrit sans s'arrêter) ; le serveur refait le Word et le PDF peu après. Ce qui reste à enregistrer part quand on
// quitte la page, ou avec un commentaire, pour que l'IA parte du texte qu'on a sous les yeux.
//
// Le Markdown renvoyé : les paragraphes qu'on n'a pas touchés tels qu'ils étaient écrits (data-source), les autres
// réécrits d'après leur balise (titre « # », section « ## », poste « ### », puce « - »), « ** » pour le gras.
// Sélectionner un passage le commente (champs.js) ; « Retravailler avec l'IA » confie le paragraphe où l'on écrit.
(function () {
  "use strict";
  var zone = document.querySelector("[data-edition]");
  if (!zone) return;
  var cadre = zone.querySelector("iframe[data-editeur]");
  var etat = zone.querySelector("[data-etat-edition]");
  var gras = zone.querySelector("[data-gras]");
  var retravailler = zone.querySelector("[data-retravailler]");
  var piece = zone.dataset.edition, adresse = zone.dataset.enregistrer;
  var PREFIXES = {h1: "# ", h2: "## ", h3: "### ", li: "- ", p: ""};
  var ATTENTE_MS = 1000, ATTENTE_MAX_MS = 5000, NOUVEL_ESSAI_MS = 5000;
  var doc = null, feuille = null, dernier = null;
  var version = 0, enregistree = 0, envoi = null, minuteur = null, debut = 0;

  // --- Markdown ---------------------------------------------------------------------------------------
  function genre(el) {
    if (el.tagName === "H1") return el.classList.contains("titre") ? "h1" : "h2";
    if (el.tagName === "H2") return "h3";
    if (el.tagName === "LI") return "li";
    return "p";
  }
  // Le texte d'un paragraphe, « ** » autour du gras, « \n » pour un retour à la ligne (Maj+Entrée).
  function enLigne(el) {
    var t = "";
    (function marcher(n, dejaGras) {
      n.childNodes.forEach(function (c) {
        if (c.nodeType === 3) { t += c.nodeValue; return; }
        if (c.nodeType !== 1) return;
        if (c.tagName === "BR") { t += "\n"; return; }
        if (c.tagName === "UL" || c.tagName === "OL") return;
        var g = !dejaGras && (/^(B|STRONG)$/.test(c.tagName) || /^(bold|bolder|[6-9]00)$/.test(c.style.fontWeight));
        if (!g) return marcher(c, dejaGras);
        var avant = t;
        t = "";
        marcher(c, true);
        var dedans = t.match(/^(\s*)([\s\S]*?)(\s*)$/);     // les espaces restent hors du gras
        t = avant + (dedans[2] ? dedans[1] + "**" + dedans[2] + "**" + dedans[3] : t);
      });
    })(el, false);
    return t;
  }
  function propre(l) {
    return l.replace(/[\t\r\f\v]+/g, " ").replace(/[  ]{2,}/g, " ").replace(/\*\*\*\*/g, "").replace(/\*\*\s*\*\*/g, " ").trim();
  }
  function markdown() {
    var lignes = [];
    function ajouter(l, espace) {
      if (!l) return;
      if (lignes.length && espace) lignes.push("");
      lignes.push(l);
    }
    function bloc(el) {
      var g = genre(el), texte = enLigne(el);
      if (el.dataset.source !== undefined && texte === el.dataset.initial && g === el.dataset.type) {
        return ajouter(el.dataset.source, el.dataset.espace);          // pas touché : tel qu'il était écrit
      }
      var parts = g === "p" ? texte.split("\n") : [texte.replace(/\n/g, " ")];
      var espace = el.dataset.source === undefined ? g === "p" : !!el.dataset.espace;
      parts.forEach(function (x, i) { ajouter((x = propre(x)) && PREFIXES[g] + x, i === 0 && espace); });
    }
    (function parcourir(parent) {
      parent.childNodes.forEach(function (n) {
        if (n.nodeType === 3) return ajouter(propre(n.nodeValue), true);
        if (n.nodeType !== 1 || n.tagName === "BR") return;
        if (n.tagName === "UL" || n.tagName === "OL") return n.querySelectorAll(":scope > li").forEach(bloc);
        if (n.tagName === "DIV" && n.querySelector("p, li, h1, h2, h3, ul, div")) return parcourir(n);
        bloc(n);
      });
    })(feuille);
    return lignes.join("\n") + "\n";
  }

  // --- Enregistrer au fil de l'écriture -------------------------------------------------------------------
  function montrer(classe, texte) {
    etat.className = "petit muet etat-edition" + (classe ? " " + classe : "");
    etat.textContent = texte;
  }
  function aEnregistrer() { return version !== enregistree; }
  function changement() {
    version++;
    zone.dataset.occupee = "";                  // la page ne se recharge pas tant que ce n'est pas enregistré
    montrer("attente", "Modifications en cours…");
    if (!debut) debut = Date.now();
    clearTimeout(minuteur);
    minuteur = setTimeout(enregistrer, Date.now() - debut > ATTENTE_MAX_MS ? 0 : ATTENTE_MS);
  }
  function corps() {
    var f = new FormData();
    f.append("piece", piece);
    f.append("contenu", markdown());
    return f;
  }
  function enregistrer() {
    clearTimeout(minuteur);
    minuteur = null;
    if (envoi || !feuille) return;              // la réponse en cours relancera s'il reste à faire
    if (!aEnregistrer()) return;
    var v = version;
    montrer("attente", "Enregistrement…");
    envoi = fetch(adresse, {method: "POST", body: corps(), credentials: "same-origin",
                            headers: {Accept: "application/json"}})
      .then(function (r) { return r.json().then(function (d) { return {ok: r.ok && d.ok, message: d.message}; }); })
      .catch(function () { return {ok: false, message: "Pas enregistré : l'application ne répond pas."}; })
      .then(function (res) {
        envoi = null;
        if (res.ok) {
          enregistree = v;
          debut = 0;
        }
        if (!res.ok) {
          montrer("erreur", res.message + " Nouvel essai dans un instant.");
          minuteur = setTimeout(enregistrer, NOUVEL_ESSAI_MS);
          return;
        }
        if (aEnregistrer()) return enregistrer();
        delete zone.dataset.occupee;
        montrer("", "Enregistré");
      });
  }
  // On quitte la page (un lien, un onglet, l'application qui se ferme) : ce qui reste part quand même.
  function partir() {
    if (!feuille || !aEnregistrer()) return;
    var f = corps();
    try {
      fetch(adresse, {method: "POST", body: f, credentials: "same-origin", keepalive: true,
                      headers: {Accept: "application/json"}});
    } catch (e) {
      if (navigator.sendBeacon) navigator.sendBeacon(adresse, f);
    }
    enregistree = version;
  }
  window.addEventListener("pagehide", partir);
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "hidden") partir(); });
  // Un commentaire, ou un paragraphe confié à l'IA : ce qui reste à enregistrer part avec lui, et l'est d'abord.
  ["modale-commentaire", "modale-commentaire-general", "modale-retravailler"].forEach(function (id) {
    var f = document.querySelector("#" + id + " form");
    if (!f) return;
    f.addEventListener("submit", function () {
      f.querySelectorAll("[data-contenu-edition]").forEach(function (x) { x.remove(); });
      if (!feuille || !aEnregistrer()) return;
      [["contenu", markdown()], ["contenu_piece", piece]].forEach(function (c) {
        var x = document.createElement("input");
        x.type = "hidden";
        x.name = c[0];
        x.value = c[1];
        x.dataset.contenuEdition = "";
        f.appendChild(x);
      });
      clearTimeout(minuteur);
      enregistree = version;
    });
  });

  // --- Écrire ---------------------------------------------------------------------------------------------
  function blocCourant() {
    var s = doc.getSelection();
    if (!s || !s.rangeCount) return null;
    var n = s.anchorNode, el = n && (n.nodeType === 1 ? n : n.parentElement);
    if (!el || !feuille.contains(el) || el === feuille) return null;
    return el.closest("li, p, h1, h2, h3, div");
  }
  function suivreSelection() {
    var b = blocCourant();
    if (b) dernier = b;
    retravailler.disabled = !b || !propre(enLigne(b));
    gras.setAttribute("aria-pressed", String(!!b && doc.queryCommandState("bold")));
  }
  function brancher(d) {
    doc = d;
    feuille = d.querySelector("main[contenteditable]");
    if (!feuille) return;
    try { d.execCommand("defaultParagraphSeparator", false, "p"); } catch (e) { /* navigateur sans ce réglage */ }
    feuille.querySelectorAll("[data-type]").forEach(function (el) { el.dataset.initial = enLigne(el); });
    feuille.addEventListener("beforeinput", function (ev) {
      if (/^format(?!Bold)|^insertFromDrop$|^insert(Un)?OrderedList$|^insertHorizontalRule$/.test(ev.inputType)) {
        ev.preventDefault();                    // le Word n'a que le gras
      }
    });
    feuille.addEventListener("input", changement);
    feuille.addEventListener("paste", function (ev) {
      ev.preventDefault();
      var t = ev.clipboardData ? ev.clipboardData.getData("text/plain") : "";
      t.replace(/\r/g, "").split(/\n+/).forEach(function (ligne, i) {
        if (i) d.execCommand("insertParagraph");
        d.execCommand("insertText", false, ligne.replace(/\t/g, " "));
      });
    });
    feuille.addEventListener("drop", function (ev) { ev.preventDefault(); });
    d.addEventListener("selectionchange", suivreSelection);
    d.addEventListener("keydown", function (ev) {
      if ((ev.metaKey || ev.ctrlKey) && (ev.key === "s" || ev.key === "S")) {
        ev.preventDefault();
        enregistrer();
      }
    });
  }
  function charger() {
    var d = cadre.contentDocument;
    if (d && d !== doc && d.querySelector("main[contenteditable]")) brancher(d);
  }
  cadre.addEventListener("load", charger);
  if (cadre.contentDocument && cadre.contentDocument.readyState === "complete") charger();

  gras.addEventListener("mousedown", function (ev) { ev.preventDefault(); });      // la sélection reste
  gras.addEventListener("click", function () {
    if (!doc) return;
    cadre.contentWindow.focus();
    doc.execCommand("bold");
    suivreSelection();
  });
  retravailler.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
  retravailler.addEventListener("click", function () {
    if (!dernier || !feuille || !feuille.contains(dernier)) return;
    var texte = propre(enLigne(dernier).replace(/\*\*/g, "").replace(/\n/g, " ")).slice(0, 2000);
    if (!texte) return;
    var m = document.getElementById("modale-retravailler");
    m.querySelector("[data-retravailler-passage]").value = texte;
    m.querySelector("[data-retravailler-citation]").textContent = texte;
    m.showModal();
    m.querySelector("textarea").focus();
  });
})();
