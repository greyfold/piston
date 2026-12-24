"""Exerce le démarrage Piston et compare /etat dans WSL et depuis Windows sur le runner."""

import inspect
import json
import os
import subprocess
import sys

from jobsearch import vm
from jobsearch.travailleur import jeton
from jobsearch.vm import wsl


def sonder_http(port, fichier_jeton):
    """Même mesure sur les deux systèmes, en HTTP direct. Seuls des champs fixes sont retournés."""
    import http.client
    import json
    import socket
    from pathlib import Path

    resultat = {}
    try:
        jeton = Path(fichier_jeton).read_text(encoding="utf-8").strip() if fichier_jeton else ""
        resultat["jeton_lisible"] = bool(jeton)
    except OSError as exc:
        jeton = ""
        resultat["lecture_jeton"] = type(exc).__name__

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3):
            resultat["tcp"] = "ok"
    except OSError as exc:
        resultat["tcp"] = type(exc).__name__
        return resultat

    connexion = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        entetes = {"Authorization": "Bearer " + jeton} if jeton else {}
        connexion.request("GET", "/etat", headers=entetes)
        reponse = connexion.getresponse()
        resultat["http"] = reponse.status
        if reponse.status == 200:
            etat = json.loads(reponse.read(65536))
            resultat["etat_piston"] = isinstance(etat, dict) and {"version", "code", "moteurs"} <= etat.keys()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        resultat["erreur_http"] = type(exc).__name__
    finally:
        connexion.close()
    return resultat


def sonder_wsl(port):
    script = "python3 - <<'PY'\n" + inspect.getsource(sonder_http) + """
import json
import subprocess
processus = subprocess.run(
    ["pgrep", "-f", "[v]env/bin/jobsearch travailleur"], stdout=subprocess.DEVNULL, check=False
)
resultat = sonder_http(%d, "/donnees/travailleur.jeton")
resultat["processus"] = {0: "présent", 1: "absent"}.get(processus.returncode, "sonde en erreur")
print(json.dumps(resultat))
PY
""" % port
    try:
        retour = wsl.shell(script, timeout=30)
        if retour.returncode != 0:
            return {"code_wsl": retour.returncode}
        return json.loads(retour.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired, vm.VMImpossible) as exc:
        return {"erreur_sonde": type(exc).__name__}


def sonder_isolement():
    """Ce que voit le compte de la VM (celui des moteurs d'IA) : ni WSLg, ni le PC Windows par la passerelle de WSL,
    mais Internet et le DNS. Seulement pour une version qui pose ce filtre (vm/wsl.py, FILTRER)."""
    if not hasattr(wsl, "FILTRER"):
        return {"filtre": "absent de cette version"}
    script = """python3 - <<'PY'
import errno, json, os, socket, subprocess
def essai(hote, port):
    s = socket.socket()
    s.settimeout(8)
    try:
        s.connect((hote, port))
        return "ouvert"
    except ConnectionRefusedError:
        return "ferme"
    except OSError as e:
        return "interdit" if e.errno == errno.EHOSTUNREACH else type(e).__name__
    finally:
        s.close()
passerelle = subprocess.run(["sh", "-c", "ip route show default | awk '{print $3; exit}'"],
                            capture_output=True, text=True).stdout.strip()
r = {"wslg_monte": os.path.ismount("/mnt/wslg"), "passerelle": passerelle,
     "passerelle_445": essai(passerelle, 445) if passerelle else None,
     "prive_10": essai("10.123.45.67", 80), "lien_local": essai("169.254.169.254", 80)}
try:
    socket.getaddrinfo("github.com", 443)
    r["dns"] = "ok"
except OSError as e:
    r["dns"] = type(e).__name__
r["internet_443"] = essai("github.com", 443)
print(json.dumps(r))
PY
"""
    try:
        retour = wsl.shell(script, timeout=90)
        if retour.returncode != 0:
            return {"code_wsl": retour.returncode, "sortie": (retour.stderr or "")[-300:]}
        resultat = json.loads(retour.stdout)
        table = wsl.shell("nft list table inet piston_filtre >/dev/null && echo chargee", root=True, timeout=30)
        resultat["table"] = (table.stdout or "").strip() or "absente"
        return resultat
    except (OSError, ValueError, subprocess.TimeoutExpired, vm.VMImpossible) as exc:
        return {"erreur_sonde": type(exc).__name__}


