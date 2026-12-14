"""Relais des signalements (services/relais-signalements, PHP) : lancé avec `php -S` face à un faux GitHub local.
Il publie l'issue avec son jeton, garde et cite la capture, neutralise les mentions, refuse ce qui n'est pas
attendu et limite les envois, qu'il joigne GitHub par curl ou, sans lui, par les flux de PHP. Sans PHP sur la
machine, ces tests sont sautés."""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest

RELAIS = Path(__file__).resolve().parents[1] / "services" / "relais-signalements"
PHP = shutil.which("php")
pytestmark = pytest.mark.skipif(not PHP, reason="PHP absent : le relais n'est pas essayé ici")


def _avec_curl():
    modules = subprocess.run([PHP, "-m"], capture_output=True, text=True, timeout=30).stdout.lower().split()
    return "curl" in modules


def png(largeur=4, hauteur=3):
    """Une petite image PNG valide, gris uni."""
    brut = b"".join(b"\x00" + b"\x80" * largeur for _ in range(hauteur))

    def morceau(genre, donnees):
        return struct.pack(">I", len(donnees)) + genre + donnees + struct.pack(">I", zlib.crc32(genre + donnees))
    return (b"\x89PNG\r\n\x1a\n" + morceau(b"IHDR", struct.pack(">IIBBBBB", largeur, hauteur, 8, 0, 0, 0, 0))
            + morceau(b"IDAT", zlib.compress(brut)) + morceau(b"IEND", b""))


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FauxGitHub(BaseHTTPRequestHandler):
    recues, etiquettes = [], []

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        recue = {"chemin": self.path, "auth": self.headers.get("Authorization"), "corps": corps}
        if self.path.endswith("/labels"):
            FauxGitHub.etiquettes.append(recue)
            code, rep = (200, [{"name": corps["labels"][0]}]) if corps["labels"] != ["question"] else (404, {})
        elif corps["title"].endswith("panne"):
            FauxGitHub.recues.append(recue)
            code, rep = 500, {"message": "panne"}
        else:
            FauxGitHub.recues.append(recue)
            n = len(FauxGitHub.recues)
            code, rep = 201, {"number": n, "html_url": "https://github.com/exemple/projet/issues/%d" % n}
        donnees = json.dumps(rep).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(donnees)))
        self.end_headers()
        self.wfile.write(donnees)

    def log_message(self, *a):
        pass


