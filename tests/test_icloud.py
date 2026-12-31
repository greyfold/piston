"""iCloud Mail par IMAP : identifiants, connexion, lecture seule, MIME, relevé du courrier, page Connecteurs.

Aucun test ne joint Apple (conftest : `jamais_le_vrai_icloud`) : un faux serveur IMAP en mémoire joue le rôle
d'imap.mail.me.com, et note chaque commande pour vérifier que rien n'est jamais écrit dans la boîte.
"""

import datetime as dt
import imaplib
import re
import socket
from email.message import EmailMessage

import pytest

from jobsearch import connecteurs, courrier, icloud
from jobsearch.hote.commun import CoffreMemoire

ADRESSE = "camille.exemple@icloud.com"
MDP = "abcdefghijklmnop"
ECRITURES = ("STORE", "APPEND", "COPY", "MOVE", "EXPUNGE", "DELETE", "CREATE", "RENAME")


def mail(uid, objet, jour, corps="", html=None, piece=None, expediteur="RH <rh@exemple.ch>", cte="quoted-printable"):
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = objet, expediteur, ADRESSE
    m["Date"] = "%s 09:12:00 +0100" % dt.date.fromisoformat(jour).strftime("%a, %d %b %Y")
    m["Message-ID"] = "<%d@exemple.ch>" % uid
    if corps:
        m.set_content(corps, cte=cte)
    if html is not None:
        if corps:
            m.add_alternative(html, subtype="html")
        else:
            m.set_content(html, subtype="html", cte="base64")
    if piece:
        m.add_attachment(piece, maintype="application", subtype="pdf", filename="contrat.pdf")
    return {"uid": uid, "jour": jour, "brut": m.as_bytes(), "lu": False}


BOITE = [
    mail(1, "Ancienne candidature", "2026-10-01", "Merci pour votre candidature."),
    mail(2, "Votre candidature — Responsable produit", "2026-12-10",
         "Nous avons le regret de vous informer que le poste a été pourvu."),
    mail(3, "Newsletter de la semaine", "2026-12-11", "Rien à voir."),
    mail(4, "Invitation à un entretien", "2026-12-12", "", html=(
        "<html><head><style>p{color:red}</style></head><body><p>Nous souhaitons vous rencontrer.</p>"
        "<script>alert(1)</script><a href=\"https://exemple.ch/rdv\">Choisir un créneau</a>"
        "<a href=\"javascript:alert(2)\">piège</a></body></html>")),
    mail(5, "Offre de contrat", "2026-12-13", "Veuillez trouver le contrat ci-joint.", piece=b"%PDF-1.4 faux"),
]


class FausseImap:
    """Le serveur IMAP d'iCloud, en mémoire. `refuse` : les identifiants qu'il refuse."""

    def __init__(self, boite=None, refuse=(), dossiers=None):
        self.boite = list(BOITE if boite is None else boite)
        self.refuse, self.commandes, self.connecte, self.ferme = set(refuse), [], None, False
        self.ouvert_en_lecture = None
        self.liste = dossiers if dossiers is not None else [
            b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Sent) "/" "Sent Messages"',
            b'(\\HasNoChildren \\Drafts) "/" "Drafts"', b'(\\Noselect \\HasChildren) "/" "Archives"',
            b'(\\HasNoChildren) "/" "Entw&APw-rfe"', (b'(\\HasNoChildren) "/" {11}', b'Mes "postes"')]

    def __call__(self, hote, port, ssl_context=None, timeout=None):
        assert (hote, port) == ("imap.mail.me.com", 993) and ssl_context is not None and timeout
        return self

    def login(self, utilisateur, mot_de_passe):
        self.commandes.append(("LOGIN", utilisateur))
        if utilisateur in self.refuse or mot_de_passe != MDP:
            raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Authentication failed.")
        self.connecte = utilisateur
        return "OK", [b"LOGIN completed"]

    def list(self):
        self.commandes.append(("LIST",))
        return "OK", list(self.liste)

    def select(self, dossier, readonly=False):
        self.commandes.append(("EXAMINE" if readonly else "SELECT", dossier))
        self.ouvert_en_lecture = readonly
        return ("OK", [str(len(self.boite)).encode()]) if dossier == '"INBOX"' else ("NO", [b"Mailbox does not exist"])

    def uid(self, commande, *args):
        self.commandes.append(("UID", commande) + args)
        assert commande.upper() not in ECRITURES and self.ouvert_en_lecture
        if commande == "SEARCH":
            if args[0] == "SINCE":
                plancher = dt.datetime.strptime(args[1], "%d-%b-%Y").date()
                uids = [m["uid"] for m in self.boite if dt.date.fromisoformat(m["jour"]) >= plancher]
            else:
                uids = [m["uid"] for m in self.boite]
            return "OK", [" ".join(map(str, uids)).encode()]
        if commande == "FETCH":
            voulus = [int(u) for u in args[0].split(",")]
            assert "BODY.PEEK[" in args[1] and "BODY[" not in args[1].replace("BODY.PEEK[", "")
            out = []
            for i, m in enumerate(x for x in self.boite if x["uid"] in voulus):
                if "HEADER.FIELDS" in args[1]:
                    entetes = m["brut"].split(b"\n\n", 1)[0] + b"\n\n"
                    drapeaux = b"\\Seen" if m["lu"] else b""
                    out += [(b"%d (UID %d FLAGS (%s) BODY[HEADER.FIELDS (SUBJECT FROM TO DATE MESSAGE-ID)] {%d}"
                             % (i + 1, m["uid"], drapeaux, len(entetes)), entetes), b")"]
                else:
                    out += [(b"%d (UID %d BODY[]<0> {%d}" % (i + 1, m["uid"], len(m["brut"])), m["brut"]), b")"]
            return "OK", out
        raise AssertionError("commande inattendue : %s" % commande)

    def logout(self):
        self.commandes.append(("LOGOUT",))
        self.ferme = True
        return "BYE", [b""]

    def shutdown(self):
        self.ferme = True


