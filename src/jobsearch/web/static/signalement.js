// Signaler (modale _signalement.html, signalement.py) : une erreur, une idée ou une question, d'où qu'on soit.
//
// 1. Le relevé, dès le chargement de la page (ce script n'est pas différé) : erreurs du navigateur, requêtes du
//    tableau de bord en échec et messages d'erreur affichés, gardés pour l'onglet (sessionStorage) pendant une
//    heure, d'une page à l'autre. Jamais la valeur d'un champ, jamais d'adresse complète : un chemin seulement.
// 2. La modale : l'accord la première fois ; puis le choix, toute la page ou un élément précis (la modale se ferme
//    le temps de cliquer sur l'élément, ou de le choisir au clavier, Entrée ; Échap revient au choix) ; puis la
//    saisie, avec la capture anonymisée de la page (l'élément y est encadré).
//    Un problème système (bouton qui porte `data-signalement-titre`, comme « Signaler le problème » d'un démarrage
//    en échec) : ni choix, ni titre, ni genre, ni capture ; une note facultative, puis « Envoyer ». Le titre vient
//    du bouton, le diagnostic du serveur.
// 3. « Voir ce qui part » montre le titre et le texte de l'issue, anonymisés par le serveur ; « Envoyer » les remet,
//    avec la capture, au serveur de l'application, qui les anonymise de nouveau et les confie au relais du projet :
//    l'issue est publiée sur GitHub, sans compte, et son lien s'affiche.
(function () {
  "use strict";
  var CLE = "signalement-releve", MAX = 12, DUREE = 3600 * 1000;

  var lire = function () {
    try {
      var l = JSON.parse(sessionStorage.getItem(CLE) || "[]");
      return Array.isArray(l) ? l.filter(function (x) { return x && Date.now() - x.le < DUREE; }) : [];
    } catch (e) { return []; }
  };
  var garder = function (l) {
    try { sessionStorage.setItem(CLE, JSON.stringify(l.slice(-MAX))); } catch (e) { /* stockage plein ou fermé */ }
  };
  var noter = function (genre, entree) {
    entree.genre = genre;
    entree.page = location.pathname;
    entree.le = Date.now();
    entree.message = String(entree.message || "").replace(/\s+/g, " ").trim().slice(0, 300);
    if (!entree.message) return;
    var l = lire();
    if (l.some(function (x) { return x.genre === genre && x.message === entree.message && x.page === entree.page; })) return;
    l.push(entree);
    garder(l);
  };
  // D'où vient une erreur du navigateur : un script de l'application (/static/…), la page, ou ailleurs.
  var source = function (fichier, ligne) {
    if (!fichier) return "page";
    try {
      var u = new URL(fichier, location.href);
      if (u.origin !== location.origin) return "externe";
      return u.pathname.indexOf("/static/") === 0 ? u.pathname + (ligne ? ":" + ligne : "") : "page";
    } catch (e) { return "externe"; }
  };
  var cheminDe = function (adresse) {
    try {
      var u = new URL(adresse, location.href);
      return u.origin === location.origin ? u.pathname : "";
    } catch (e) { return ""; }
  };

  window.addEventListener("error", function (e) {
    var t = e.target;
    if (t && t !== window && t.tagName) {          // une ressource (image, script, feuille) qui n'a pas chargé
      noter("navigateur", {message: "Ressource non chargée : " + t.tagName.toLowerCase() + " " + (cheminDe(t.src || t.href) || "(externe)"),
                           source: source(t.src || t.href)});
      return;
    }
    noter("navigateur", {message: e.message || "Erreur", source: source(e.filename, e.lineno)});
  }, true);
  window.addEventListener("unhandledrejection", function (e) {
    var r = e.reason;
    noter("navigateur", {message: "Promesse rejetée : " + ((r && r.message) || r), source: "page"});
  });
  var erreurConsole = console.error;
  console.error = function () {
    try { noter("navigateur", {message: Array.prototype.map.call(arguments, String).join(" "), source: "page"}); } catch (e) { /* rien */ }
    return erreurConsole.apply(console, arguments);
  };
  if (window.fetch) {
    var fetchOrigine = window.fetch;
    window.fetch = function (ressource, options) {
      var methode = String((options && options.method) || (ressource && ressource.method) || "GET").toUpperCase();
      var chemin = cheminDe(typeof ressource === "string" ? ressource : (ressource && ressource.url) || "");
      var noterRequete = function (statut) {
        if (chemin && chemin.indexOf("/signalement/") !== 0)
          noter("requete", {methode: methode, chemin: chemin, statut: statut, message: methode + " " + chemin + " " + statut});
      };
      return fetchOrigine.apply(this, arguments).then(function (r) {
        if (r.status >= 400) noterRequete(r.status);
        return r;
      }, function (err) { noterRequete(0); throw err; });
    };
  }

  // Les messages d'erreur et d'avertissement affichés dans la page (hors de la modale elle-même).
  var AFFICHEES = ".flash-message.ko, .flash.ko:not([hidden]), .bandeau.alerte, .bandeau.attention, .etat-tache.erreur, .erreur-champ:not([hidden])";
  var releverAffichees = function () {
    document.querySelectorAll(AFFICHEES).forEach(function (el) {
      if (el.closest("#signalement") || !el.getClientRects().length) return;        // caché : rien d'affiché
      noter("affichee", {message: el.innerText || el.textContent});
    });
  };

  var NATURES = {button: "bouton", a: "lien", input: "champ", textarea: "champ", select: "liste", img: "image", h1: "titre",
                 h2: "titre", h3: "titre", li: "ligne", tr: "ligne", td: "case", th: "en-tête", label: "libellé", p: "texte",
                 dialog: "fenêtre", nav: "navigation", form: "formulaire", table: "tableau", details: "repli", summary: "repli"};
  // L'élément montré : où il est (balises et classes, jusqu'à la section qui le contient) et ce qu'il dit. D'un champ,
  // son libellé seulement, jamais sa valeur.
  var decrire = function (el) {
    var chemin = [];
    for (var n = el, i = 0; n && n.nodeType === 1 && n !== document.body && i < 5; i++, n = n.parentElement) {
      var s = n.tagName.toLowerCase();
      if (n.id && /^[A-Za-z][\w-]{0,40}$/.test(n.id)) s += "#" + n.id;
      var classes = Array.prototype.filter.call(n.classList, function (c) { return /^[\w-]{1,40}$/.test(c); }).slice(0, 3);
      if (classes.length) s += "." + classes.join(".");
      chemin.unshift(s);
      if (/^(MAIN|DIALOG|ASIDE|HEADER)$/.test(n.tagName)) break;
    }
    var saisie = /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable;
    var libelle = el.getAttribute("aria-label") || el.getAttribute("title") || "";
    if (!libelle && saisie && el.labels && el.labels[0]) libelle = el.labels[0].innerText;
    if (!libelle && saisie) libelle = el.getAttribute("placeholder") || "";
    var balise = el.tagName.toLowerCase();
    return {selecteur: chemin.join(" > "), balise: balise + (saisie && el.type ? "[" + el.type + "]" : ""),
            role: el.getAttribute("role") || NATURES[balise] || "",
            libelle: libelle.replace(/\s+/g, " ").trim().slice(0, 120),
            texte: saisie ? "" : (el.innerText || "").replace(/\s+/g, " ").trim().slice(0, 120)};
  };

  // La capture : la page telle qu'on la voit, redessinée dans un canevas d'après le DOM (jamais photographiée).
  // Les fonds, bordures et icônes sont repris ; les textes de contenu deviennent des barres ; une saisie reste vide
  // (une barre si elle est remplie) ; une image devient un aplat. Seuls les libellés de l'interface (LISIBLE) restent
  // lisibles, et seulement tels que le serveur les rend anonymisés : sans réponse, eux aussi deviennent des barres.
  var LISIBLE = "button, label, legend, th, h1, h2, h3, h4, summary, nav, .menu-lateral, .retour, .bouton, .puce, .badge-ia, " +
                ".bandeau, .flash, .flash-message, .erreur-champ, .etat-tache, .titre-choix, .section-base, .aide, " +
                ".tete-volet, .modale-tete, .reglage-ligne .titre, [role=tab]";
  var IGNORE = "#signalement, .reperage-signalement, [data-signalement-ignore], script, style, template, noscript, link, meta";
  var MEDIA = /^(IMG|VIDEO|CANVAS|IFRAME|PICTURE|OBJECT|EMBED)$/;
  var FORMES = "path, circle, rect, line, polyline, polygon, ellipse";

  var transparente = function (c) {
    return !c || c === "none" || c === "transparent" || /^rgba\(.*,\s*0\)$/.test(c) || /\/\s*0\)$/.test(c);
  };
  var nombre = function (v, defaut) { var n = parseFloat(v); return isNaN(n) ? defaut : n; };
  var jeton = function (nom) { return getComputedStyle(document.documentElement).getPropertyValue(nom).trim(); };
  var arrondi = function (p, x, y, w, h, r) {
    r = Math.max(0, Math.min(r || 0, w / 2, h / 2));
    p.moveTo(x + r, y);
    p.lineTo(x + w - r, y); p.arcTo(x + w, y, x + w, y + r, r);
    p.lineTo(x + w, y + h - r); p.arcTo(x + w, y + h, x + w - r, y + h, r);
    p.lineTo(x + r, y + h); p.arcTo(x, y + h, x, y + h - r, r);
    p.lineTo(x, y + r); p.arcTo(x, y, x + r, y, r);
    p.closePath();
  };
  // Une forme SVG en Path2D, dans son propre repère.
  var forme = function (f) {
    var p = new Path2D();
    var g = function (n) { var v = f[n]; return v && v.baseVal && "value" in v.baseVal ? v.baseVal.value : nombre(f.getAttribute(n), 0); };
    switch (f.tagName.toLowerCase()) {
      case "path": return new Path2D(f.getAttribute("d") || "");
      case "circle": p.arc(g("cx"), g("cy"), g("r"), 0, 2 * Math.PI); return p;
      case "ellipse": p.ellipse(g("cx"), g("cy"), g("rx"), g("ry"), 0, 0, 2 * Math.PI); return p;
      case "rect": arrondi(p, g("x"), g("y"), g("width"), g("height"), g("rx") || g("ry")); return p;
      case "line": p.moveTo(g("x1"), g("y1")); p.lineTo(g("x2"), g("y2")); return p;
      default:
        var pts = f.points;
        if (!pts || !pts.numberOfItems) return null;
        for (var i = 0; i < pts.numberOfItems; i++) {
          var q = pts.getItem(i);
          if (i) p.lineTo(q.x, q.y); else p.moveTo(q.x, q.y);
        }
        if (f.tagName.toLowerCase() === "polygon") p.closePath();
        return p;
    }
  };

  // Le relevé de la page, à l'instant : ce qu'il faudra dessiner, et les libellés à faire anonymiser.
  var relever = function (montre) {
    var W = window.innerWidth, H = window.innerHeight;
    var ops = [], textes = [], index = Object.create(null), plusTard = [];
    var dans = function (r) { return r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 && r.left < W && r.top < H; };
    var simple = function (r) { return {x: r.left, y: r.top, w: r.width, h: r.height}; };
    var police = function (cs) { return [cs.fontStyle, cs.fontWeight, cs.fontSize, cs.fontFamily].join(" "); };
    var rayon = function (cs, r) {
      var v = cs.borderTopLeftRadius || "0";
      return /%/.test(v) ? nombre(v, 0) / 100 * Math.min(r.width, r.height) : nombre(v, 0);
    };
    var lisible = function (t) {
      if (!(t in index)) index[t] = textes.push(t) - 1;
      return index[t];
    };
    var boite = function (cs, r, a) {
      var bords = ["Top", "Right", "Bottom", "Left"].map(function (c) {
        var l = nombre(cs["border" + c + "Width"], 0), st = cs["border" + c + "Style"], couleur = cs["border" + c + "Color"];
        return l > 0 && st !== "none" && st !== "hidden" && !transparente(couleur) ? {l: l, c: couleur} : {l: 0, c: ""};
      });
      var fond = transparente(cs.backgroundColor) ? "" : cs.backgroundColor;
      var bord = bords.some(function (b) { return b.l; });
      if (fond || bord) ops.push({t: "boite", x: r.left, y: r.top, w: r.width, h: r.height, r: rayon(cs, r), fond: fond,
                                  bords: bord ? bords : null, a: a});
    };
    var texte = function (n, cs, a, garde) {
      if (!/\S/.test(n.nodeValue)) return;
      var rg = document.createRange();
      rg.selectNodeContents(n);
      var rects = Array.prototype.filter.call(rg.getClientRects(), dans).map(simple);
      if (!rects.length) return;
      var op = {t: "texte", rects: rects, police: police(cs), couleur: cs.color, taille: nombre(cs.fontSize, 14), a: a,
                casse: cs.textTransform};
      var t = n.nodeValue.replace(/\s+/g, " ").trim();
      if (garde && t.length <= 120) {
        op.i = lisible(t);
        op.texte = t;
        if (rects.length > 1) {                     // sur plusieurs lignes : chaque mot à sa place
          op.mots = [];
          var re = /\S+/g, m;
          while ((m = re.exec(n.nodeValue))) {
            rg.setStart(n, m.index);
            rg.setEnd(n, m.index + m[0].length);
            var r = rg.getClientRects()[0];
            if (r && dans(r)) op.mots.push({m: m[0], x: r.left, y: r.top, h: r.height});
          }
        }
      }
      ops.push(op);
    };
    var saisie = function (el, cs, r, a) {
      var type = (el.type || "").toLowerCase();
      if (type === "hidden") return;
      if (type === "checkbox" || type === "radio") {
        if (nombre(cs.opacity, 1) > 0 && r.width >= 4)
          ops.push({t: "case", x: r.left, y: r.top, w: r.width, h: r.height, rond: type === "radio", coche: el.checked, a: a});
        return;
      }
      var gauche = nombre(cs.paddingLeft, 0) + nombre(cs.borderLeftWidth, 0);
      var x0 = r.left + gauche, largeur = Math.max(0, r.width - 2 * gauche), taille = nombre(cs.fontSize, 14);
      var zone = el.tagName === "TEXTAREA";
      var y = zone ? r.top + nombre(cs.paddingTop, 0) + nombre(cs.borderTopWidth, 0) : r.top;
      var h = zone ? nombre(cs.lineHeight, taille * 1.4) : r.height;
      var ligne = {x: x0, y: y, w: largeur, h: h};
      if (/^(submit|button|reset)$/.test(type)) {
        if (el.value) ops.push({t: "texte", rects: [ligne], police: police(cs), couleur: cs.color, taille: taille, a: a,
                                i: lisible(el.value.slice(0, 120)), texte: el.value.slice(0, 120)});
        return;
      }
      var valeur = el.tagName === "SELECT" ? (el.selectedOptions && el.selectedOptions[0] ? el.selectedOptions[0].text : "") : el.value;
      if (valeur) {                                 // jamais la valeur : une barre de sa longueur, à peu près
        ligne.w = Math.min(largeur, Math.max(taille * 2, String(valeur).length * taille * .5));
        ops.push({t: "texte", rects: [ligne], couleur: cs.color, taille: taille, a: a});
      } else if (el.placeholder) {
        ops.push({t: "texte", rects: [ligne], police: police(cs), couleur: jeton("--texte-3"), taille: taille, a: a,
                  i: lisible(el.placeholder.slice(0, 120)), texte: el.placeholder.slice(0, 120)});
      }
    };
    var dessin = function (svg, a) {
      var formes = [];
      svg.querySelectorAll(FORMES).forEach(function (f) {
        if (f.closest("defs, clipPath, mask, symbol, marker, pattern")) return;
        var cs = getComputedStyle(f);
        if (cs.display === "none" || cs.visibility === "hidden") return;
        var m = f.getScreenCTM && f.getScreenCTM(), p = m && forme(f);
        if (!p) return;
        formes.push({p: p, m: [m.a, m.b, m.c, m.d, m.e, m.f], fond: /^url/.test(cs.fill) ? jeton("--bord") : cs.fill,
                     trait: /^url/.test(cs.stroke) ? jeton("--bord") : cs.stroke, epaisseur: nombre(cs.strokeWidth, 1),
                     bout: cs.strokeLinecap, joint: cs.strokeLinejoin, a: a * nombre(cs.opacity, 1)});
      });
      ops.push({t: "svg", formes: formes, a: a});
      svg.querySelectorAll("text").forEach(function (t) {
        var r = t.getBoundingClientRect(), cs = getComputedStyle(t);
        if (dans(r)) ops.push({t: "texte", rects: [simple(r)], couleur: cs.fill, taille: r.height, a: a});
      });
    };
    var parcourir = function (el, a, garde, racine) {
      if (el.matches(IGNORE)) return;
      var cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.visibility === "collapse") return;
      // Ce qui flotte au-dessus de la page (menu fixe, message, modale ouverte) : dessiné après le reste.
      if (!racine && (cs.position === "fixed" || (el.tagName === "DIALOG" && el.open))) { plusTard.push([el, a, garde]); return; }
      a *= nombre(cs.opacity, 1);
      if (a < .02) return;
      var r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && !dans(r)) return;          // hors de la fenêtre
      if (el instanceof SVGElement) { if (el.tagName.toLowerCase() === "svg") dessin(el, a); return; }
      if (MEDIA.test(el.tagName)) {
        if (dans(r)) ops.push({t: "media", x: r.left, y: r.top, w: r.width, h: r.height, r: rayon(cs, r), a: a});
        return;
      }
      if (dans(r)) boite(cs, r, a);
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) { if (dans(r)) saisie(el, cs, r, a); return; }
      garde = (garde || el.matches(LISIBLE)) && !el.isContentEditable;
      var coupe = cs.overflowX !== "visible" || cs.overflowY !== "visible";
      if (coupe) ops.push({t: "coupe", x: r.left, y: r.top, w: r.width, h: r.height, r: rayon(cs, r)});
      // L'ordre de peinture, à peu près celui du navigateur : les enfants placés sous le flux (z-index négatif), le
      // flux, puis les enfants placés, par z-index croissant (cartes empilées du tri…).
      var flux = [], places = [], replie = el.tagName === "DETAILS" && !el.open;
      for (var n = el.firstChild; n; n = n.nextSibling) {
        if (replie && n.tagName !== "SUMMARY") continue;             // un repli fermé : son résumé seulement
        if (n.nodeType === 1) {
          var ce = getComputedStyle(n);
          if (ce.position !== "static" || ce.zIndex !== "auto") places.push({n: n, z: parseInt(ce.zIndex, 10) || 0, i: places.length});
          else flux.push(n);
        } else if (n.nodeType === 3) flux.push(n);
      }
      places.sort(function (p, q) { return p.z - q.z || p.i - q.i; });
      var peindre = function (n) { if (n.nodeType === 3) texte(n, cs, a, garde); else parcourir(n, a, garde, false); };
      places.filter(function (p) { return p.z < 0; }).forEach(function (p) { peindre(p.n); });
      flux.forEach(peindre);
      places.filter(function (p) { return p.z >= 0; }).forEach(function (p) { peindre(p.n); });
      if (coupe) ops.push({t: "fin"});
    };
    parcourir(document.body, 1, false, true);
    for (var k = 0; k < plusTard.length; k++) parcourir(plusTard[k][0], plusTard[k][1], plusTard[k][2], true);
    var fond = getComputedStyle(document.documentElement).backgroundColor;
    if (transparente(fond)) fond = getComputedStyle(document.body).backgroundColor;
    if (transparente(fond)) fond = jeton("--fond");
    return {W: W, H: H, fond: fond, ops: ops, textes: textes, montre: montre ? simple(montre.getBoundingClientRect()) : null};
  };

  // Le relevé dessiné, avec les libellés anonymisés (`lisibles`, dans l'ordre de `scene.textes`) : une image PNG.
  var dessiner = function (scene, lisibles) {
    var s = Math.min(2, Math.max(1, window.devicePixelRatio || 1));
    var c = document.createElement("canvas");
    c.width = Math.round(scene.W * s);
    c.height = Math.round(scene.H * s);
    var x = c.getContext("2d");
    var cadre = function (X, Y, w, h, r) { var p = new Path2D(); arrondi(p, X, Y, w, h, r); return p; };
    var casse = function (t, k) { return k === "uppercase" ? t.toUpperCase() : k === "lowercase" ? t.toLowerCase() : t; };
    x.setTransform(s, 0, 0, s, 0, 0);
    x.fillStyle = scene.fond;
    x.fillRect(0, 0, scene.W, scene.H);
    x.textBaseline = "middle";
    scene.ops.forEach(function (op) {
      x.globalAlpha = op.a == null ? 1 : op.a;
      if (op.t === "coupe") { x.save(); x.clip(cadre(op.x, op.y, op.w, op.h, op.r)); }
      else if (op.t === "fin") x.restore();
      else if (op.t === "boite") {
        if (op.fond) { x.fillStyle = op.fond; x.fill(cadre(op.x, op.y, op.w, op.h, op.r)); }
        var b = op.bords;
        if (b && b.every(function (q) { return q.l === b[0].l && q.c === b[0].c; })) {
          x.lineWidth = b[0].l;
          x.strokeStyle = b[0].c;
          x.stroke(cadre(op.x + b[0].l / 2, op.y + b[0].l / 2, op.w - b[0].l, op.h - b[0].l, Math.max(0, op.r - b[0].l / 2)));
        } else if (b) {
          [[op.x, op.y, op.w, b[0].l], [op.x + op.w - b[1].l, op.y, b[1].l, op.h],
           [op.x, op.y + op.h - b[2].l, op.w, b[2].l], [op.x, op.y, b[3].l, op.h]].forEach(function (q, i) {
            if (!b[i].l) return;
            x.fillStyle = b[i].c;
            x.fillRect(q[0], q[1], q[2], q[3]);
          });
        }
      } else if (op.t === "media") {
        x.fillStyle = jeton("--surface-2");
        x.fill(cadre(op.x, op.y, op.w, op.h, op.r));
      } else if (op.t === "case") {
        var p = new Path2D();
        if (op.rond) p.arc(op.x + op.w / 2, op.y + op.h / 2, Math.min(op.w, op.h) / 2 - .5, 0, 2 * Math.PI);
        else arrondi(p, op.x + .5, op.y + .5, op.w - 1, op.h - 1, 3);
        if (op.coche) { x.fillStyle = jeton("--vert"); x.fill(p); }
        x.lineWidth = 1;
        x.strokeStyle = jeton("--contour-champ");
        x.stroke(p);
      } else if (op.t === "texte") {
        var t = op.i == null ? null : lisibles[op.i];
        x.fillStyle = op.couleur;
        if (typeof t !== "string" || !t.trim()) {
          x.globalAlpha *= .35;
          op.rects.forEach(function (r) {
            var h = Math.max(2, Math.min(r.h, op.taille) * .5);
            x.fill(cadre(r.x, r.y + (r.h - h) / 2, r.w, h, h / 2));
          });
          return;
        }
        x.font = op.police;
        if (op.mots && t === op.texte) op.mots.forEach(function (m) { x.fillText(casse(m.m, op.casse), m.x, m.y + m.h / 2); });
        else x.fillText(casse(t, op.casse), op.rects[0].x, op.rects[0].y + op.rects[0].h / 2, Math.max(op.rects[0].w * 1.5, 40));
      } else if (op.t === "svg") {
        op.formes.forEach(function (f) {
          x.save();
          x.globalAlpha = f.a;
          x.setTransform(s * f.m[0], s * f.m[1], s * f.m[2], s * f.m[3], s * f.m[4], s * f.m[5]);
          if (!transparente(f.fond)) { x.fillStyle = f.fond; x.fill(f.p); }
          if (!transparente(f.trait)) {
            x.lineWidth = f.epaisseur;
            x.lineCap = f.bout || "butt";
            x.lineJoin = f.joint || "miter";
            x.strokeStyle = f.trait;
            x.stroke(f.p);
          }
          x.restore();
        });
      }
    });
    if (scene.montre) {                             // l'élément montré : le reste s'estompe, lui est encadré
      var R = scene.montre, m = 4;
      var voile = new Path2D();
      voile.rect(0, 0, scene.W, scene.H);
      arrondi(voile, R.x - m, R.y - m, R.w + 2 * m, R.h + 2 * m, 8);
      x.globalAlpha = .55;
      x.fillStyle = jeton("--fond");
      x.fill(voile, "evenodd");
      x.globalAlpha = 1;
      x.lineWidth = 3;
      x.strokeStyle = jeton("--vert");
      x.stroke(cadre(R.x - m, R.y - m, R.w + 2 * m, R.h + 2 * m, 8));
    }
    return new Promise(function (ok) { c.toBlob(ok, "image/png"); });
  };

  var envoyerJSON = function (adresse, donnees) {
    return fetch(adresse, {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json"},
                           body: JSON.stringify(donnees)})
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return {ok: r.ok, d: d || {}}; }); });
  };

  document.addEventListener("DOMContentLoaded", function () {
    releverAffichees();
    var v = document.getElementById("signalement");
    if (!v) return;
    var formAccord = v.querySelector("[data-accord-signalement]");
    var formChoix = v.querySelector("[data-choix-signalement]");
    var formSaisie = v.querySelector("[data-saisie-signalement]");
    var choisi = null, origine = null;
    // Le titre d'un problème système (mode réduit) ; vide : un signalement libre.
    var titreSysteme = "";
    var appliquerMode = function () {
      var systeme = !!titreSysteme;
      v.querySelectorAll("[data-mode-libre]").forEach(function (x) { x.hidden = systeme; });
      v.querySelectorAll("[data-mode-systeme]").forEach(function (x) { x.hidden = !systeme; });
      formSaisie.elements.titre.required = !systeme;
      if (systeme) v.querySelector("[data-capture-choix]").hidden = true;
    };

    var montrer = function (etape) {
      v.querySelectorAll("[data-etape]").forEach(function (x) { x.hidden = x.dataset.etape !== etape; });
      var e = '[data-etape="' + etape + '"] ';
      // Le premier champ visible (le titre, ou la note d'un problème système), sinon le bouton principal.
      var premier = Array.prototype.find.call(v.querySelectorAll(etape === "choix" ? e + "input:checked"
          : e + 'input:not([type="radio"]):not([type="checkbox"]), ' + e + "textarea:not([readonly]), " + e + ".go"),
        function (x) { return x.getClientRects().length; });
      if (premier) premier.focus({preventScroll: true});
    };
    var erreur = function (form, texte) {
      var p = form.querySelector("[data-erreur]");
      p.textContent = texte || "";
      p.hidden = !texte;
    };
    var occupe = function (b, oui) {
      b.disabled = oui;
      b.classList.toggle("occupe", oui);
      if (oui) b.setAttribute("aria-busy", "true"); else b.removeAttribute("aria-busy");
    };
    var resumer = function () {
      var n = lire().length;
      v.querySelector("[data-resume-erreurs]").textContent = n
        ? (n > 1 ? n + " messages d'erreur relevés pendant ta session seront joints, anonymisés."
                 : "Un message d'erreur relevé pendant ta session sera joint, anonymisé.")
        : "Aucune erreur relevée pendant ta session : la page et la version de l'application seront jointes.";
    };
    var afficherElement = function () {
      var p = v.querySelector("[data-element-choisi]");
      if (!choisi) { p.textContent = "Toute la page"; return; }
      var quoi = choisi.libelle || choisi.texte;
      p.textContent = "Élément : " + (choisi.role || "élément")
        + (quoi ? " « " + (quoi.length > 80 ? quoi.slice(0, 80) + "…" : quoi) + " »" : " " + choisi.selecteur);
    };

    // La capture : relevée à l'instant, dessinée une fois les libellés anonymisés, montrée dans le formulaire, puis
    // gardée par le serveur jusqu'à l'envoi (`capture.ident`, une promesse). Une capture plus récente remplace la
    // précédente.
    var capture = null, tour = 0;
    var attente = v.querySelector("[data-capture-attente]"), image = v.querySelector("[data-capture-image]");
    var legende = v.querySelector("[data-capture-legende]"), echec = v.querySelector("[data-capture-echec]");
    var choixCapture = v.querySelector("[data-capture-choix]");
    var capturer = function (el) {
      var n = ++tour;
      if (capture) URL.revokeObjectURL(capture.url);
      capture = null;
      attente.hidden = false;
      image.hidden = legende.hidden = echec.hidden = choixCapture.hidden = true;
      var rate = function () {
        if (n !== tour) return;
        attente.hidden = true;
        echec.hidden = false;
      };
      var scene;
      try { scene = relever(el); } catch (e) { rate(); return; }
      var polices = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
      var lisibles = scene.textes.length
        ? envoyerJSON("/signalement/anonymiser", {textes: scene.textes})
            .then(function (x) { return x.ok && Array.isArray(x.d.textes) ? x.d.textes : []; }, function () { return []; })
        : Promise.resolve([]);
      Promise.all([lisibles, polices])
        .then(function (r) { return dessiner(scene, r[0]); })
        .then(function (blob) {
          if (n !== tour) return;
          if (!blob) throw new Error("capture vide");
          capture = {url: URL.createObjectURL(blob)};
          capture.ident = fetch("/signalement/capture", {method: "POST", credentials: "same-origin",
                                                         headers: {"Content-Type": "image/png"}, body: blob})
            .then(function (r) { return r.ok ? r.json() : {}; })
            .then(function (d) { return d.capture || null; }, function () { return null; });
          image.src = capture.url;
          attente.hidden = true;
          image.hidden = legende.hidden = choixCapture.hidden = false;
        })
        .catch(rate);
    };
    var joindre = function () { return !titreSysteme && !!capture && formSaisie.elements.capture.checked; };

    // `depuis` : le bouton qui ouvre (absent au retour du choix d'un élément). Passer d'un mode à l'autre repart de
    // sa première étape : la saisie pour un problème système, le choix sinon.
    var ouvrir = function (depuis) {
      var change = false;
      if (depuis) {
        origine = depuis;
        var t = (depuis.dataset.signalementTitre || "").trim();
        change = t !== titreSysteme;
        titreSysteme = t;
        appliquerMode();
      }
      releverAffichees();
      resumer();
      if (!v.open) v.showModal();
      var visible = v.querySelector("[data-etape]:not([hidden])");
      var etape = change ? "" : visible ? visible.dataset.etape : "";
      if (v.dataset.accord !== "1") montrer("accord");                          // l'accord d'abord, une seule fois
      else if (titreSysteme) montrer("saisie");
      else if (etape === "saisie" || etape === "choix") montrer(etape);
      else montrer("choix");
    };
    var fermer = function (ensuite) {
      v.close();
      if (ensuite) ensuite();
      else if (origine) origine.focus({preventScroll: true});
    };
    document.querySelectorAll("[data-ouvrir-signalement]").forEach(function (b) {
      b.addEventListener("click", function () { ouvrir(b); });
    });
    v.querySelectorAll("[data-fermer-signalement]").forEach(function (b) {
      b.addEventListener("click", function () { fermer(); });
    });
    v.addEventListener("cancel", function (ev) { ev.preventDefault(); fermer(); });
    // Clic sur le fond : hors du cadre de la modale (sa marge intérieure est encore la modale).
    v.addEventListener("click", function (ev) {
      if (ev.target !== v) return;
      var r = v.getBoundingClientRect();
      if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) fermer();
    });

    formAccord.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var b = formAccord.querySelector(".go");
      occupe(b, true);
      erreur(formAccord, "");
      fetch("/signalement/accord", {method: "POST", credentials: "same-origin"})
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return {ok: r.ok, d: d}; }); })
        .then(function (x) {
          if (!x.ok) throw new Error(x.d.erreur || "Accord non enregistré : réessaie.");
          v.dataset.accord = "1";
          montrer(titreSysteme ? "saisie" : "choix");
        })
        .catch(function (e) { erreur(formAccord, e instanceof TypeError ? "L'application ne répond pas : réessaie." : e.message); })
        .finally(function () { occupe(b, false); });
    });

    // Le choix : toute la page (le formulaire tout de suite, avec la capture de la page) ou un élément précis.
    var continuer = formChoix.querySelector("[data-continuer-choix]");
    var portee = function () { return (formChoix.querySelector('input[name="portee"]:checked') || {}).value; };
    formChoix.addEventListener("change", function () {
      continuer.textContent = portee() === "element" ? "Choisir l'élément sur la page" : "Continuer";
    });
    formChoix.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (portee() === "element") { selectionner(); return; }
      choisi = null;
      afficherElement();
      montrer("saisie");
      capturer(null);
    });
    v.querySelector("[data-changer-portee]").addEventListener("click", function () { montrer("choix"); });

    // Choisir l'élément : la modale se ferme, un cadre suit le pointeur (ou le focus), un clic ou Entrée choisit,
    // Échap revient au choix.
    var cadre = null, consigne = null;
    var cible = function (t) {
      if (!t || t.nodeType !== 1 || t === document.documentElement || t === document.body) return null;
      if (t === cadre || (consigne && consigne.contains(t)) || t.closest("#signalement")) return null;
      return t;
    };
    var placer = function (t) {
      t = cible(t);
      if (!t) { cadre.hidden = true; return; }
      var r = t.getBoundingClientRect();
      cadre.style.top = (r.top - 3) + "px";
      cadre.style.left = (r.left - 3) + "px";
      cadre.style.width = (r.width + 6) + "px";
      cadre.style.height = (r.height + 6) + "px";
      cadre.hidden = false;
    };
    var survol = function (e) { placer(e.target); };
    var focus = function (e) { placer(e.target); };
    var clic = function (e) {
      if (consigne && consigne.contains(e.target)) return;          // le bouton « Annuler » de la consigne
      e.preventDefault();
      e.stopPropagation();
      var t = cible(e.target);
      if (t) finir(t);
    };
    var bloquer = function (e) {
      if (consigne && consigne.contains(e.target)) return;
      e.preventDefault();
      e.stopPropagation();
    };
    var touche = function (e) {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finir(null); }
      else if (e.key === "Enter" && cible(document.activeElement)) { e.preventDefault(); e.stopPropagation(); finir(document.activeElement); }
    };
    var EVENEMENTS = ["mousedown", "mouseup", "pointerdown", "pointerup", "submit"];
    var finir = function (el) {
      document.removeEventListener("mouseover", survol, true);
      document.removeEventListener("focusin", focus, true);
      document.removeEventListener("click", clic, true);
      EVENEMENTS.forEach(function (t) { document.removeEventListener(t, bloquer, true); });
      document.removeEventListener("keydown", touche, true);
      document.body.classList.remove("selection-signalement");
      if (cadre) cadre.remove();
      if (consigne) consigne.remove();
      cadre = consigne = null;
      if (!el) { ouvrir(); montrer("choix"); return; }
      choisi = decrire(el);
      afficherElement();
      capturer(el);                                 // à l'instant, sans le cadre ni la consigne
      ouvrir();
      montrer("saisie");
    };
    var selectionner = function () {
      fermer(function () {
        cadre = document.createElement("div");
        cadre.className = "reperage-signalement";
        cadre.hidden = true;
        document.body.appendChild(cadre);
        consigne = document.createElement("div");
        consigne.className = "bandeau info";
        consigne.setAttribute("role", "status");
        consigne.innerHTML = '<span class="point"></span><span>Survole la page\u00a0: le cadre vert montre l\'élément sous ta souris. '
          + "Clique dessus pour le choisir (au clavier\u00a0: Tab, puis Entrée). Échap annule. </span>";
        var annuler = document.createElement("button");
        annuler.type = "button";
        annuler.className = "lien-neutre petit";
        annuler.textContent = "Annuler";
        annuler.addEventListener("click", function () { finir(null); });
        consigne.lastChild.appendChild(annuler);
        (document.querySelector("[data-bandeaux-page]") || document.body).appendChild(consigne);
        document.body.classList.add("selection-signalement");
        document.addEventListener("mouseover", survol, true);
        document.addEventListener("focusin", focus, true);
        document.addEventListener("click", clic, true);
        EVENEMENTS.forEach(function (t) { document.addEventListener(t, bloquer, true); });
        document.addEventListener("keydown", touche, true);
      });
    };

    // Ce que la modale envoie au serveur : le texte de la personne et ce que la page a relevé. Un problème système
    // est une erreur, titrée par son bouton.
    var rassembler = function () {
      var releve = lire();
      var sombre = document.documentElement.dataset.theme
        ? document.documentElement.dataset.theme === "sombre"
        : window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      return {
        genre: titreSysteme ? "erreur" : (formSaisie.querySelector('input[name="genre"]:checked') || {}).value,
        titre: titreSysteme || formSaisie.elements.titre.value,
        description: formSaisie.elements.description.value,
        chemin: location.pathname,
        parametres: Array.from(new URLSearchParams(location.search).keys()),
        element: choisi,
        capture: joindre(),
        erreurs_page: releve.filter(function (x) { return x.genre === "affichee"; }).map(function (x) { return x.message; }),
        erreurs_navigateur: releve.filter(function (x) { return x.genre === "navigateur"; })
          .map(function (x) { return {message: x.message, source: x.source, page: x.page}; }),
        requetes_echouees: releve.filter(function (x) { return x.genre === "requete"; })
          .map(function (x) { return {methode: x.methode, chemin: x.chemin, statut: x.statut}; }),
        fenetre: {largeur: window.innerWidth, hauteur: window.innerHeight, theme: sombre ? "sombre" : "clair"}
      };
    };
    var refuse = function (x) {
      if (/Accepte/.test(x.d.erreur || "")) { v.dataset.accord = "0"; montrer("accord"); }
      throw new Error(x.d.erreur || "Signalement impossible.");
    };

    // « Voir ce qui part » : à l'ouverture du repli, puis à chaque changement tant qu'il reste ouvert.
    var apercu = v.querySelector("[data-apercu]"), etatApercu = v.querySelector("[data-apercu-etat]");
    var tourApercu = 0, delaiApercu = null;
    var montrerApercu = function () {
      if (!apercu.open) return;
      var n = ++tourApercu;
      etatApercu.textContent = "Mise à jour…";
      envoyerJSON("/signalement/preparer", rassembler())
        .then(function (x) {
          if (n !== tourApercu) return;
          if (!x.ok) {
            if (/Accepte/.test(x.d.erreur || "")) refuse(x);
            etatApercu.textContent = (x.d.erreur || "Aperçu impossible.").replace(/^Impossible : /, "Rien à montrer : ");
            v.querySelector("[data-apercu-titre]").value = v.querySelector("[data-apercu-corps]").value = "";
            return;
          }
          etatApercu.textContent = "";
          v.querySelector("[data-apercu-titre]").value = x.d.titre;
          v.querySelector("[data-apercu-corps]").value = x.d.corps;
        })
        .catch(function (e) { if (n === tourApercu) etatApercu.textContent = e instanceof TypeError ? "L'application ne répond pas." : e.message; });
    };
    apercu.addEventListener("toggle", montrerApercu);
    formSaisie.addEventListener("input", function () {
      clearTimeout(delaiApercu);
      delaiApercu = setTimeout(montrerApercu, 500);
    });
    formSaisie.addEventListener("change", montrerApercu);

    // « Envoyer » : la capture d'abord gardée par le serveur, puis le signalement, publié par le relais du projet.
    formSaisie.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var b = formSaisie.querySelector(".go");
      var donnees = rassembler();
      occupe(b, true);
      erreur(formSaisie, "");
      (donnees.capture ? capture.ident : Promise.resolve(null))
        .then(function (ident) {
          donnees.capture = ident;
          return envoyerJSON("/signalement/envoyer", donnees);
        })
        .then(function (x) {
          if (!x.ok) refuse(x);
          v.querySelector("[data-lien-issue]").href = x.d.url;
          v.querySelector("[data-lien-issue]").textContent = "voir le signalement n°\u00a0" + x.d.numero + " sur GitHub";
          formSaisie.reset();
          apercu.open = false;
          choisi = null;
          afficherElement();
          garder([]);
          montrer("envoye");
        })
        .catch(function (e) { erreur(formSaisie, e instanceof TypeError ? "L'application ne répond pas : réessaie." : e.message); })
        .finally(function () { occupe(b, false); });
    });
    v.querySelector("[data-nouveau-signalement]").addEventListener("click", function () {
      titreSysteme = "";
      appliquerMode();
      resumer();
      montrer("choix");
    });
  });
})();