@pytest.fixture(params=["curl", "flux"])
def relais(request, tmp_path):
    """Le relais, qui joint GitHub par curl, ou par les flux de PHP quand curl manque (rendu absent ici)."""
    if request.param == "curl" and not _avec_curl():
        pytest.skip("PHP sans l'extension curl : seule la voie des flux est essayée ici")
    sans_curl = ["-d", "disable_functions=curl_init"] if request.param == "flux" else []
    FauxGitHub.recues, FauxGitHub.etiquettes = [], []
    github = HTTPServer(("127.0.0.1", 0), FauxGitHub)
    threading.Thread(target=github.serve_forever, daemon=True).start()
    config = tmp_path / "config.php"
    config.write_text("""<?php return [
        'jeton' => 'jeton-de-test', 'depot' => 'exemple/projet', 'sel' => 'sel',
        'api' => 'http://127.0.0.1:%d', 'limites' => ['heure' => 4, 'jour' => 20, 'total_jour' => 200],
        'donnees' => '%s', 'captures' => '%s', 'adresse_captures' => 'https://relais.exemple/captures/',
    ];""" % (github.server_port, tmp_path / "donnees", tmp_path / "captures"))
    port = port_libre()
    php = subprocess.Popen([PHP, *sans_curl, "-S", "127.0.0.1:%d" % port, "-t", str(RELAIS)], cwd=RELAIS,
                           env={**os.environ, "PISTON_RELAIS_CONFIG": str(config)},   # tout l'environnement : sans lui, PHP n'ouvre pas de port sous Windows
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    adresse = "http://127.0.0.1:%d/" % port
    for _ in range(50):
        try:
            httpx.get(adresse, timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(.1)
    try:
        yield adresse, tmp_path
    finally:
        php.terminate()
        php.wait(5)
        github.shutdown()


def envoyer(adresse, donnees, entete=True):
    return httpx.post(adresse, json=donnees, headers={"X-Piston": "signalement"} if entete else {}, timeout=10)


def test_relais_publie_l_issue_avec_sa_capture(relais):
    adresse, dossier = relais
    image = png()
    r = envoyer(adresse, {"titre": "Erreur : bouton cassé", "etiquette": "bug",
                          "corps": "### Description\n\nVu par @quelqu'un et @autre.\n\n### Capture\n\n"
                                   "![Capture anonymisée](capture.png)\n\n### Contexte",
                          "capture": base64.b64encode(image).decode()})
    assert r.status_code == 201, r.text
    assert r.json() == {"numero": 1, "url": "https://github.com/exemple/projet/issues/1"}
    recue = FauxGitHub.recues[-1]
    assert recue["chemin"] == "/repos/exemple/projet/issues" and recue["auth"] == "Bearer jeton-de-test"
    assert recue["corps"]["title"] == "Erreur : bouton cassé" and "labels" not in recue["corps"]
    # L'étiquette, posée après coup sur l'issue créée (la création l'ignorerait).
    assert FauxGitHub.etiquettes[-1]["chemin"] == "/repos/exemple/projet/issues/1/labels"
    assert FauxGitHub.etiquettes[-1]["corps"] == {"labels": ["bug"]}
    corps = recue["corps"]["body"]
    assert "@quelqu" not in corps and "&#64;quelqu'un" in corps and "(capture.png)" not in corps
    captures = list((dossier / "captures").glob("*.png"))
    assert len(captures) == 1 and len(captures[0].stem) == 32
    # Lisibles par le serveur web (sinon 403) ; les limites, non.
    if os.name == "posix":                   # les droits du serveur (Linux) ; Windows n'en a pas l'équivalent
        assert (dossier / "captures").stat().st_mode & 0o777 == 0o755 and captures[0].stat().st_mode & 0o777 == 0o644
        assert (dossier / "donnees").stat().st_mode & 0o007 == 0
    assert "Require all denied" in (dossier / "captures" / ".htaccess").read_text() and ".png" not in (dossier / "captures" / ".htaccess").read_text()
    assert "](https://relais.exemple/captures/%s)" % captures[0].name in corps
    assert captures[0].read_bytes().startswith(b"\x89PNG")
    assert "Require all denied" in (dossier / "donnees" / ".htaccess").read_text()
    # L'adresse IP n'est pas gardée telle quelle.
    assert "127.0.0.1" not in (dossier / "donnees" / "limites.json").read_text()

    # Sans capture : la ligne prévue devient « pas de capture » ; étiquette inconnue : aucune.
    r = envoyer(adresse, {"titre": "Question : où ?", "etiquette": "spam", "corps": "![Capture anonymisée](capture.png)"})
    assert r.status_code == 201 and len(FauxGitHub.etiquettes) == 1
    assert FauxGitHub.recues[-1]["corps"]["body"] == "_(pas de capture)_"


def test_relais_refuse_ce_qui_n_est_pas_attendu(relais):
    adresse, dossier = relais
    assert httpx.get(adresse).status_code == 405
    assert envoyer(adresse, {"titre": "x", "corps": "y"}, entete=False).status_code == 400
    assert httpx.post(adresse, content=b"{pas du json", headers={"X-Piston": "signalement"}).status_code == 400
    assert envoyer(adresse, {"titre": "", "corps": "y"}).status_code == 400
    assert envoyer(adresse, {"titre": "x" * 201, "corps": "y"}).status_code == 400
    assert envoyer(adresse, {"titre": "x", "corps": "y" * 60001}).status_code == 400
    assert envoyer(adresse, {"titre": "x", "corps": 3}).status_code == 400
    faux = base64.b64encode(b"<?php echo 1; ?>").decode()
    assert envoyer(adresse, {"titre": "x", "corps": "y", "capture": faux}).status_code == 400
    assert envoyer(adresse, {"titre": "x", "corps": "y", "capture": "pas du base64 !"}).status_code == 400
    assert not FauxGitHub.recues and not (dossier / "captures").exists()


def test_relais_github_refuse_ou_etiquette_refusee(relais):
    adresse, dossier = relais
    r = envoyer(adresse, {"titre": "Erreur : panne", "corps": "y", "capture": base64.b64encode(png()).decode()})
    assert r.status_code == 502 and "GitHub" in r.json()["erreur"]
    assert not list((dossier / "captures").glob("*.png"))                 # la capture d'un échec est effacée
    # L'étiquette refusée : l'issue reste publiée.
    r = envoyer(adresse, {"titre": "Question : où ?", "corps": "y", "etiquette": "question"})
    assert r.status_code == 201 and FauxGitHub.etiquettes[-1]["corps"] == {"labels": ["question"]}


def test_relais_limite_les_envois(relais):
    adresse, _ = relais
    for i in range(4):
        assert envoyer(adresse, {"titre": "Essai %d" % i, "corps": "y"}).status_code == 201
    r = envoyer(adresse, {"titre": "Essai de trop", "corps": "y"})
    assert r.status_code == 429 and len(FauxGitHub.recues) == 4