@pytest.fixture
def boite_ajoutee(monkeypatch):
    """Une boîte iCloud ajoutée : l'adresse au profil, le mot de passe dans le coffre (en mémoire)."""
    coffre = CoffreMemoire(**{icloud.TROUSSEAU: MDP})
    monkeypatch.setattr("jobsearch.hote.coffre", lambda: coffre)
    icloud._poser_adresse(ADRESSE)
    connecteurs.activer("icloud")
    return coffre


# --- Identifiants --------------------------------------------------------------------------


@pytest.mark.parametrize("brut,attendu", [
    ("Camille.Exemple@iCloud.com ", "camille.exemple@icloud.com"),
    ("c@me.com", "c@me.com"), ("c@mac.com", "c@mac.com")])
def test_adresses_icloud_acceptees(brut, attendu):
    assert icloud.adresse_valide(brut) == attendu


@pytest.mark.parametrize("brut,motif", [
    ("", "illisible"), ("pas une adresse", "illisible"), ("c@gmail.com", "@icloud.com"),
    ("c@icloud.com.exemple.ch", "@icloud.com"), ("c@icloud.com\nBCC: x@y.ch", "illisible")])
def test_adresses_refusees(brut, motif):
    with pytest.raises(icloud.IcloudImpossible, match=motif):
        icloud.adresse_valide(brut)


def test_mot_de_passe_pour_app():
    assert icloud.mot_de_passe_valide("abcd-efgh-ijkl-mnop") == MDP
    assert icloud.mot_de_passe_valide(" ABCD efgh IJKL mnop ") == MDP
    for faux in ("", "abcd-efgh-ijkl", "abcd-efgh-ijkl-mnop-q", "abcd-efgh-ijkl-mno1", 'abcd"efgh-ijkl-mnop'):
        with pytest.raises(icloud.IcloudImpossible, match="16 lettres"):
            icloud.mot_de_passe_valide(faux)


def test_sans_boite_non_configure():
    with pytest.raises(icloud.IcloudNonConfigure):
        icloud.identifiants()
    assert icloud.etat() == {"adresse": "", "mot_de_passe": False}
    ok, msg = icloud.tester()
    assert not ok and "aucune boîte" in msg


def test_enregistrer_essaie_puis_range_et_retirer_efface(monkeypatch):
    coffre = CoffreMemoire()
    serveur = FausseImap()
    msg = icloud.enregistrer(" Camille.Exemple@icloud.com", "abcd-efgh-ijkl-mnop", coffre=coffre, fabrique=serveur)
    assert ADRESSE in msg and MDP not in msg and serveur.ferme
    assert coffre.lire(icloud.TROUSSEAU) == MDP and icloud.adresse() == ADRESSE
    assert icloud.etat(coffre) == {"adresse": ADRESSE, "mot_de_passe": True}
    assert icloud.etat(coffre, avec_coffre=False)["mot_de_passe"] is False      # depuis le téléphone : coffre non lu
    icloud.retirer(coffre)
    assert coffre.lire(icloud.TROUSSEAU) is None and icloud.adresse() == ""


