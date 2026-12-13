// Le texte d'un CV, lu dans le navigateur : rien ne part vers le serveur de Piston (parcours.texte_du_fichier).
// PDF : pdf.js (vendor/pdfjs, Mozilla, Apache 2.0), sa couche texte ; Word (.docx) : l'archive ouverte ici
// (DecompressionStream), son document.xml lu paragraphe par paragraphe ; sinon du texte brut.

export class LectureImpossible extends Error {}

export const TAILLE_MAX = 10 * 1024 * 1024;

// --- Archive ZIP (Word) --------------------------------------------------------------------------------------

/** Les fichiers d'une archive ZIP : { nom: () => Promise<Uint8Array> } (stockés ou « deflate »). */
export function lireZip(octets) {
  const v = new DataView(octets.buffer, octets.byteOffset, octets.byteLength);
  let fin = -1;
  for (let i = octets.length - 22; i >= Math.max(0, octets.length - 65557); i--) {
    if (v.getUint32(i, true) === 0x06054b50) { fin = i; break; }
  }
  if (fin < 0) throw new LectureImpossible("archive illisible");
  const n = v.getUint16(fin + 10, true);
  let p = v.getUint32(fin + 16, true);
  const fichiers = {};
  const dec = new TextDecoder();
  for (let i = 0; i < n; i++) {
    if (v.getUint32(p, true) !== 0x02014b50) throw new LectureImpossible("archive illisible");
    const methode = v.getUint16(p + 10, true);
    const taille = v.getUint32(p + 20, true);
    const lNom = v.getUint16(p + 28, true);
    const lExtra = v.getUint16(p + 30, true);
    const lCom = v.getUint16(p + 32, true);
    const local = v.getUint32(p + 42, true);
    const nom = dec.decode(octets.subarray(p + 46, p + 46 + lNom));
    fichiers[nom] = async () => {
      const debut = local + 30 + v.getUint16(local + 26, true) + v.getUint16(local + 28, true);
      const brut = octets.subarray(debut, debut + taille);
      if (methode === 0) return brut;
      if (methode !== 8) throw new LectureImpossible("archive illisible");
      const flux = new Blob([brut]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
      return new Uint8Array(await new Response(flux).arrayBuffer());
    };
    p += 46 + lNom + lExtra + lCom;
  }
  return fichiers;
}

const W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";

/** Le texte d'un document.xml de Word : un paragraphe par ligne, les tabulations en espaces, les puces gardées. */
export function texteWordXml(xml) {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  if (doc.querySelector("parsererror")) throw new LectureImpossible("document Word illisible");
  const lignes = [];
  for (const p of doc.getElementsByTagNameNS(W, "p")) {
    let t = "";
    const marche = (n) => {
      for (const c of n.childNodes) {
        if (c.namespaceURI === W && c.localName === "t") t += c.textContent;
        else if (c.namespaceURI === W && (c.localName === "tab")) t += " ";
        else if (c.namespaceURI === W && (c.localName === "br" || c.localName === "cr")) t += "\n";
        else if (c.nodeType === 1 && !(c.namespaceURI === W && c.localName === "p")) marche(c);
      }
    };
    marche(p);
    const liste = p.getElementsByTagNameNS(W, "numPr").length > 0;
    if (t.trim()) lignes.push((liste ? "• " : "") + t.trim());
  }
  return lignes.join("\n");
}

async function texteWord(octets) {
  const zip = lireZip(octets);
  if (!zip["word/document.xml"]) throw new LectureImpossible("ce fichier Word n'a pas de texte");
  const xml = new TextDecoder().decode(await zip["word/document.xml"]());
  return texteWordXml(xml);
}

// --- PDF -------------------------------------------------------------------------------------------------------

let pdfjs = null;

async function textePdf(octets) {
  if (!pdfjs) {
    pdfjs = await import("/vendor/pdfjs/pdf.min.mjs");
    pdfjs.GlobalWorkerOptions.workerSrc = "/vendor/pdfjs/pdf.worker.min.mjs";
  }
  const tache = pdfjs.getDocument({ data: octets, isEvalSupported: false, disableFontFace: true, useSystemFonts: false, verbosity: 0 });
  let doc;
  try {
    doc = await tache.promise;
  } catch {
    await tache.destroy();
    throw new LectureImpossible("ce PDF n'a pas pu être ouvert (protégé ou abîmé)");
  }
  const pages = [];
  try {
    for (let i = 1; i <= Math.min(doc.numPages, 20); i++) {
      const page = await doc.getPage(i);
      const contenu = await page.getTextContent();
      let ligne = "";
      const lignes = [];
      for (const x of contenu.items) {
        if (typeof x.str !== "string") continue;
        ligne += x.str;
        if (x.hasEOL) { lignes.push(ligne); ligne = ""; }
      }
      if (ligne) lignes.push(ligne);
      pages.push(lignes.join("\n"));
    }
  } finally {
    await tache.destroy();
  }
  return pages.join("\n\n");
}

// --- Entrée ----------------------------------------------------------------------------------------------------

/** Le texte d'un fichier choisi par la personne (File ou Blob avec `name`). */
export async function texteDuFichier(fichier) {
  if (!fichier || !fichier.size) throw new LectureImpossible("le fichier est vide");
  if (fichier.size > TAILLE_MAX) throw new LectureImpossible("le fichier dépasse 10 Mo");
  const nom = String(fichier.name || "").toLowerCase();
  const octets = new Uint8Array(await fichier.arrayBuffer());
  let texte;
  if (nom.endsWith(".pdf") || (octets[0] === 0x25 && octets[1] === 0x50 && octets[2] === 0x44 && octets[3] === 0x46)) {
    texte = await textePdf(octets);
    if (texte.replace(/\s/g, "").length < 40) {
      throw new LectureImpossible("ce PDF ne contient pas de texte (c'est une image) : colle plutôt le texte de ton CV");
    }
  } else if (nom.endsWith(".docx")) {
    texte = await texteWord(octets);
  } else if (nom.endsWith(".doc")) {
    throw new LectureImpossible("l'ancien format Word (.doc) n'est pas lu : enregistre-le en .docx ou en PDF");
  } else if (/\.(txt|md|text)$/.test(nom) || !nom.includes(".")) {
    texte = new TextDecoder().decode(octets);
  } else {
    throw new LectureImpossible("format non lu : PDF, Word (.docx) ou texte");
  }
  return texte.replace(/\r\n?/g, "\n").replace(/[ \t ]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}
