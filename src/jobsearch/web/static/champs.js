// Champs du design system Nexus, sans React : PhoneField, DateField (mode date de naissance) et lignes répétables.
// Même comportement que src/components/PhoneField.jsx et DateField.jsx du dépôt design-system.
(function () {
  "use strict";
  var LOCALE = "fr-CH";

  /* ---------------------------------------------------------------- PhoneField */

  var MASQUES = {
    CH: "## ### ## ##", FR: "# ## ## ## ##", DE: "### ########", GB: "#### ######", BE: "### ## ## ##",
    NL: "# ########", IT: "### ### ####", ES: "### ## ## ##", PT: "### ### ###", AT: "### #######",
    LU: "### ### ###", IE: "## ### ####", DK: "## ## ## ##", NO: "### ## ###", PL: "### ### ###",
    AU: "### ### ###", JP: "## #### ####", CN: "### #### ####", IN: "##### #####", BR: "## #####-####",
    MX: "## #### ####"
  };
  var ZERO_NATIONAL = ["CH", "FR", "DE", "GB", "GG", "JE", "IM", "BE", "NL", "AT", "IE", "AU", "NZ", "JP", "IN", "ZA"];
  var chiffres = function (s) { return String(s || "").replace(/\D/g, ""); };

  function masque(pays, indicatif) { return MASQUES[pays] || (indicatif === "1" ? "(###) ###-####" : null); }
  function maxChiffres(pays, indicatif) {
    var m = masque(pays, indicatif);
    return m ? (m.match(/#/g) || []).length : 15 - indicatif.length;
  }
  function appliquer(ch, m) {
    if (!m) return ch;
    var out = "", i = 0;
    for (var k = 0; k < m.length && i < ch.length; k++) out += m[k] === "#" ? ch[i++] : m[k];
    return out;
  }
  function national(brut, pays, indicatif) {
    var t = String(brut || "").trim();
    if (indicatif && t.indexOf("+" + indicatif) === 0) t = t.slice(indicatif.length + 1);
    else if (indicatif && t.indexOf("00" + indicatif) === 0) t = t.slice(indicatif.length + 2);
    var ch = chiffres(t);
    if (ZERO_NATIONAL.indexOf(pays) >= 0 && ch[0] === "0") ch = ch.slice(1);
    return ch.slice(0, maxChiffres(pays, indicatif));
  }
  function apresChiffres(texte, n) {
    if (n <= 0) return 0;
    for (var i = 0, vus = 0; i < texte.length; i++) if (/\d/.test(texte[i]) && ++vus === n) return i + 1;
    return texte.length;
  }

  function telephone(bloc) {
    var select = bloc.querySelector("select"), saisie = bloc.querySelector("input[type=tel]");
    var cache = bloc.querySelector("input[type=hidden]");
    var iso = bloc.querySelector(".iso"), code = bloc.querySelector(".code");

    // Noms des pays dans la langue de la page, triés : « Suisse (+41) ».
    try {
      var noms = new Intl.DisplayNames([LOCALE], { type: "region" });
      var options = Array.prototype.slice.call(select.options);
      options.forEach(function (o) { o.textContent = (noms.of(o.value) || o.value) + " (+" + o.dataset.indicatif + ")"; });
      options.sort(function (a, b) { return a.textContent.localeCompare(b.textContent, LOCALE); });
      var choisi = select.value;
      options.forEach(function (o) { select.appendChild(o); });
      select.value = choisi;
    } catch (e) { /* noms laissés en codes ISO */ }

    var ancien = saisie.value;
    function etat() {
      var o = select.options[select.selectedIndex];
      return { pays: select.value, indicatif: o ? o.dataset.indicatif : "" };
    }
    function rendre(ch, curseur) {
      var e = etat(), m = masque(e.pays, e.indicatif);
      ch = ch.slice(0, maxChiffres(e.pays, e.indicatif));
      saisie.value = appliquer(ch, m);
      saisie.placeholder = m ? m.replace(/#/g, "0") : "";
      cache.value = ch ? "+" + e.indicatif + " " + saisie.value : "";
      iso.textContent = e.pays;
      code.textContent = "+" + e.indicatif;
      ancien = saisie.value;
      if (curseur !== undefined && document.activeElement === saisie) {
        var p = apresChiffres(saisie.value, curseur);
        saisie.setSelectionRange(p, p);
      }
    }
    saisie.addEventListener("input", function () {
      var e = etat(), brut = saisie.value;
      var ch = national(brut, e.pays, e.indicatif), avant = chiffres(ancien);
      var curseur = chiffres(brut.slice(0, saisie.selectionStart == null ? brut.length : saisie.selectionStart)).length;
      // Effacer un séparateur ne retire aucun chiffre : on retire celui d'avant.
      if (ch === avant && brut.length < ancien.length && curseur > 0) {
        ch = avant.slice(0, curseur - 1) + avant.slice(curseur);
        curseur -= 1;
      }
      rendre(ch, curseur);
    });
    select.addEventListener("change", function () { rendre(chiffres(saisie.value)); });
    select.addEventListener("focus", function () { bloc.classList.add("indicatif-focus"); });
    select.addEventListener("blur", function () { bloc.classList.remove("indicatif-focus"); });
    rendre(chiffres(saisie.value));
  }

  /* ---------------------------------------------------------------- DateField */

  var pad = function (n, l) { return String(n).padStart(l || 2, "0"); };
  var reel = function (y, m, d) { var t = new Date(y, m, d); return t.getFullYear() === y && t.getMonth() === m && t.getDate() === d; };
  var versIso = function (p) { return pad(p.y, 4) + "-" + pad(p.m + 1) + "-" + pad(p.d); };
  var deDate = function (t) { return { y: t.getFullYear(), m: t.getMonth(), d: t.getDate() }; };
  var comparer = function (a, b) { return versIso(a).localeCompare(versIso(b)); };
  function lireIso(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || "");
    if (!m) return null;
    var y = +m[1], mo = +m[2] - 1, d = +m[3];
    return reel(y, mo, d) ? { y: y, m: mo, d: d } : null;
  }
  function lireTexte(t) {
    var g = String(t || "").trim().split(/\D+/).filter(Boolean);   // jour, mois, année (ordre fr-CH)
    if (g.length !== 3 || g[2].length !== 4) return null;
    var y = +g[2], mo = +g[1] - 1, d = +g[0];
    return reel(y, mo, d) ? { y: y, m: mo, d: d } : null;
  }
  var texte = function (p) { return p ? pad(p.d) + "." + pad(p.m + 1) + "." + pad(p.y, 4) : ""; };
  var plusJours = function (p, n) { return deDate(new Date(p.y, p.m, p.d + n)); };
  function plusMois(p, n) {
    var c = new Date(p.y, p.m + n, 1), dernier = new Date(c.getFullYear(), c.getMonth() + 1, 0).getDate();
    return { y: c.getFullYear(), m: c.getMonth(), d: Math.min(p.d, dernier) };
  }

  function date(bloc) {
    var saisie = bloc.querySelector("input[type=text]"), cache = bloc.querySelector("input[type=hidden]");
    var bouton = bloc.querySelector(".ouvrir-calendrier"), erreur = bloc.querySelector(".erreur-champ");
    var naissance = bloc.hasAttribute("data-naissance");
    var auj = deDate(new Date());
    var min = naissance ? plusMois(auj, -12 * 120) : null, max = naissance ? auj : null;
    var vue0 = naissance ? plusMois(auj, -12 * 30) : auj;
    var fmtLong = new Intl.DateTimeFormat(LOCALE, { dateStyle: "long" });
    var fmtComplet = new Intl.DateTimeFormat(LOCALE, { dateStyle: "full" });
    var fmtMois = new Intl.DateTimeFormat(LOCALE, { month: "long" });
    var fmtJour = new Intl.DateTimeFormat(LOCALE, { weekday: "short" });
    var premierJour = 1;                                   // lundi
    var panneau = null, actif = null;

    var borne = function (p) { if (min && comparer(p, min) < 0) return min; if (max && comparer(p, max) > 0) return max; return p; };
    var dansBornes = function (p) { return !(min && comparer(p, min) < 0) && !(max && comparer(p, max) > 0); };

    function poser(p) {
      cache.value = p ? versIso(p) : "";
      saisie.value = texte(p);
      montrerErreur("");
    }
    function montrerErreur(msg) {
      erreur.textContent = msg; erreur.hidden = !msg;
      bloc.classList.toggle("invalide", !!msg);
      if (msg) saisie.setAttribute("aria-invalid", "true"); else saisie.removeAttribute("aria-invalid");
    }

    saisie.addEventListener("input", function () {
      var p = lireTexte(saisie.value);
      cache.value = p && dansBornes(p) ? versIso(p) : "";
      montrerErreur("");
      if (p && panneau) { actif = borne(p); dessiner(false); }
    });
    saisie.addEventListener("blur", function (e) {
      if (bloc.contains(e.relatedTarget) || (panneau && panneau.contains(e.relatedTarget))) return;
      if (!saisie.value.trim()) { cache.value = ""; montrerErreur(""); return; }
      var p = lireTexte(saisie.value);
      if (!p) montrerErreur("Saisis une date au format JJ.MM.AAAA.");
      else if (!dansBornes(p)) montrerErreur("Choisis une date entre le " + fmtLong.format(new Date(min.y, min.m, min.d)) + " et le " + fmtLong.format(new Date(max.y, max.m, max.d)) + ".");
      else poser(p);
    });
    saisie.addEventListener("click", function () { if (!panneau) ouvrir(false); });
    saisie.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); panneau ? focusJour() : ouvrir(true); }
      if (e.key === "Escape" && panneau) { e.preventDefault(); fermer(true); }
    });
    bouton.addEventListener("click", function () { panneau ? fermer(false) : ouvrir(true); });

    function ouvrir(focus) {
      var choisi = lireIso(cache.value);
      actif = borne(choisi || vue0);
      panneau = document.createElement("div");
      panneau.className = "panneau-date";
      panneau.setAttribute("role", "dialog");
      panneau.setAttribute("aria-label", "Calendrier");
      // Dans une modale, le calendrier s'ouvre dans la modale : posé sur la page, il resterait sous elle.
      (bloc.closest("dialog") || document.body).appendChild(panneau);
      bouton.setAttribute("aria-expanded", "true");
      dessiner(false);
      placer();
      void panneau.offsetWidth;                         // état de départ posé, puis l'entrée (160 ms)
      panneau.classList.add("ouvert");
      if (focus) {
        var annee = panneau.querySelector("select.annee");
        if (naissance && !choisi && annee) annee.focus({ preventScroll: true }); else focusJour();
      }
      document.addEventListener("mousedown", dehors, true);
      document.addEventListener("focusin", dehors, true);
      window.addEventListener("resize", placer);
      window.addEventListener("scroll", placer, true);
    }
    function fermer(rendreFocus) {
      if (!panneau) return;
      panneau.remove(); panneau = null;
      bouton.setAttribute("aria-expanded", "false");
      document.removeEventListener("mousedown", dehors, true);
      document.removeEventListener("focusin", dehors, true);
      window.removeEventListener("resize", placer);
      window.removeEventListener("scroll", placer, true);
      if (rendreFocus) saisie.focus({ preventScroll: true });
    }
    function dehors(e) { if (panneau && !panneau.contains(e.target) && !bloc.contains(e.target)) fermer(false); }
    function placer() {
      if (!panneau) return;
      var r = saisie.getBoundingClientRect(), h = panneau.offsetHeight, l = panneau.offsetWidth, ecart = 8;
      var haut = r.bottom + ecart;
      if (haut + h > window.innerHeight - ecart && r.top - ecart - h >= ecart) haut = r.top - ecart - h;
      panneau.style.top = haut + "px";
      panneau.style.left = Math.max(ecart, Math.min(r.left, window.innerWidth - l - ecart)) + "px";
    }
    function focusJour() {
      var b = panneau && panneau.querySelector("button[tabindex='0']");
      if (b) b.focus({ preventScroll: true });
    }
    function choisir(p) { poser(p); fermer(true); }

    function dessiner(focus) {
      var choisi = lireIso(cache.value);
      panneau.innerHTML = "";
      // En-tête : flèches et listes mois + année (mode date de naissance : on tape « 1990 » pour y sauter).
      var tete = el("div", "tete");
      var prec = fleche("Mois précédent", "m15 6-6 6 6 6", -1), suiv = fleche("Mois suivant", "m9 6 6 6-6 6", 1);
      var mois = el("select", "mois"); mois.setAttribute("aria-label", "Mois");
      for (var m = 0; m < 12; m++) mois.appendChild(option(m, fmtMois.format(new Date(2000, m, 1)), m === actif.m));
      var annee = el("select", "annee"); annee.setAttribute("aria-label", "Année");
      for (var y = max ? max.y : auj.y + 10; y >= (min ? min.y : auj.y - 120); y--) annee.appendChild(option(y, y, y === actif.y));
      mois.addEventListener("change", function () { aller(actif.y, +mois.value); });
      annee.addEventListener("change", function () { aller(+annee.value, actif.m); });
      var listes = el("div", "listes"); listes.appendChild(mois); listes.appendChild(annee);
      tete.appendChild(prec); tete.appendChild(listes); tete.appendChild(suiv);
      panneau.appendChild(tete);

      var grille = el("div", "grille"); grille.setAttribute("role", "grid");
      var entete = el("div", "semaine jours-semaine"); entete.setAttribute("role", "row");
      for (var j = 0; j < 7; j++) {
        var lundi = new Date(2024, 0, 1 + ((premierJour + j) % 7) - 1);   // le 1er janvier 2024 est un lundi
        var th = el("span", ""); th.setAttribute("role", "columnheader");
        th.textContent = fmtJour.format(lundi).replace(".", "");
        entete.appendChild(th);
      }
      grille.appendChild(entete);
      var debut = new Date(actif.y, actif.m, 1), decalage = (debut.getDay() - premierJour + 7) % 7;
      var jour = { y: actif.y, m: actif.m, d: 1 - decalage };
      for (var s = 0; s < 6; s++) {
        var ligne = el("div", "semaine"); ligne.setAttribute("role", "row");
        for (var k = 0; k < 7; k++) {
          var p = deDate(new Date(jour.y, jour.m, jour.d + s * 7 + k));
          var b = el("button", "jour");
          b.type = "button";
          b.textContent = p.d;
          b.setAttribute("role", "gridcell");
          b.setAttribute("aria-label", fmtComplet.format(new Date(p.y, p.m, p.d)));
          b.tabIndex = comparer(p, actif) === 0 ? 0 : -1;
          if (p.m !== actif.m) b.classList.add("hors-mois");
          if (choisi && comparer(p, choisi) === 0) { b.classList.add("choisi"); b.setAttribute("aria-selected", "true"); }
          if (comparer(p, auj) === 0) { b.classList.add("aujourdhui"); b.setAttribute("aria-current", "date"); }
          if (!dansBornes(p)) b.disabled = true;
          (function (q) { b.addEventListener("click", function () { choisir(q); }); })(p);
          ligne.appendChild(b);
        }
        grille.appendChild(ligne);
      }
      grille.addEventListener("keydown", clavier);
      panneau.appendChild(grille);
      var annonce = el("p", "annonce"); annonce.setAttribute("aria-live", "polite");
      annonce.textContent = fmtMois.format(new Date(actif.y, actif.m, 1)) + " " + actif.y;
      panneau.appendChild(annonce);
      panneau.addEventListener("keydown", function (e) {
        if (e.key === "Escape") { e.preventDefault(); fermer(true); }
        if (e.key === "Tab") {
          var arrets = panneau.querySelectorAll("button:not([disabled]):not([tabindex='-1']), select");
          var bord = e.shiftKey ? arrets[0] : arrets[arrets.length - 1];
          if (document.activeElement === bord) { e.preventDefault(); fermer(true); }
        }
      });
      if (focus) focusJour();

      function fleche(nom, trace, sens) {
        var f = el("button", "fleche"); f.type = "button"; f.setAttribute("aria-label", nom);
        f.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + trace + '"/></svg>';
        var cible = plusMois(actif, sens);
        if ((sens < 0 && min && comparer({ y: cible.y, m: cible.m, d: new Date(cible.y, cible.m + 1, 0).getDate() }, min) < 0) ||
            (sens > 0 && max && comparer({ y: cible.y, m: cible.m, d: 1 }, max) > 0)) f.disabled = true;
        f.addEventListener("click", function () { aller(cible.y, cible.m); });
        return f;
      }
    }
    function aller(y, m) {
      var dernier = new Date(y, m + 1, 0).getDate();
      actif = borne({ y: y, m: m, d: Math.min(actif.d, dernier) });
      var liste = document.activeElement && document.activeElement.tagName === "SELECT" ? document.activeElement.className : "";
      dessiner(false);
      var memeListe = liste && panneau.querySelector("select." + liste);
      if (memeListe) memeListe.focus({ preventScroll: true });
    }
    function clavier(e) {
      var touches = {
        ArrowLeft: function () { return plusJours(actif, -1); }, ArrowRight: function () { return plusJours(actif, 1); },
        ArrowUp: function () { return plusJours(actif, -7); }, ArrowDown: function () { return plusJours(actif, 7); },
        Home: function () { return plusJours(actif, -((new Date(actif.y, actif.m, actif.d).getDay() - premierJour + 7) % 7)); },
        End: function () { return plusJours(actif, 6 - ((new Date(actif.y, actif.m, actif.d).getDay() - premierJour + 7) % 7)); },
        PageUp: function () { return plusMois(actif, e.shiftKey ? -12 : -1); },
        PageDown: function () { return plusMois(actif, e.shiftKey ? 12 : 1); }
      };
      if (touches[e.key]) { e.preventDefault(); actif = borne(touches[e.key]()); dessiner(true); }
      else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); if (dansBornes(actif)) choisir(actif); }
    }
  }

  /* ------------------------------------------------------- Lignes répétables */

  function viderLigne(ligne) { ligne.querySelectorAll("input, select").forEach(function (i) { i.value = ""; }); }

  // La ligne vide du bas, ou une nouvelle, copiée de la dernière puis vidée.
  function ligneLibre(liste) {
    var toutes = liste.querySelectorAll("[data-ligne]"), derniere = toutes[toutes.length - 1];
    var vide = Array.prototype.every.call(derniere.querySelectorAll("input, select"), function (i) { return !i.value.trim(); });
    if (vide) return derniere;
    var cible = derniere.cloneNode(true);
    viderLigne(cible);
    liste.appendChild(cible);
    return cible;
  }

  function lignes(bloc) {
    var liste = bloc.querySelector("[data-lignes]"), ajouter = bloc.querySelector("[data-ajouter-ligne]");
    if (!liste || !ajouter) return;
    var toutes = function () { return liste.querySelectorAll("[data-ligne]"); };
    var vider = viderLigne;
    ajouter.hidden = false;
    ajouter.addEventListener("click", function () { ligneLibre(liste).querySelector("input, select").focus(); });
    liste.addEventListener("click", function (e) {
      var bouton = e.target.closest("[data-retirer-ligne]");
      if (!bouton) return;
      var ligne = bouton.closest("[data-ligne]");
      if (toutes().length === 1) { vider(ligne); ligne.querySelector("input, select").focus(); return; }
      var voisine = ligne.nextElementSibling || ligne.previousElementSibling;
      ligne.remove();
      (voisine && voisine.matches("[data-ligne]") ? voisine.querySelector("input") : ajouter).focus();
    });
  }

  /* --------------------------------------------- Liste déroulante avec recherche */

  var numeroListe = 0;
  function plier(t) { return String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim(); }
  function libelleChoisi(select) { return select.value ? select.options[select.selectedIndex].textContent : ""; }

  // Le <select> du serveur reste le champ envoyé : il passe, caché, derrière une saisie qui filtre ses options.
  // Toutes les listes déroulantes prennent cette forme ; sans [data-liste-recherche], la saisie ne s'écrit pas
  // (.sans-recherche) : on choisit dans le panneau, au clavier les flèches et la première lettre.
  function sansRecherche(boite) { return boite.classList.contains("sans-recherche"); }
  function listeRecherche(select) {
    var boite = el("div", "liste-recherche"), saisie = el("input"), panneau = el("ul", "panneau-liste");
    if (!select.hasAttribute("data-liste-recherche")) boite.classList.add("sans-recherche");
    saisie.type = "text"; saisie.autocomplete = "off"; saisie.spellcheck = false;
    if (select.options.length && !select.options[0].value) saisie.placeholder = select.options[0].textContent;
    if (select.disabled) saisie.disabled = true;
    saisie.setAttribute("role", "combobox"); saisie.setAttribute("aria-autocomplete", "list");
    saisie.setAttribute("aria-expanded", "false"); saisie.setAttribute("aria-label", select.getAttribute("aria-label") || "");
    saisie.value = libelleChoisi(select);
    panneau.setAttribute("role", "listbox"); panneau.hidden = true;
    if (select.required) { saisie.required = true; select.required = false; }   // un champ caché ne peut pas recevoir l'alerte
    select.parentNode.insertBefore(boite, select);
    boite.appendChild(saisie); boite.appendChild(panneau); boite.appendChild(select);
    select.hidden = true;
  }

  // Les valeurs déjà choisies dans la même colonne des autres lignes : elles ne sont plus proposées ici
  // (liste avec recherche seulement : un niveau ou un type se répète d'une ligne à l'autre).
  function prisesAilleurs(boite) {
    var liste = boite.closest("[data-lignes]"), nom = boite.querySelector("select").name, prises = {};
    if (liste && !sansRecherche(boite)) liste.querySelectorAll(".liste-recherche select").forEach(function (s) {
      if (s.value && s.name === nom && !boite.contains(s)) prises[plier(s.value)] = true;
    });
    return prises;
  }

  function activer(boite, item) {
    var saisie = boite.querySelector("input"), ancien = boite.querySelector("li.actif");
    if (ancien) ancien.classList.remove("actif");
    if (!item) { saisie.removeAttribute("aria-activedescendant"); return; }
    item.classList.add("actif");
    saisie.setAttribute("aria-activedescendant", item.id);
    item.scrollIntoView({block: "nearest"});
  }

  // Ouvre le panneau sur les options qui contiennent tous les mots du filtre, celles qui commencent par lui
  // d'abord ; les groupes du <select> (optgroup) gardent leur ordre et leur titre.
  function ouvrirListe(boite, filtre) {
    var saisie = boite.querySelector("input"), panneau = boite.querySelector("ul"), select = boite.querySelector("select");
    var prises = prisesAilleurs(boite), cle = plier(filtre || "").trim(), mots = cle.split(/\s+/).filter(Boolean);
    var groupes = [], parGroupe = new Map(), n = 0;
    // Sans recherche, le choix vide (« Toutes les sources ») se choisit aussi, sauf dans un champ obligatoire.
    var videChoisi = sansRecherche(boite) && !saisie.required;
    Array.prototype.forEach.call(select.options, function (o) {
      if (o.disabled || (!o.value && !videChoisi) || (o.value && prises[plier(o.value)])) return;
      var texte = plier(o.textContent);
      if (!mots.every(function (m) { return texte.indexOf(m) >= 0; })) return;
      var g = o.parentNode.tagName === "OPTGROUP" ? o.parentNode : null;
      if (!parGroupe.has(g)) { parGroupe.set(g, {g: g, debut: [], suite: []}); groupes.push(parGroupe.get(g)); }
      parGroupe.get(g)[texte.indexOf(cle) === 0 ? "debut" : "suite"].push(o);
    });
    panneau.id = "liste-recherche-" + (++numeroListe);          // une ligne ajoutée est une copie : identifiant refait
    panneau.textContent = "";
    groupes.forEach(function (x) {
      if (x.g && x.g.label) {
        var titre = el("li", "groupe");
        titre.textContent = x.g.label; titre.setAttribute("role", "presentation");
        panneau.appendChild(titre);
      }
      x.debut.concat(x.suite).forEach(function (o) {
        var item = el("li");
        item.id = panneau.id + "-" + (n++); item.textContent = o.textContent;
        if (o.title) item.title = o.title;
        item.setAttribute("role", "option"); item.setAttribute("data-valeur", o.value);
        item.setAttribute("aria-selected", o.value === select.value ? "true" : "false");
        panneau.appendChild(item);
      });
    });
    if (!panneau.firstChild) {
      var vide = el("li", "vide");
      vide.textContent = "Aucun résultat"; vide.setAttribute("role", "presentation");
      panneau.appendChild(vide);
    }
    panneau.hidden = false;
    saisie.setAttribute("aria-expanded", "true"); saisie.setAttribute("aria-controls", panneau.id);
    activer(boite, (!cle && panneau.querySelector("[aria-selected=true]")) || panneau.querySelector("[role=option]"));
  }

  function fermerListe(boite) {
    var saisie = boite.querySelector("input"), panneau = boite.querySelector("ul");
    panneau.hidden = true; panneau.textContent = "";
    saisie.setAttribute("aria-expanded", "false"); saisie.removeAttribute("aria-activedescendant");
  }

  function choisirDansListe(boite, valeur) {
    var saisie = boite.querySelector("input"), select = boite.querySelector("select"), avant = select.value;
    select.value = valeur;
    saisie.value = libelleChoisi(select);
    fermerListe(boite);
    if (select.value !== avant) select.dispatchEvent(new Event("change", {bubbles: true}));   // pas d'envoi d'un filtre inchangé
  }

  // En quittant la saisie : vidée, plus rien n'est choisi ; un nom écrit en entier est choisi ; sinon le choix d'avant revient.
  function quitterListe(boite) {
    var saisie = boite.querySelector("input"), select = boite.querySelector("select");
    var cle = plier(saisie.value), prises = prisesAilleurs(boite);
    var exacte = cle && Array.prototype.filter.call(select.options, function (o) {
      return o.value && !prises[plier(o.value)] && plier(o.textContent) === cle;
    })[0];
    if (!cle) choisirDansListe(boite, "");
    else if (exacte) choisirDansListe(boite, exacte.value);
    else { saisie.value = libelleChoisi(select); fermerListe(boite); }
  }

  function boiteDe(cible) { return cible.closest ? cible.closest(".liste-recherche") : null; }
  function saisieDe(e) { return e.target.matches && e.target.matches(".liste-recherche input") ? boiteDe(e.target) : null; }

  // À l'écoute du document : une ligne ajoutée (copie de la dernière) marche sans rien rebrancher.
  document.addEventListener("input", function (e) { var b = saisieDe(e); if (b) ouvrirListe(b, e.target.value); });
  document.addEventListener("focusout", function (e) { var b = saisieDe(e); if (b) quitterListe(b); });
  document.addEventListener("mousedown", function (e) {
    var boite = boiteDe(e.target);
    if (!boite) return;
    var item = e.target.closest("li");
    if (item) {                                       // le clic ne prend pas le focus à la saisie
      e.preventDefault();
      if (item.hasAttribute("data-valeur")) choisirDansListe(boite, item.getAttribute("data-valeur"));
    } else if (e.target.matches("input") && !e.target.disabled) {
      if (boite.querySelector("ul").hidden) {
        ouvrirListe(boite, ""); if (!sansRecherche(boite)) e.target.select(); e.preventDefault(); e.target.focus();
      } else fermerListe(boite);
    }
  });
  // Sans recherche, la saisie n'accepte ni frappe, ni collage, ni dépôt : elle ne montre que le choix.
  document.addEventListener("beforeinput", function (e) {
    var b = saisieDe(e);
    if (b && sansRecherche(b)) e.preventDefault();
  });
  var frappe = "", finFrappe = 0;
  // Première(s) lettre(s) tapée(s) : comme une liste native, on va à l'option qui commence ainsi.
  function allerALettre(boite, touche) {
    var maintenant = Date.now();
    frappe = maintenant - finFrappe < 700 ? frappe + touche : touche;
    finFrappe = maintenant;
    var panneau = boite.querySelector("ul");
    if (panneau.hidden) ouvrirListe(boite, "");
    var cle = plier(frappe), items = panneau.querySelectorAll("[role=option]");
    var item = Array.prototype.filter.call(items, function (li) { return plier(li.textContent).indexOf(cle) === 0; })[0];
    if (item) activer(boite, item);
  }
  document.addEventListener("keydown", function (e) {
    var boite = saisieDe(e);
    if (!boite) return;
    var panneau = boite.querySelector("ul"), items = panneau.querySelectorAll("[role=option]");
    var rang = Array.prototype.indexOf.call(items, panneau.querySelector("li.actif"));
    if (sansRecherche(boite) && e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      allerALettre(boite, e.key);
      return;
    }
    if (sansRecherche(boite) && (e.key === " " || e.key === "Enter") && panneau.hidden) {
      e.preventDefault();                             // Espace ou Entrée ouvre la liste, comme un <select>
      ouvrirListe(boite, "");
      return;
    }
    if (sansRecherche(boite) && e.key === " " && !panneau.hidden) {
      e.preventDefault();
      if (rang >= 0) choisirDansListe(boite, items[rang].getAttribute("data-valeur"));
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (panneau.hidden) { ouvrirListe(boite, ""); return; }
      if (items.length) activer(boite, items[(rang + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]);
    } else if (e.key === "Enter" && !panneau.hidden) {
      e.preventDefault();                             // Entrée choisit, sans envoyer le formulaire
      if (rang >= 0) choisirDansListe(boite, items[rang].getAttribute("data-valeur"));
    } else if (e.key === "Escape" && !panneau.hidden) {
      e.preventDefault();
      e.target.value = libelleChoisi(boite.querySelector("select"));
      fermerListe(boite);
    }
  });

  /* ------------------------------------------------ Postes proposés par l'IA */

  // « Ajouter » : le poste proposé passe dans les lignes du champ « Postes recherchés », juste au-dessus.
  function reprendrePoste(bouton) {
    var bloc = bouton.closest("[data-postes-proposes]"), champ = bloc.previousElementSibling;
    var liste = champ && champ.matches("[data-champ-lignes]") ? champ.querySelector("[data-lignes]") : null;
    if (!liste) return;
    var ligne = ligneLibre(liste), champs = ligne.querySelectorAll("input");
    champs[0].value = bouton.getAttribute("data-intitule");
    if (champs[1]) champs[1].value = bouton.getAttribute("data-variantes");
    var item = bouton.closest("li"), ul = item.parentNode;
    item.remove();
    if (!ul.querySelector("li")) {                    // plus rien à reprendre : la liste et son titre s'en vont
      var intro = ul.previousElementSibling;
      if (intro && intro.matches(".champ-intro")) intro.remove();
      ul.remove();
    }
    champs[0].focus();
  }

  // « Proposer des postes » : l'appel à l'IA, puis le bloc rendu par le serveur remplace l'ancien.
  function proposerPostes(bouton) {
    var bloc = bouton.closest("[data-postes-proposes]");
    var attente = bloc.querySelector("[data-attente]"), erreur = bloc.querySelector("[data-erreur]");
    bouton.disabled = true; bouton.setAttribute("aria-busy", "true");
    attente.hidden = false; erreur.hidden = true;
    fetch("/profil/postes/proposer", {method: "POST", credentials: "same-origin"})
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.ok) throw new Error(d.erreur || "échec");
        var tmp = document.createElement("div");
        tmp.innerHTML = d.html;
        var neuf = tmp.querySelector("[data-postes-proposes]");
        bloc.replaceWith(neuf);
        var premier = neuf.querySelector("[data-ajouter-poste], [data-proposer-postes]");
        if (premier) premier.focus();
      })
      .catch(function (e) {
        attente.hidden = true;
        bouton.disabled = false; bouton.removeAttribute("aria-busy");
        erreur.hidden = false;
        erreur.textContent = "L'IA n'a pas pu proposer de postes (" + e.message + ").";
      });
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-ajouter-poste]");
    if (b) { reprendrePoste(b); return; }
    b = e.target.closest("[data-proposer-postes]");
    if (b && !b.disabled) proposerPostes(b);
  });

  function el(tag, classe) { var e = document.createElement(tag); if (classe) e.className = classe; return e; }
  function option(v, t, choisi) { var o = document.createElement("option"); o.value = v; o.textContent = t; o.selected = choisi; return o; }

  /* ------------------------------------- Position gardée après un enregistrement */

  // Un formulaire [data-garder-position] qui revient sur sa page : elle se rouvre là où on l'a quittée.
  (function () {
    var cle = "position:" + location.pathname, y = null;
    try { y = sessionStorage.getItem(cle); sessionStorage.removeItem(cle); } catch (e) {}
    if (y !== null) window.scrollTo(0, parseInt(y, 10) || 0);
    document.addEventListener("submit", function (e) {
      if (!e.target.matches("form[data-garder-position]")) return;
      try { sessionStorage.setItem(cle, String(window.scrollY)); } catch (err) {}
    });
  })();

  // Vue liste-détail : un clic sur une ligne recharge la page avec son détail ; la liste se rouvre à la même
  // hauteur au lieu de remonter en haut (au-dessus de 960 px le volet défile seul, en dessous c'est la page). Une
  // adresse à ancre (#relances, après « Relancé ») garde son ancre.
  (function () {
    var liste = document.querySelector(".volet-liste"), cle = "piston-liste:" + location.pathname, v = null;
    if (!liste) return;
    try { v = JSON.parse(sessionStorage.getItem(cle) || "null"); sessionStorage.removeItem(cle); } catch (e) {}
    if (v && !location.hash && liste.offsetParent !== null) {
      liste.scrollTop = v.liste || 0;
      window.scrollTo(0, v.page || 0);
    }
    liste.addEventListener("click", function (e) {
      var lien = e.target.closest(".ligne-liste > a");
      if (!lien || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      try {
        sessionStorage.setItem("piston-liste:" + new URL(lien.href).pathname,
                               JSON.stringify({liste: liste.scrollTop, page: window.scrollY}));
      } catch (err) { /* stockage refusé : la liste repart du haut */ }
    });
  })();

  /* ----------------------------------------------- Message après une action */

  // FlashMessage : un succès se referme seul après quelques secondes (pas tant qu'on le survole ou qu'il a le
  // focus) ; un refus reste jusqu'à sa croix.
  document.querySelectorAll("[data-flash-message]").forEach(function (flash) {
    var minuteur, seul = !flash.classList.contains("ko");
    var fermer = function () { flash.hidden = true; };
    var lancer = function () { clearTimeout(minuteur); if (seul) minuteur = setTimeout(fermer, 5000); };
    var retenir = function () { clearTimeout(minuteur); };
    flash.addEventListener("mouseenter", retenir); flash.addEventListener("mouseleave", lancer);
    flash.addEventListener("focusin", retenir); flash.addEventListener("focusout", lancer);
    flash.querySelector("[data-fermer-flash]").addEventListener("click", fermer);
    lancer();
  });

  // Bandeaux de la page (base.html) : fermés par leur croix, ils restent fermés le temps de la session, d'une page à
  // l'autre ; un message qui change de texte revient (sauf l'avancement de la machine virtuelle, `data-cle`).
  document.querySelectorAll("[data-bandeaux-page] > .bandeau").forEach(function (b) {
    var croix = b.querySelector("[data-fermer-bandeau]");
    if (!croix) return;
    var cle = "bandeau-ferme:" + (b.dataset.cle || b.textContent.replace(/\s+/g, " ").trim());
    try { if (sessionStorage.getItem(cle)) { b.hidden = true; return; } } catch (e) {}
    croix.addEventListener("click", function () {
      b.hidden = true;
      try { sessionStorage.setItem(cle, "1"); } catch (e) {}
    });
  });

  /* ------------------------------------------------- Dépôt d'un fichier */

  // Zone de dépôt (.depot) : le nom du fichier choisi remplace l'invite, qui revient si on n'en garde aucun.
  document.querySelectorAll(".depot [data-fichier]").forEach(function (champ) {
    var nom = champ.closest(".depot").querySelector("[data-nom-fichier]");
    if (!nom) return;
    var invite = nom.textContent;
    champ.addEventListener("change", function () {
      nom.textContent = champ.files[0] ? champ.files[0].name : invite;
    });
  });

  // Filtres d'une liste (Offres, form[data-filtre-auto]) : un choix dans une liste déroulante s'applique tout de
  // suite ; la recherche s'applique à Entrée. Pas de bouton « Filtrer ».
  document.querySelectorAll("form[data-filtre-auto] select").forEach(function (choix) {
    choix.addEventListener("change", function () {
      if (choix.form.requestSubmit) choix.form.requestSubmit(); else choix.form.submit();
    });
  });
  // Les saisies des listes déroulantes (.liste-recherche) comptent comme des champs texte : un formulaire sans
  // bouton d'envoi n'est plus envoyé par Entrée dans sa recherche. On le rétablit ici.
  document.addEventListener("keydown", function (e) {
    var champ = e.target, form = champ.form;
    if (e.key !== "Enter" || e.defaultPrevented || !form || champ.tagName !== "INPUT" || champ.closest(".liste-recherche")) return;
    if (!form.querySelector(".liste-recherche")) return;
    if (form.querySelector('button:not([type=button]):not([type=reset]), input[type=submit], input[type=image]')) return;
    e.preventDefault();
    if (form.requestSubmit) form.requestSubmit(); else form.submit();
  });

  // Réglage enregistré dès qu'un choix change (form[data-envoi-auto], Apparence) : l'apparence choisie se pose
  // aussitôt sur la page, avant même le retour du serveur.
  document.querySelectorAll("form[data-envoi-auto]").forEach(function (form) {
    form.addEventListener("change", function (e) {
      if (e.target.name === "apparence") {
        if (e.target.value === "auto") delete document.documentElement.dataset.theme;
        else document.documentElement.dataset.theme = e.target.value;
      }
      if (form.requestSubmit) form.requestSubmit(); else form.submit();
    });
  });

  /* ------------------------------------------------- Divulgation progressive */
  // Un bloc caché (hidden) ne s'affiche que s'il sert : le bouton [data-afficher="id"] le montre et disparaît ;
  // un champ [data-afficher-si="motif"][data-cible="id"] le montre dès que sa valeur correspond (lien LinkedIn…).
  function afficher(id, focus) {
    var bloc = document.getElementById(id);
    if (!bloc || !bloc.hidden) return;
    bloc.hidden = false;
    document.querySelectorAll('[data-afficher="' + id + '"]').forEach(function (b) { b.hidden = true; });
    var champ = focus && bloc.querySelector("input, textarea, select");
    if (champ) champ.focus();
  }
  // Info d'un chiffre clé (macro info_chiffre) : la carte s'ouvre sous son icône, alignée sur elle sans sortir
  // de la fenêtre, et la suit au défilement. Sous 640 px, le CSS la pose en bas de l'écran.
  document.querySelectorAll(".bulle-info[popover]").forEach(function (carte) {
    var icone = document.querySelector('[popovertarget="' + carte.id + '"]');
    if (!icone) return;
    function placer() {
      var s = carte.style;
      if (window.matchMedia("(max-width: 640px)").matches) { s.top = s.left = ""; return; }
      // Avant l'ouverture, la carte n'a pas encore de taille : sa largeur du CSS (26rem au plus), et dessous.
      var b = icone.getBoundingClientRect(), l = carte.offsetWidth || Math.min(416, window.innerWidth - 32),
          h = carte.offsetHeight;
      s.left = Math.max(16, Math.min(b.left - 12, window.innerWidth - l - 16)) + "px";
      s.top = (b.bottom + 8 + h > window.innerHeight - 16 && b.top - 8 - h > 16 ? b.top - 8 - h : b.bottom + 8) + "px";
    }
    carte.addEventListener("beforetoggle", function (ev) { if (ev.newState === "open") placer(); });
    carte.addEventListener("toggle", function (ev) {
      var ouvert = ev.newState === "open";
      if (ouvert) placer();
      window[ouvert ? "addEventListener" : "removeEventListener"]("scroll", placer, true);
      window[ouvert ? "addEventListener" : "removeEventListener"]("resize", placer);
    });
  });

  document.querySelectorAll("[data-afficher]").forEach(function (b) {
    b.addEventListener("click", function () { afficher(b.dataset.afficher, true); });
  });
  document.querySelectorAll("[data-afficher-si]").forEach(function (champ) {
    var motif = new RegExp(champ.dataset.afficherSi, "i");
    champ.addEventListener("input", function () { if (motif.test(champ.value)) afficher(champ.dataset.cible, false); });
  });

  /* ------------------------------------------------- Envoi désactivé sans saisie valide */
  // form[data-vide-desactive] : le bouton d'envoi reste désactivé tant qu'aucun champ texte n'est rempli (tant
  // qu'un champ [required] est vide, s'il y en a), ou
  // qu'un champ [data-format="url"] rempli n'est pas un lien complet (même règle que URL_VALIDE, ajout.py).
  // L'erreur (#id-erreur) s'affiche en quittant le champ et disparaît dès que le lien est bon.
  var LIEN = /^https?:\/\/(www\.)?[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}(:\d+)?([\/?#]\S*)?$/i;
  function lienValide(c) { var v = c.value.trim(); return !v || LIEN.test(v); }
  document.querySelectorAll("form[data-vide-desactive]").forEach(function (form) {
    var envoi = form.querySelector('button:not([type="button"])');
    if (!envoi) return;
    var liens = form.querySelectorAll('[data-format="url"]');
    function signaler(c, montrer) {
      var erreur = document.getElementById(c.id + "-erreur");
      var ko = !lienValide(c);
      if (ko) c.setAttribute("aria-invalid", "true"); else c.removeAttribute("aria-invalid");
      if (erreur && (montrer || !ko)) erreur.hidden = !ko;
    }
    function verifier() {
      // Avec des champs [required] (candidature spontanée) : tous remplis ; sans : au moins un champ texte.
      var requis = form.querySelectorAll('input[required], textarea[required]');
      var champs = requis.length ? requis : form.querySelectorAll('input[type="text"], input:not([type]), textarea');
      var rempli = Array.prototype[requis.length ? "every" : "some"].call(champs, function (c) { return c.value.trim(); });
      envoi.disabled = !rempli || !Array.prototype.every.call(liens, lienValide);
    }
    liens.forEach(function (c) {
      c.addEventListener("input", function () { signaler(c, false); });
      c.addEventListener("change", function () { signaler(c, true); });
    });
    form.addEventListener("input", verifier);
    form.addEventListener("reset", function () { setTimeout(verifier); });
    verifier();
  });

  /* ------------------------------------------------- Aperçu d'un document (_dossier.html) */

  // PDF : une page à la fois ; « Page précédente / suivante » (et les flèches du clavier sur les boutons) changent la
  // page montrée, puis ramènent le haut de l'aperçu à l'écran.
  function apercuPages(apercu) {
    var pages = apercu.querySelectorAll(".page-apercu");
    pages.forEach(calqueTexte);
    var barre = apercu.nextElementSibling;
    if (!barre || !barre.hasAttribute("data-pagination-apercu")) return;
    var boutons = barre.querySelectorAll("[data-page]");
    var numero = barre.querySelector("[data-numero-page]");
    var courante = 0;
    function montrer(n) {
      if (n < 0 || n >= pages.length || n === courante) return;
      pages[courante].hidden = true;
      pages[n].hidden = false;
      if (pages[n].placer) pages[n].placer();
      courante = n;
      numero.textContent = "Page " + (n + 1) + " sur " + pages.length;
      boutons[0].disabled = n === 0;
      boutons[1].disabled = n === pages.length - 1;
      if (apercu.getBoundingClientRect().top < 0) apercu.scrollIntoView({block: "start"});
    }
    boutons.forEach(function (b) {
      b.addEventListener("click", function () { montrer(courante + Number(b.dataset.page)); });
    });
    barre.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowLeft") montrer(courante - 1);
      else if (ev.key === "ArrowRight") montrer(courante + 1);
    });
  }

  // Calque de texte d'une page PDF (contexte_dossier, apercu.texte_pdf) : chaque ligne, invisible, est posée sur
  // l'image à sa place (fractions de la page) et étirée à sa largeur, pour que la sélection suive le texte vu.
  function calqueTexte(page) {
    var calque = page.querySelector("[data-calque-texte]");
    if (!calque) return;
    var lignes = Array.prototype.map.call(calque.children, function (s) {
      var b = s.dataset.boite.split(" ").map(Number);
      s.style.left = (b[0] * 100) + "%";
      s.style.top = (b[1] * 100) + "%";
      return {s: s, l: b[2], h: b[3]};
    });
    var largeurVue = 0;
    function placer() {
      var largeur = page.clientWidth, hauteur = page.clientHeight;
      if (!largeur || largeur === largeurVue) return;
      largeurVue = largeur;
      lignes.forEach(function (x) { x.s.style.fontSize = (x.h * hauteur) + "px"; x.s.style.transform = ""; });
      lignes.forEach(function (x) {
        // Largeur du texte sans l'espace finale (elle sépare les lignes quand on copie).
        var t = x.s.firstChild, r = document.createRange();
        if (!t) return;
        r.setStart(t, 0);
        r.setEnd(t, Math.max(t.length - 1, 1));
        var naturelle = r.getBoundingClientRect().width;
        if (naturelle) x.s.style.transform = "scaleX(" + (x.l * largeur / naturelle) + ")";
      });
    }
    page.placer = placer;
    var image = page.querySelector("img");
    if (image && !image.complete) image.addEventListener("load", placer);
    if (window.ResizeObserver) new ResizeObserver(placer).observe(page);
    placer();
  }

  // Commenter en sélectionnant (onglet Dossier) : une sélection dans une zone [data-commenter] (calque du PDF,
  // Word converti, texte des pièces) fait paraître « Commenter » sous elle ; il ouvre la modale du commentaire
  // avec le passage cité et la pièce visée. Défiler, cliquer ailleurs ou Échap le cache.
  function commenterSelection() {
    var bouton = document.querySelector("[data-bouton-commenter]");
    var modale = document.getElementById("modale-commentaire");
    if (!bouton || !modale) return;
    var choix = null;
    function cacher() { bouton.hidden = true; choix = null; }
    function zone(noeud) {
      var el = noeud && (noeud.nodeType === 1 ? noeud : noeud.parentElement);
      return el ? el.closest("[data-commenter]") : null;
    }
    // `cadre` : l'iframe du Word, dont la sélection se mesure dans sa propre page.
    function lire(sel, cadre) {
      if (!sel || sel.isCollapsed || !sel.rangeCount) return cacher();
      var r = sel.getRangeAt(0);
      var piece = cadre ? cadre.dataset.commenter : (zone(r.startContainer) === zone(r.endContainer) &&
                                                     zone(r.startContainer) || {dataset: {}}).dataset.commenter;
      var texte = sel.toString().replace(/\s+/g, " ").trim().slice(0, 2000);
      if (!piece || texte.length < 2) return cacher();
      var rects = r.getClientRects();
      var fin = rects.length ? rects[rects.length - 1] : r.getBoundingClientRect();
      var decalage = cadre ? cadre.getBoundingClientRect() : {left: 0, top: 0};
      choix = {piece: piece, texte: texte};
      bouton.hidden = false;
      var x = Math.min(decalage.left + fin.right - bouton.offsetWidth, window.innerWidth - bouton.offsetWidth - 8);
      var y = decalage.top + fin.bottom + 8;
      if (y + bouton.offsetHeight > window.innerHeight - 8) y = decalage.top + fin.top - bouton.offsetHeight - 8;
      bouton.style.left = Math.max(8, x) + "px";
      bouton.style.top = Math.max(8, y) + "px";
    }
    function suivre(doc, cadre) {
      doc.addEventListener("mouseup", function (ev) {
        if (bouton.contains(ev.target)) return;
        setTimeout(function () { lire(doc.getSelection(), cadre); });
      });
      doc.addEventListener("keyup", function (ev) {
        if (ev.key === "Escape") return cacher();
        if (ev.shiftKey) lire(doc.getSelection(), cadre);
      });
      doc.addEventListener("mousedown", function (ev) { if (!bouton.contains(ev.target)) cacher(); });
    }
    suivre(document, null);
    document.querySelectorAll("iframe[data-commenter]").forEach(function (cadre) {
      function brancher() { if (cadre.contentDocument) suivre(cadre.contentDocument, cadre); }
      cadre.addEventListener("load", brancher);
      if (cadre.contentDocument && cadre.contentDocument.readyState === "complete") brancher();
    });
    window.addEventListener("scroll", cacher, true);
    window.addEventListener("resize", cacher);
    bouton.addEventListener("mousedown", function (ev) { ev.preventDefault(); });   // la sélection reste
    bouton.addEventListener("click", function () {
      if (!choix) return;
      modale.querySelector("[data-commentaire-piece]").value = choix.piece;
      modale.querySelector("[data-commentaire-passage]").value = choix.texte;
      modale.querySelector("[data-commentaire-citation]").textContent = choix.texte;
      bouton.hidden = true;
      if (!modale.open) modale.showModal();
      var champ = modale.querySelector("textarea");
      if (champ) champ.focus();
    });
  }

  /* ------------------------------------------------- Bulles des retouches sur l'aperçu (_dossier.html) */

  // Chaque retouche qui porte sur un passage de la pièce montrée (carte [data-passages]) devient une bulle posée
  // sur l'aperçu, au bord droit de la page, à la hauteur du passage ; la bulle ouvre la carte en fil (popover), à
  // côté d'elle. Une carte dont aucun passage ne se retrouve (document changé, autre pièce, commentaire général)
  // reste sous l'aperçu. Lettres et chiffres seuls comptent, sans accents : guillemets, puces et Markdown ne gênent pas.
  // Le texte des unités mis bout à bout, plié ainsi (une espace entre deux unités) ; `places` reçoit, pour chaque
  // caractère plié, [unité, début, fin] du caractère d'origine : on retrouve le passage exact dans le document.
  function plierPassages(unites, places) {
    var texte = "";
    function ajouter(c, i, de, a) {
      texte += c;
      if (places) for (var k = 0; k < c.length; k++) places.push([i, de, a]);
    }
    unites.forEach(function (u, i) {
      var brut = u.texte || "";
      for (var o = 0; o < brut.length;) {
        var c = String.fromCodePoint(brut.codePointAt(o)), l = c.length;
        Array.from(c.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()).forEach(function (x) {
          if (/[\p{L}\p{N}]/u.test(x)) ajouter(x, i, o, o + l);
          else if (texte && texte.slice(-1) !== " ") ajouter(" ", i, o, o + l);
        });
        o += l;
      }
      if (texte && texte.slice(-1) !== " ") ajouter(" ", i, brut.length, brut.length);
    });
    return texte;
  }
  function normaliser(t) { return plierPassages([{texte: t}]).trim(); }
  // `unites` : [{texte, el}] dans l'ordre du document. Rend le premier passage retrouvé, ou null : {debut, fin}
  // (indices d'unités) et {de, a}, la place du premier caractère dans la première unité et du dernier (exclu) dans
  // la dernière.
  function trouverPassage(unites, passages) {
    var places = [], texte = plierPassages(unites, places);
    for (var k = 0; k < passages.length; k++) {
      var aiguille = normaliser(passages[k]);
      if (aiguille.length < 3) continue;
      var pos = texte.indexOf(aiguille), longueur = aiguille.length;
      if (pos < 0 && aiguille.length > 60) {          // un long passage : son début suffit à le placer
        pos = texte.indexOf(aiguille.slice(0, 60).trim());
        longueur = aiguille.slice(0, 60).trim().length;
      }
      if (pos >= 0) {
        var p = places[pos], d = places[pos + longueur - 1];
        return {debut: p[0], fin: d[0], de: p[1], a: d[2]};
      }
    }
    return null;
  }
  // Un point (nœud de texte, place) à la place `n` du texte de `el`.
  function pointTexte(el, n) {
    var marche = el.ownerDocument.createTreeWalker(el, NodeFilter.SHOW_TEXT), noeud, dernier = null;
    while ((noeud = marche.nextNode())) {
      if (n <= noeud.length) return [noeud, n];
      n -= noeud.length;
      dernier = noeud;
    }
    return dernier ? [dernier, dernier.length] : [el, el.childNodes.length];
  }
  // La plage du passage trouvé `t` dans `unites`, ou null.
  function plagePassage(unites, t) {
    try {
      var r = unites[t.debut].el.ownerDocument.createRange(), de = pointTexte(unites[t.debut].el, t.de),
        a = pointTexte(unites[t.fin].el, t.a);
      r.setStart(de[0], de[1]);
      r.setEnd(a[0], a[1]);
      return r;
    } catch (e) { return null; }
  }
  // Le passage d'une retouche surligné (survol de sa bulle, fil ouvert) : au caractère près par
  // l'API des surlignages (::highlight(passage-retouche), sans toucher au document, l'éditeur compris) ; à défaut,
  // les unités entières prennent la classe passage-marque (jamais dans l'éditeur).
  function surligner(fenetre, plage, unites, oui, sansClasse) {
    var registre = fenetre.CSS && fenetre.CSS.highlights;
    if (registre && fenetre.Highlight) {
      if (oui && plage) registre.set("passage-retouche", new fenetre.Highlight(plage));
      else registre.delete("passage-retouche");
      return;
    }
    if (sansClasse) return;
    (unites || []).forEach(function (u) { u.el.classList.toggle("passage-marque", oui); });
  }

  function bullesRetouches(apercu) {
    var piece = apercu.dataset.bulles;
    var modele = document.getElementById("icone-bulle");
    if (!piece || !modele || !HTMLElement.prototype.hasOwnProperty("popover")) return;
    var cartes = Array.prototype.filter.call(document.querySelectorAll(".carte-retouche[data-passages]"), function (c) {
      return c.dataset.piece === piece;
    });
    if (!cartes.length) return;
    var poses = [];                                  // {carte, bulle, marquer(oui)} des bulles posées
    // Un seul passage surligné à la fois : celui de la bulle survolée, sinon celui du fil ouvert (au clavier, ouvrir
    // le fil le surligne : le focus, qui revient sur la bulle à la fermeture, ne le ferait plus partir).
    var survolee = null, ouverte = null;
    function montrer() {
      var x = survolee || ouverte;
      poses.forEach(function (p) { if (p !== x) p.marquer(false); });
      if (x) x.marquer(true);
    }

    function creerBulle(carte) {
      var bulle = document.createElement("button");
      bulle.type = "button";
      bulle.className = "bulle-retouche" + (carte.dataset.etatBulle ? " " + carte.dataset.etatBulle : "");
      bulle.setAttribute("popovertarget", carte.id);
      if (carte.dataset.etatBulle === "en-cours") {
        var tourne = document.createElement("span");
        tourne.className = "spinner";
        tourne.setAttribute("aria-hidden", "true");
        bulle.appendChild(tourne);
      } else {
        bulle.appendChild(modele.content.cloneNode(true));
      }
      // Son nom dit la pièce, l'état (« non lu, à valider ») et le début du passage.
      var titre = carte.querySelector("[id$='-titre']");
      var etats = Array.prototype.map.call(carte.querySelectorAll(".tete .puce"), function (p) { return p.textContent.trim(); });
      var cite = carte.querySelector(".citation-commentaire");
      var extrait = cite ? cite.textContent.trim() : "";
      if (extrait.length > 60) extrait = extrait.slice(0, 57) + "…";
      bulle.setAttribute("aria-label", "Retouche " + (titre ? titre.textContent.trim() : "") +
        (etats.length ? ", " + etats.join(", ") : "") + (extrait ? " : « " + extrait + " »" : ""));
      return bulle;
    }

    // Le fil s'ouvre à droite de sa bulle s'il y a la place ; sinon dessous (ou dessus, si la place manque en
    // bas), aligné sur elle, pour laisser voir le passage. Jamais hors de la fenêtre. Sous 640 px, le CSS le pose
    // en bas de l'écran.
    function placerFil(carte, bulle) {
      var style = carte.style;
      if (window.matchMedia("(max-width: 640px)").matches) { style.left = style.top = style.maxHeight = ""; return; }
      var b = bulle.getBoundingClientRect(), l = window.innerWidth, h = window.innerHeight;
      var largeur = carte.offsetWidth || Math.min(416, l - 32);
      var hauteur = carte.offsetHeight || 0;
      if (b.right + 12 + largeur <= l - 8) {
        style.maxHeight = "";
        style.left = (b.right + 12) + "px";
        style.top = Math.max(8, Math.min(b.top - 16, h - hauteur - 8)) + "px";
        return;
      }
      style.left = Math.max(8, Math.min(b.right - largeur, l - largeur - 8)) + "px";
      var dessous = h - b.bottom - 16, dessus = b.top - 16;
      if (dessous >= 280 || dessous >= dessus) {
        style.maxHeight = Math.min(Math.max(dessous, 120), 704) + "px";        // 44rem au plus, comme le CSS
        style.top = (b.bottom + 8) + "px";
      } else {
        style.maxHeight = Math.min(dessus, 704) + "px";
        style.top = Math.max(8, b.top - 8 - Math.min(hauteur || dessus, dessus, 704)) + "px";
      }
    }

    function brancher(carte, bulle, marquer) {
      carte.setAttribute("popover", "auto");
      var pose = {carte: carte, bulle: bulle, marquer: marquer};
      poses.push(pose);
      var replacer = function () { placerFil(carte, bulle); };
      carte.addEventListener("beforetoggle", function (ev) { if (ev.newState === "open") replacer(); });
      carte.addEventListener("toggle", function (ev) {
        var ouvert = ev.newState === "open";
        if (ouvert) ouverte = pose;
        else if (ouverte === pose) ouverte = null;
        montrer();
        if (ouvert) {
          replacer();
          window.addEventListener("scroll", replacer, true);
          window.addEventListener("resize", replacer);
          // Ouvrir le fil, c'est lire le résultat : il se déplie (et n'est plus « non lu », lireRetouche).
          var detail = carte.querySelector("details.detail-retouche");
          if (detail && !detail.open) detail.open = true;
        } else {
          window.removeEventListener("scroll", replacer, true);
          window.removeEventListener("resize", replacer);
        }
      });
      function survol(oui) {
        if (oui) survolee = pose;
        else if (survolee === pose) survolee = null;
        montrer();
      }
      bulle.addEventListener("mouseenter", function () { survol(true); });
      bulle.addEventListener("mouseleave", function () { survol(false); });
    }

    // Les bulles proches sur une même page se décalent vers la gauche plutôt que de se recouvrir.
    function decaler(bulles) {
      var vues = [];
      bulles.forEach(function (x) {
        var n = vues.filter(function (y) { return y.page === x.page && Math.abs(y.haut - x.haut) < x.ecart; }).length;
        x.bulle.style.right = n ? "calc(.5rem + " + (n * 2.4) + "rem)" : "";
        vues.push(x);
      });
    }

    if (apercu.hasAttribute("data-apercu-pages")) {
      // PDF : le calque de texte de chaque page, une ligne par span (data-boite : x y l h, fractions de la page).
      var unites = [];
      apercu.querySelectorAll(".page-apercu").forEach(function (page) {
        page.querySelectorAll("[data-calque-texte] > span").forEach(function (s) {
          unites.push({texte: s.textContent, el: s, page: page});
        });
      });
      if (!unites.length) return;
      var placees = [];
      cartes.forEach(function (carte) {
        var t = trouverPassage(unites, JSON.parse(carte.dataset.passages || "[]"));
        if (!t) return;
        var u = unites[t.debut], boite = u.el.dataset.boite.split(" ").map(Number);
        var lignes = unites.slice(t.debut, t.fin + 1).filter(function (x) { return x.page === u.page; });
        var plage = plagePassage(unites, t);
        var bulle = creerBulle(carte);
        bulle.style.top = ((boite[1] + boite[3] / 2) * 100) + "%";
        u.page.appendChild(bulle);
        brancher(carte, bulle, function (oui) { surligner(window, plage, lignes, oui); });
        placees.push({bulle: bulle, page: u.page, haut: boite[1], ecart: 0.03});
      });
      decaler(placees.sort(function (a, b) { return a.haut - b.haut; }));
      return;
    }

    // Word converti, dans son cadre (même origine) : les blocs de texte de la page ; la bulle se pose sur l'aperçu,
    // à la hauteur du bloc, et se replace quand le cadre change de hauteur.
    var cadre = apercu.querySelector("iframe");
    if (!cadre) return;
    var faites = false, editeur = cadre.hasAttribute("data-editeur");
    function unitesWord() {
      var doc = cadre.contentDocument;
      if (!doc || !doc.body) return [];
      var blocs = Array.prototype.filter.call(doc.body.querySelectorAll("p, li, h1, h2, h3, h4, h5, h6, td, th, dt, dd"),
        function (el) { return !el.querySelector("p, li, h1, h2, h3, h4, h5, h6, td, th, dt, dd"); });
      return blocs.map(function (el) { return {texte: el.textContent, el: el}; });
    }
    // Le surlignage se dessine dans le cadre : sa règle y est ajoutée, couleur prise sur la page (le cadre n'a
    // pas les jetons du design system).
    function regleSurlignage(doc) {
      if (doc.getElementById("surlignage-retouche")) return;
      var vert = getComputedStyle(document.documentElement).getPropertyValue("--vert").trim();
      if (!vert) return;
      var fond = "color-mix(in srgb, " + vert + " 28%, transparent)";
      var regle = doc.createElement("style");
      regle.id = "surlignage-retouche";
      regle.textContent = "::highlight(passage-retouche) { background-color: " + fond + "; }\n" +
        ".passage-marque { background-color: " + fond + "; }";
      (doc.head || doc.documentElement).appendChild(regle);
    }
    function poser() {
      var doc = cadre.contentDocument;
      if (!doc || !doc.body) return;
      var unites = unitesWord();
      regleSurlignage(doc);
      if (!faites) {
        faites = true;
        cartes.forEach(function (carte) {
          var passages = JSON.parse(carte.dataset.passages || "[]");
          var t = trouverPassage(unites, passages);
          if (!t) return;
          var bulle = creerBulle(carte);
          bulle.blocWord = unites[t.debut].el;
          apercu.appendChild(bulle);
          // Le passage se recherche à chaque fois : dans l'éditeur, le document a pu changer depuis.
          brancher(carte, bulle, function (oui) {
            var u = unitesWord(), tt = oui ? trouverPassage(u, passages) : null;
            surligner(cadre.contentWindow, tt && plagePassage(u, tt), tt ? u.slice(tt.debut, tt.fin + 1) : u, !!tt, editeur);
          });
        });
      }
      var placees = poses.map(function (x) {
        var r = x.bulle.blocWord.getBoundingClientRect(), haut = cadre.offsetTop + r.top + Math.min(r.height, 40) / 2;
        x.bulle.style.top = haut + "px";
        return {bulle: x.bulle, page: cadre, haut: haut, ecart: 36};
      });
      decaler(placees.sort(function (a, b) { return a.haut - b.haut; }));
    }
    cadre.addEventListener("load", function () {
      poser();
      var doc = cadre.contentDocument;
      if (doc && doc.body && window.ResizeObserver) new ResizeObserver(poser).observe(doc.body);
    });
    if (cadre.contentDocument && cadre.contentDocument.readyState === "complete" && cadre.contentDocument.body &&
        cadre.contentDocument.body.childElementCount) poser();
  }

  // Résultat d'une retouche ouvert pour la première fois : il n'est plus « non lu » (sans recharger la page).
  function lireRetouche(detail) {
    detail.addEventListener("toggle", function () {
      if (!detail.open || !detail.dataset.lireRetouche) return;
      var adresse = detail.dataset.lireRetouche;
      delete detail.dataset.lireRetouche;
      fetch(adresse, {method: "POST", credentials: "same-origin"}).catch(function () {});
      var carte = detail.closest(".carte-retouche");
      if (carte) {
        carte.classList.remove("non-lue");
        var puce = carte.querySelector("[data-non-lu]");
        if (puce) puce.remove();
        // Sa bulle reste pleine tant qu'il y a une décision à prendre (garder ou revenir en arrière).
        var bulle = carte.id && document.querySelector('.bulle-retouche[popovertarget="' + carte.id + '"]');
        if (bulle) bulle.setAttribute("aria-label", bulle.getAttribute("aria-label").replace(", non lu", ""));
        if (bulle && !carte.querySelector('button[name="decision"]')) bulle.classList.remove("a-voir");
      }
    });
  }

  // File des retouches qui travaille : toutes les 4 s, son état ; quand une retouche change d'état (une finit,
  // la suivante démarre), la page se recharge à la même place, mais jamais pendant une saisie, une modale
  // ouverte, un texte pas encore enregistré ou une sélection en train d'être commentée : elle attend qu'ils soient finis.
  var CLE_DEFILEMENT = "piston-defilement:" + location.pathname + location.search;
  function filOuvert() {          // un fil de retouche ouvert depuis sa bulle : on le lit, la page attend
    try { return !!document.querySelector(".carte-retouche:popover-open"); } catch (e) { return false; }
  }
  function suivreRetouches(file) {
    var change = false;
    function tranquille() {
      var actif = document.activeElement;
      var commenter = document.querySelector("[data-bouton-commenter]");
      // L'éditeur (edition.js) qui a encore quelque chose à enregistrer, ou un fil ouvert depuis sa bulle : la page attend.
      return !document.querySelector("dialog[open]") && !filOuvert() && !(commenter && !commenter.hidden) &&
        !document.querySelector("[data-edition][data-occupee]") &&
        !(actif && /^(INPUT|TEXTAREA|SELECT)$/.test(actif.tagName) && actif.value);
    }
    function recharger() {
      var volet = document.querySelector(".volet-detail");
      try {
        sessionStorage.setItem(CLE_DEFILEMENT, JSON.stringify({page: window.scrollY, volet: volet ? volet.scrollTop : 0}));
      } catch (e) { /* stockage refusé : la page repart du haut */ }
      var q = new URLSearchParams(location.search);
      q.delete("msg"); q.delete("ok");
      location.replace(location.pathname + (q.toString() ? "?" + q : ""));
    }
    setInterval(function () {
      if (change) { if (tranquille()) recharger(); return; }
      fetch("/dossier/" + file.dataset.suiviRetouches + "/retouches/suivi", {credentials: "same-origin"})
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (!d || d.cle === file.dataset.cle) return;
          change = true;
          if (tranquille()) recharger();
        })
        .catch(function () {});
    }, 4000);
  }
  function reprendreDefilement() {
    var v;
    try { v = JSON.parse(sessionStorage.getItem(CLE_DEFILEMENT) || "null"); sessionStorage.removeItem(CLE_DEFILEMENT); }
    catch (e) { v = null; }
    if (!v) return;
    var volet = document.querySelector(".volet-detail");
    if (volet) volet.scrollTop = v.volet;
    window.scrollTo(0, v.page);
  }

  // Word converti en page HTML : le cadre prend la hauteur de son contenu, il ne défile pas lui-même.
  function hauteurContenu(cadre) {
    // La hauteur du contenu lui-même : celle de la page du cadre ne descend jamais sous la hauteur du cadre, qui ne
    // pourrait alors que grandir (une page courte laissait un grand vide sous elle).
    function ajuster() {
      var doc = cadre.contentDocument;
      if (!doc || !doc.body) return;
      var st = doc.defaultView.getComputedStyle(doc.body);
      var h = doc.body.getBoundingClientRect().height + parseFloat(st.marginTop) + parseFloat(st.marginBottom);
      if (h > 0) cadre.style.height = Math.ceil(h) + "px";
    }
    cadre.addEventListener("load", function () {
      ajuster();
      var doc = cadre.contentDocument;
      if (doc && doc.body && window.ResizeObserver) new ResizeObserver(ajuster).observe(doc.body);
    });
  }

  document.querySelectorAll("[data-telephone]").forEach(telephone);
  document.querySelectorAll("[data-date]").forEach(date);
  // Toute liste déroulante de la page, sauf celle de l'indicatif (cachée sous l'indicatif affiché) et les listes
  // à choix multiples.
  document.querySelectorAll("select").forEach(function (select) {
    if (select.multiple || select.size > 1 || select.closest(".telephone, .liste-recherche, [data-select-natif]")) return;
    listeRecherche(select);
  });
  document.querySelectorAll("[data-champ-lignes]").forEach(lignes);
  document.querySelectorAll("[data-apercu-pages]").forEach(apercuPages);
  document.querySelectorAll("iframe[data-hauteur-contenu]").forEach(hauteurContenu);
  document.querySelectorAll(".apercu[data-bulles]").forEach(bullesRetouches);
  commenterSelection();
  document.querySelectorAll("details[data-lire-retouche]").forEach(lireRetouche);
  document.querySelectorAll("[data-suivi-retouches]").forEach(suivreRetouches);
  reprendreDefilement();
})();