def test_apple_refuse_rien_n_est_range():
    coffre = CoffreMemoire()
    with pytest.raises(icloud.IdentifiantsRefuses) as e:
        icloud.enregistrer(ADRESSE, "zzzz-zzzz-zzzz-zzzz", coffre=coffre, fabrique=FausseImap())
    assert "zzzz" not in str(e.value) and "account.apple.com" in str(e.value)
    assert coffre.entrees == {} and icloud.adresse() == ""


def test_effacer_les_donnees_retire_le_mot_de_passe():
    from jobsearch import effacement
    coffre = CoffreMemoire(**{icloud.TROUSSEAU: MDP})
    effacement._retirer_cles(coffre)
    assert coffre.lire(icloud.TROUSSEAU) is None


# --- Connexion ---------------------------------------------------------------------------------


def test_identifiant_adresse_complete_d_abord():
    serveur = FausseImap()
    with icloud.Connexion(ADRESSE, MDP, fabrique=serveur) as c:
        assert c.identifiant == ADRESSE
    assert serveur.commandes[0] == ("LOGIN", ADRESSE) and serveur.ferme


def test_repli_sur_la_partie_avant_l_arobase():
    serveur = FausseImap(refuse={ADRESSE})
    with icloud.Connexion(ADRESSE, MDP, fabrique=serveur) as c:
        assert c.identifiant == "camille.exemple"
    assert [x for x in serveur.commandes if x[0] == "LOGIN"] == [("LOGIN", ADRESSE), ("LOGIN", "camille.exemple")]


def test_mot_de_passe_refuse_message_clair_sans_secret():
    serveur = FausseImap()
    with pytest.raises(icloud.IdentifiantsRefuses) as e:
        icloud.Connexion(ADRESSE, "mauvaismotdepass", fabrique=serveur).ouvrir()
    assert "mot de passe pour app" in str(e.value) and "mauvais" not in str(e.value)
    assert "AUTHENTICATIONFAILED" in str(e.value) and serveur.ferme


@pytest.mark.parametrize("erreur,motif", [
    (socket.timeout("timed out"), "délai dépassé"), (TimeoutError(), "délai dépassé"),
    (ConnectionRefusedError(), "injoignable"), (socket.gaierror(8, "nodename"), "injoignable")])
def test_reseau_en_panne(erreur, motif):
    def fabrique(*a, **k):
        raise erreur
    with pytest.raises(icloud.IcloudImpossible, match=motif):
        icloud.verifier(ADRESSE, MDP, fabrique=fabrique)


def test_dossiers_y_compris_utf7_et_litteraux():
    with icloud.Connexion(ADRESSE, MDP, fabrique=FausseImap()) as c:
        assert c.dossiers() == ["INBOX", "Sent Messages", "Drafts", "Entwürfe", 'Mes "postes"']


def test_noms_de_dossiers_utf7_aller_retour():
    for nom in ("INBOX", "Entwürfe", "Candidatures & réponses", "日本語", "a&b"):
        assert icloud._decoder_utf7(icloud._encoder_utf7(nom)) == nom
    assert icloud._encoder_utf7("Entwürfe") == "Entw&APw-rfe"


# --- Recherche et lecture, en lecture seule ------------------------------------------------------


def test_recherche_filtre_par_objet_et_date_sans_rien_ecrire():
    serveur = FausseImap()
    with icloud.Connexion(ADRESSE, MDP, fabrique=serveur) as c:
        r = c.chercher("INBOX", mots=["candidature", "ENTRETIEN", "offre"], depuis="2026-12-01")
    assert [m["uid"] for m in r] == [5, 4, 2]                                # du plus récent, sans l'ancienne
    assert r[2]["objet"] == "Votre candidature — Responsable produit" and r[2]["lu"] is False
    assert r[2]["date"].startswith("2026-12-10") and r[2]["expediteur"] == "RH <rh@exemple.ch>"
    assert ("EXAMINE", '"INBOX"') in serveur.commandes and not any(x[0] == "SELECT" for x in serveur.commandes)
    assert ("UID", "SEARCH", "SINCE", "01-Dec-2026") in serveur.commandes
    assert not any(x[1].upper() in ECRITURES for x in serveur.commandes if x[0] == "UID")