def isolement_correct(resultat):
    if resultat.get("filtre") == "absent de cette version":
        return True
    return (resultat.get("table") == "chargee" and resultat.get("wslg_monte") is False
            and resultat.get("prive_10") == "interdit" and resultat.get("lien_local") == "interdit"
            and resultat.get("passerelle_445") in ("interdit", None)
            and resultat.get("dns") == "ok" and resultat.get("internet_443") == "ouvert")


def sonder_client():
    """Mesure avec le client de Piston, qui peut différer de la requête HTTP directe."""
    try:
        etat = vm.travailleur_etat()
        return {"code_a_jour": etat.get("code") == vm.empreinte_code()}
    except Exception as exc:
        resultat = {"erreur": type(exc).__name__}
        if exc.__cause__ is not None:
            resultat["cause"] = type(exc.__cause__).__name__
        return resultat


def journaux(cas, lignes=60):
    """La fin des journaux du démarrage et de la VM, pour comprendre un échec sur le runner."""
    for f in (vm.DATA / "logs" / "vm.log", jeton.partage() / "logs" / "travailleur.log",
              jeton.partage() / "logs" / "ecran.log"):
        print("--- %s · %s" % (cas, f.name), flush=True)
        try:
            print("\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-lignes:]), flush=True)
        except OSError as exc:
            print("(illisible : %s)" % type(exc).__name__, flush=True)


def tester_demarrage(cas):
    rapport = {"cas": cas}
    try:
        vm.demarrer()
        rapport["demarrage"] = "prêt"
    except Exception as exc:
        rapport["demarrage"] = type(exc).__name__
        rapport["erreur"] = str(exc)[:600]               # runner jetable : aucune donnée de personne
        suivi = vm.diagnostic() or {}
        rapport["etape"] = suivi.get("etape")
        rapport["duree_etape_s"] = suivi.get("etape_s")
        rapport["durees_s"] = suivi.get("durees")
    rapport["windows"] = sonder_http(vm.port(), jeton.chemin())
    statut = (vm.instance() or {}).get("status")
    rapport["distribution"] = statut
    if statut == "Running":
        rapport["wsl"] = sonder_wsl(vm.port())
        rapport["client_piston"] = sonder_client()
        rapport["isolement"] = sonder_isolement()
    print(json.dumps(rapport, ensure_ascii=False), flush=True)
    if rapport["demarrage"] != "prêt":
        journaux(cas)
    return (
        rapport["demarrage"] == "prêt"
        and rapport["windows"].get("etat_piston") is True
        and rapport.get("wsl", {}).get("etat_piston") is True
        and rapport.get("client_piston", {}).get("code_a_jour") is True
        and isolement_correct(rapport.get("isolement", {}))
    )


def main():
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true" or not os.environ.get("JOBSEARCH_DATA"):
        raise SystemExit("Ce test de démarrage est prévu pour un runner GitHub Actions Windows avec ses données d'essai.")
    if vm.instance():
        raise SystemExit("La distribution d'essai existe déjà. Le cas VM neuve exige un runner vierge.")
    vm.DATA.mkdir(parents=True, exist_ok=True)
    libre = vm.espace_libre_go()
    minimum = vm.LIBRE_MIN_GO["creer"]
    print(json.dumps({"espace_libre_gio": libre, "minimum_gio": minimum}), flush=True)
    if libre is not None and libre < minimum:
        raise SystemExit("Espace disque insuffisant sur le runner pour créer la distribution Piston.")
    print(json.dumps({"port_avant_demarrage": vm.port(), "windows": sonder_http(vm.port(), None)}), flush=True)
    neuf = tester_demarrage("VM neuve")
    if not vm.instance():
        raise SystemExit("La distribution n'a pas été créée. Le scénario VM existante est indisponible.")
    wsl.eteindre()
    if not vm.eteinte():
        raise SystemExit("Impossible de vérifier l'arrêt avant le scénario VM existante.")
    existant = tester_demarrage("VM existante")
    return 0 if neuf and existant else 1


if __name__ == "__main__":
    sys.exit(main())
