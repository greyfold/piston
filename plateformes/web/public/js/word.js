// Le Word d'un CV ou d'une lettre, fabriqué dans le navigateur : le modèle de l'app de bureau
// (src/jobsearch/modeles/CV.docx et Lettre.docx, copiés dans public/modeles/) garde ses styles, son corps est
// remplacé par le Markdown de la pièce, ligne par ligne, comme dossier.ecrire_docx : « # » Title, « ## » Heading 1
// (le premier, le titre du poste, sans filet ni capitales), « ### » Heading 2, « - » Compact avec une puce, le
// reste Body Text, « **…** » en gras. Rien ne part sur le réseau. Pas de DOM.

import { lireZip } from "./lecture.js";

const W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";

const echapperXml = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  // Caractères interdits en XML 1.0 (le texte vient de l'IA).
  .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f￾￿]/g, "");

function runs(ligne, sansCapitales = false) {
  const rpr = (gras) => {
    const x = (gras ? "<w:b/>" : "") + (sansCapitales ? '<w:caps w:val="0"/><w:smallCaps w:val="0"/>' : "");
    return x ? `<w:rPr>${x}</w:rPr>` : "";
  };
  return ligne.split("**").map((m, i) => (m ? `<w:r>${rpr(i % 2 === 1)}<w:t xml:space="preserve">${echapperXml(m)}</w:t></w:r>` : "")).join("");
}

/** Le corps Word (suite de <w:p>) d'une pièce en Markdown. `piece` : « cv » ou « lettre ». */
export function corpsWord(markdown, piece) {
  const texte = piece === "lettre" && markdown.includes("\n---") ? markdown.split("\n---").slice(1).join("\n---") : markdown;
  const out = [];
  let sections = 0;
  for (const brute of texte.split(/\r?\n/)) {
    let l = brute.trimEnd();
    if (!l.trim()) continue;
    let style = "BodyText";
    let ppr = "";
    let poste = false;
    if (l.startsWith("# ")) {
      style = "Title";
      l = l.slice(2);
    } else if (l.startsWith("## ")) {
      sections += 1;
      poste = piece === "cv" && sections === 1;
      style = "Heading1";
      l = l.slice(3);
      if (poste) ppr = '<w:pBdr><w:bottom w:val="nil"/></w:pBdr>';
    } else if (l.startsWith("### ")) {
      style = "Heading2";
      l = l.slice(4);
    } else if (/^\s*[-*] /.test(l)) {
      style = "Compact";
      l = "• " + l.replace(/^\s*[-*] /, "");
    }
    out.push(`<w:p><w:pPr><w:pStyle w:val="${style}"/>${ppr}</w:pPr>${runs(l, poste)}</w:p>`);
  }
  return out.join("");
}

// --- Archive ZIP ---------------------------------------------------------------------------------------------------

const TABLE_CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

export function crc32(octets) {
  let c = 0xffffffff;
  for (const b of octets) c = TABLE_CRC[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** Une archive ZIP : [[nom, Uint8Array, compresse?], …] → Uint8Array. `compresse` : les mêmes octets passés par
 *  deflate-raw (deflate()), le CRC et la taille d'origine restant ceux de `donnees`. Sans lui, l'entrée est stockée. */
export function ecrireZip(entrees) {
  const enc = new TextEncoder();
  const locaux = [];
  const centraux = [];
  let decalage = 0;
  for (const [nom, donnees, compresse] of entrees) {
    const n = enc.encode(nom);
    const crc = crc32(donnees);
    const corps = compresse || donnees;
    const methode = compresse ? 8 : 0;
    const local = new Uint8Array(30 + n.length);
    const vl = new DataView(local.buffer);
    vl.setUint32(0, 0x04034b50, true);
    vl.setUint16(4, 20, true);
    vl.setUint16(6, 0x0800, true);                 // noms en UTF-8
    vl.setUint16(8, methode, true);
    vl.setUint32(14, crc, true);
    vl.setUint32(18, corps.length, true);
    vl.setUint32(22, donnees.length, true);
    vl.setUint16(26, n.length, true);
    local.set(n, 30);
    const central = new Uint8Array(46 + n.length);
    const vc = new DataView(central.buffer);
    vc.setUint32(0, 0x02014b50, true);
    vc.setUint16(4, 20, true);
    vc.setUint16(6, 20, true);
    vc.setUint16(8, 0x0800, true);
    vc.setUint16(10, methode, true);
    vc.setUint32(16, crc, true);
    vc.setUint32(20, corps.length, true);
    vc.setUint32(24, donnees.length, true);
    vc.setUint16(28, n.length, true);
    vc.setUint32(42, decalage, true);
    central.set(n, 46);
    locaux.push(local, corps);
    centraux.push(central);
    decalage += local.length + corps.length;
  }
  const tailleCentrale = centraux.reduce((s, c) => s + c.length, 0);
  const fin = new Uint8Array(22);
  const vf = new DataView(fin.buffer);
  vf.setUint32(0, 0x06054b50, true);
  vf.setUint16(8, entrees.length, true);
  vf.setUint16(10, entrees.length, true);
  vf.setUint32(12, tailleCentrale, true);
  vf.setUint32(16, decalage, true);
  const out = new Uint8Array(decalage + tailleCentrale + 22);
  let p = 0;
  for (const x of [...locaux, ...centraux, fin]) {
    out.set(x, p);
    p += x.length;
  }
  return out;
}

/** Les octets passés par deflate-raw (méthode 8 du ZIP), par le navigateur. */
export async function deflate(octets) {
  const flux = new Blob([octets]).stream().pipeThrough(new CompressionStream("deflate-raw"));
  return new Uint8Array(await new Response(flux).arrayBuffer());
}

/** Le modèle `modele` (octets d'un .docx) rempli avec la pièce : les octets du .docx à télécharger. */
export async function remplirModele(modele, markdown, piece) {
  const fichiers = lireZip(modele);
  if (!fichiers["word/document.xml"]) throw new Error("modèle Word sans document.xml");
  const dec = new TextDecoder();
  const entrees = [];
  for (const [nom, lire] of Object.entries(fichiers)) {
    let octets = await lire();
    if (nom === "word/document.xml") {
      const xml = dec.decode(octets);
      const debut = xml.indexOf("<w:body>") + "<w:body>".length;
      const section = xml.lastIndexOf("<w:sectPr");
      if (debut < 8 || section < debut || !xml.includes(W)) throw new Error("modèle Word illisible");
      octets = new TextEncoder().encode(xml.slice(0, debut) + corpsWord(markdown, piece) + xml.slice(section));
    }
    entrees.push([nom, octets, await deflate(octets)]);
  }
  // [Content_Types].xml en tête, comme Word l'écrit.
  entrees.sort((a, b) => (a[0] === "[Content_Types].xml" ? -1 : b[0] === "[Content_Types].xml" ? 1 : 0));
  return ecrireZip(entrees);
}

/** « Prenom-Nom-CV-Employeur-Poste.docx », sans accents (dossier.nom_fichier). */
export function nomFichier(identite, f, piece) {
  const plat = (t) => String(t || "").normalize("NFKD").replace(/\p{M}/gu, "");
  const court = (t) => plat(String(t || "").replace(/\b(SA|AG|Sàrl|SARL|GmbH|Ltd)\b/g, "")).replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  const nom = [identite.prenom, identite.nom].filter(Boolean).join("-") || "Candidature";
  const prefixe = plat(nom).replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return `${prefixe}${piece === "cv" ? "-CV" : "-Cover-Letter"}-${court(f.entreprise)}-${court(f.titre)}.docx`;
}