def test_recherche_par_expediteur_et_limite():
    with icloud.Connexion(ADRESSE, MDP, fabrique=FausseImap()) as c:
        assert len(c.chercher(limite=2)) == 2
        assert c.chercher(expediteur="personne@ailleurs.ch") == []
        assert [m["uid"] for m in c.chercher(mots=["entretien"], expediteur="RH")] == [4]


def test_dossier_inconnu():
    with icloud.Connexion(ADRESSE, MDP, fabrique=FausseImap()) as c:
        with pytest.raises(icloud.IcloudImpossible, match="does not exist"):
            c.chercher("Absent")


def test_message_texte_quoted_printable_utf8():
    with icloud.Connexion(ADRESSE, MDP, fabrique=FausseImap()) as c:
        m = c.message(2, dossier="INBOX")
    assert "le poste a été pourvu" in m["texte"] and m["pieces_jointes"] == []
    assert m["message_id"] == "<2@exemple.ch>" and m["destinataires"] == ADRESSE


def test_message_html_devient_texte_sans_script_et_garde_les_liens():
    with icloud.Connexion(ADRESSE, MDP, fabrique=FausseImap()) as c:
        m = c.message(4, dossier="INBOX")
    assert "Nous souhaitons vous rencontrer." in m["texte"]
    assert "Choisir un créneau : https://exemple.ch/rdv" in m["texte"]
    from jobsearch.sources.alertes import liens
    assert liens(m["texte"]) == [("Choisir un créneau", "https://exemple.ch/rdv")]
    assert "alert" not in m["texte"] and "color" not in m["texte"] and "javascript" not in m["texte"]
    assert "<p>" not in m["texte"]


def test_pieces_jointes_decrites_jamais_ouvertes():
    with icloud.Connexion(ADRESSE, MDP, fabrique=FausseImap()) as c:
        m = c.message(5, dossier="INBOX", longueur=10)
    assert m["pieces_jointes"] == [{"nom": "contrat.pdf", "type": "application/pdf", "taille": 13}]
    assert m["texte"] == "Veuillez t"                                       # coupé à la longueur demandée


def test_base64_et_jeu_de_caracteres_inconnu():
    brut = (b"Subject: =?utf-8?b?UsOpcG9uc2U=?=\nFrom: a@b.ch\nDate: Thu, 10 Dec 2026 08:00:00 +0000\n"
            b"Content-Type: text/plain; charset=x-inconnu\nContent-Transfer-Encoding: base64\n\n"
            b"Qm9uam91ciBDYW1pbGxl\n")
    boite = [{"uid": 9, "jour": "2026-12-10", "brut": brut, "lu": True}]
    with icloud.Connexion(ADRESSE, MDP, fabrique=FausseImap(boite=boite)) as c:
        r = c.chercher(mots=["réponse"])
        m = c.message(9)
    assert r[0]["objet"] == "Réponse" and r[0]["lu"] is True
    assert m["texte"] == "Bonjour Camille"


def test_date_illisible_et_format_imap():
    assert icloud._date_lisible("pas une date") == "" and icloud._date_lisible("") == ""
    assert icloud._date_imap("2026-03-05") == "05-Mar-2026"


# --- Relevé du courrier et alertes ---------------------------------------------------------------


def test_lire_au_format_du_courrier(boite_ajoutee):
    serveur = FausseImap()
    msgs = icloud.lire(["candidature", "entretien"], "2026-12-01", fabrique=serveur)
    assert [m["subject"] for m in msgs] == ["Invitation à un entretien", "Votre candidature — Responsable produit"]
    m = msgs[1]
    assert m["account"] == ADRESSE and m["internet_message_id"] == "<2@exemple.ch>" and m["mail_link"] == ""
    assert m["received_date"].startswith("2026-12-10") and courrier._date(m) == "2026-12-10"
    assert courrier.classer(m["subject"], m["content_preview"])[0] == "refus"
    assert serveur.ferme and sum(1 for x in serveur.commandes if x[0] == "LOGIN") == 1    # une seule connexion


def test_courrier_sans_boite_ignore_sans_panne(reg):
    connecteurs.activer("icloud")
    b = courrier.relever(reg)
    assert "aucune boîte" in b["ignore"] and "pannes" not in b


def test_courrier_icloud_en_panne_le_dit(reg, boite_ajoutee, monkeypatch):
    monkeypatch.setattr(icloud, "_imap_ssl", FausseImap(refuse={ADRESSE, "camille.exemple"}))
    with pytest.raises(courrier.CourrierImpossible, match="iCloud Mail : Apple refuse"):
        courrier.relever(reg)


