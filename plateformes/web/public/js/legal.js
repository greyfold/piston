// Pages Conditions et Confidentialité : lisibles sans compte. Seule l'identité de l'exploitant vient du serveur
// (config.php, « exploitant ») ; si elle manque, la page le dit au lieu d'inventer un nom.
const MANQUE = "(à compléter par l'exploitant dans config.php)";

async function remplir() {
  let e = {};
  try {
    const r = await fetch("/api/exploitant", { headers: { "X-Piston": "1" }, credentials: "same-origin", cache: "no-store" });
    if (r.ok) e = await r.json();
  } catch {
    // Réseau coupé : les champs restent « à compléter ».
  }
  for (const el of document.querySelectorAll("[data-exploitant]")) {
    const v = String(e[el.dataset.exploitant] || "").trim();
    if (el.dataset.exploitant === "contact" && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) {
      const a = document.createElement("a");
      a.href = `mailto:${v}`;
      a.textContent = v;
      el.replaceChildren(a);
    } else {
      el.textContent = v || MANQUE;
    }
  }
}

remplir();