def test_courrier_releve_par_icloud(reg, boite_ajoutee, monkeypatch):
    from conftest import annonce
    annonce(reg, entreprise="Exemple SA", titre="Responsable produit", statut="candidature", postulee_le="2026-12-01")
    reg.commit()
    monkeypatch.setattr(icloud, "_imap_ssl", FausseImap(boite=[mail(
        7, "Votre candidature chez Exemple SA", "2026-12-14",
        "Nous avons le regret de vous informer que nous avons retenu d'autres candidats.")]))
    b = courrier.relever(reg)
    assert b["boites"] == ["iCloud Mail"] and b["lies"] == 1 and b["appliques"] == 1


def test_alertes_sans_boite_icloud_ne_cassent_pas(reg):
    from jobsearch.sources.alertes import AlertesEmail
    connecteurs.activer("icloud")
    src = AlertesEmail(reg, client=None)
    assert src.tester() == 1 and src._messages("2026-12-01") == []


# --- Page Connecteurs -------------------------------------------------------------------------


@pytest.fixture
def web(reg, monkeypatch):
    from fastapi.testclient import TestClient
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    coffre = CoffreMemoire()
    monkeypatch.setattr("jobsearch.hote.coffre", lambda: coffre)
    monkeypatch.setattr(icloud, "_imap_ssl", FausseImap())
    client = TestClient(appmod.app)
    client.coffre = coffre
    return client


def test_page_propose_d_ajouter_la_boite(web):
    page = web.get("/connecteurs").text
    assert 'id="icloud"' in page and "Ajouter ta boîte iCloud" in page and 'id="modale-icloud"' in page
    assert 'action="/connecteurs/icloud/ajouter"' in page and "account.apple.com" in page
    assert 'type="password"' in page and 'name="mot_de_passe"' in page


def test_ajouter_puis_retirer_la_boite(web):
    r = web.post("/connecteurs/icloud/ajouter", data={"adresse": ADRESSE, "mot_de_passe": "abcd-efgh-ijkl-mnop"},
                 follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("ok=1#icloud")
    assert web.coffre.lire(icloud.TROUSSEAU) == MDP and connecteurs.actif("icloud")
    page = web.get("/connecteurs").text
    assert ADRESSE in page and "Remplacer la boîte" in page and MDP not in page and 'value="abcd' not in page
    assert 'id="confirmer-retirer-icloud"' in page
    r = web.post("/connecteurs/icloud/retirer", follow_redirects=False)
    assert r.status_code == 303 and web.coffre.lire(icloud.TROUSSEAU) is None and not connecteurs.actif("icloud")
    assert ADRESSE not in web.get("/connecteurs").text


def test_ajout_refuse_par_apple(web):
    r = web.post("/connecteurs/icloud/ajouter", data={"adresse": ADRESSE, "mot_de_passe": "zzzz-zzzz-zzzz-zzzz"},
                 follow_redirects=False)
    assert r.status_code == 303 and "ok=0" in r.headers["location"]
    assert web.coffre.entrees == {} and not connecteurs.actif("icloud")


@pytest.mark.parametrize("adresse,mdp", [("", ""), ("c@gmail.com", "abcd-efgh-ijkl-mnop"), (ADRESSE, "court"),
                                         ("<script>@icloud.com", "abcd-efgh-ijkl-mnop")])
def test_ajout_mal_forme(web, adresse, mdp):
    r = web.post("/connecteurs/icloud/ajouter", data={"adresse": adresse, "mot_de_passe": mdp}, follow_redirects=False)
    assert r.status_code == 303 and "ok=0" in r.headers["location"] and web.coffre.entrees == {}


def test_depuis_le_telephone_refuse(web, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "depuis_le_mac", lambda request: False)
    r = web.post("/connecteurs/icloud/ajouter", data={"adresse": ADRESSE, "mot_de_passe": MDP}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and web.coffre.entrees == {}
    page = web.get("/connecteurs").text
    assert 'id="modale-icloud"' not in page and "réseau local n'est pas chiffré" in page
    assert "ok=0" in web.post("/connecteurs/icloud/retirer", follow_redirects=False).headers["location"]


def test_bouton_tester(web):
    web.post("/connecteurs/icloud/ajouter", data={"adresse": ADRESSE, "mot_de_passe": MDP})
    r = web.post("/connecteurs/icloud/tester", follow_redirects=False)
    assert "ok=1" in r.headers["location"] and re.search(r"Apple.*accepte", r.headers["location"].replace("%20", " "))
