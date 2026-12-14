<?php

declare(strict_types=1);

namespace Piston;

use PDO;

/**
 * L'API JSON de Piston web (`/api/…`).
 *
 * Toute requête porte l'en-tête `X-Piston: 1` : un formulaire ou une image d'un autre site ne
 * peut pas le poser, et un script d'un autre site déclencherait un contrôle CORS que le serveur
 * ne satisfait jamais. Une en-tête `Origin` différente de `origine` est refusée. Le cookie de
 * session est HttpOnly, SameSite=Strict, et préfixé `__Host-` en HTTPS.
 */
final class Api
{
    private Comptes $comptes;
    private Sessions $sessions;
    private Coffre $coffre;
    private Limiteur $limiteur;
    private Relais $relais;

    public function __construct(private readonly PDO $pdo, private readonly Config $config, ?Relais $relais = null)
    {
        $this->comptes = new Comptes($pdo, $config);
        $this->sessions = new Sessions($pdo, $config);
        $this->coffre = new Coffre($pdo);
        $this->limiteur = new Limiteur($pdo, $config);
        $this->relais = $relais ?? new Relais($config);
    }

    public function traiter(Requete $r): Reponse
    {
        try {
            $this->controler($r);
            if (random_int(1, 100) === 1) {
                $this->sessions->purger();
                $this->limiteur->purger();
            }
            return $this->router($r);
        } catch (ErreurApi $e) {
            return new Reponse($e->statut, ['erreur' => $e->cle] + $e->details);
        } catch (\Throwable $e) {
            // Le journal ne reçoit que le type et le lieu de l'erreur, jamais la requête.
            error_log(sprintf('piston-web : %s dans %s:%d', $e::class, $e->getFile(), $e->getLine()));
            return new Reponse(500, ['erreur' => 'interne']);
        }
    }

    private function controler(Requete $r): void
    {
        if (!str_starts_with($r->chemin, '/api/')) {
            throw new ErreurApi(404, 'introuvable');
        }
        if ($r->entete('x-piston') !== '1') {
            throw new ErreurApi(403, 'entete_manquante');
        }
        $origine = $r->entete('origin');
        // `origine` : une adresse, ou une liste (en local : localhost et 127.0.0.1).
        if ($origine !== null && !in_array($origine, array_map('strval', (array) $this->config->get('origine')), true)) {
            throw new ErreurApi(403, 'origine_refusee');
        }
        if ($r->corps !== '' && !str_starts_with((string) $r->entete('content-type'), 'application/json')) {
            throw new ErreurApi(415, 'json_attendu');
        }
    }

    private function router(Requete $r): Reponse
    {
        return match ($r->methode . ' ' . rtrim($r->chemin, '/')) {
            'POST /api/derivation' => $this->derivation($r),
            'POST /api/comptes' => $this->creerCompte($r),
            'GET /api/exploitant' => $this->exploitant(),
            'GET /api/session' => $this->etatSession($r),
            'POST /api/session' => $this->connecter($r),
            'POST /api/session/recuperation' => $this->recuperer($r),
            'DELETE /api/session' => $this->deconnecter($r),
            'GET /api/compte' => $this->compte($r),
            'PUT /api/compte/acces' => $this->changerAcces($r),
            'PUT /api/compte/recuperation' => $this->changerRecuperation($r),
            'DELETE /api/compte' => $this->supprimerCompte($r),
            'GET /api/coffre' => $this->lireCoffre($r),
            'PUT /api/coffre' => $this->ecrireCoffre($r),
            'POST /api/relais' => $this->relayer($r),
            default => throw new ErreurApi(404, 'introuvable'),
        };
    }

    // --- Comptes et sessions -------------------------------------------------------------------

    private function derivation(Requete $r): Reponse
    {
        $this->limiteur->compter('derivation', $r->ip);
        $id = Valider::identifiant($r->json()['identifiant'] ?? null);
        return new Reponse(200, ['derivation' => json_decode($this->comptes->derivation($id), true)]);
    }

    private function creerCompte(Requete $r): Reponse
    {
        $this->limiteur->compter('creation', $r->ip);
        $d = $r->json();
        $id = $this->comptes->creer(
            Valider::identifiant($d['identifiant'] ?? null),
            Valider::derivation($d['derivation'] ?? null),
            Valider::cle($d['acces'] ?? null, 'acces'),
            Valider::cle($d['acces_recup'] ?? null, 'acces_recup'),
            Valider::enveloppe($d['cle_mdp'] ?? null, 'cle_mdp'),
            Valider::enveloppe($d['cle_recup'] ?? null, 'cle_recup'),
        );
        return $this->avecSession(new Reponse(201, ['version' => 0]), $id, false);
    }

    private function connecter(Requete $r): Reponse
    {
        $d = $r->json();
        $id = Valider::identifiant($d['identifiant'] ?? null);
        $acces = Valider::cle($d['acces'] ?? null, 'acces');
        $this->limiteur->compter('connexion-ip', $r->ip);
        $this->limiteur->compter('connexion-id', $id);
        $compte = $this->comptes->verifier($id, $acces);
        if ($compte === null) {
            throw new ErreurApi(401, 'identifiants_incorrects');
        }
        return $this->avecSession(new Reponse(200, ['cle_mdp' => $compte['cle_mdp']]), (int) $compte['id'], false);
    }

    private function recuperer(Requete $r): Reponse
    {
        $d = $r->json();
        $id = Valider::identifiant($d['identifiant'] ?? null);
        $acces = Valider::cle($d['acces_recup'] ?? null, 'acces_recup');
        $this->limiteur->compter('recuperation-ip', $r->ip);
        $this->limiteur->compter('recuperation-id', $id);
        $compte = $this->comptes->verifier($id, $acces, true);
        if ($compte === null) {
            throw new ErreurApi(401, 'identifiants_incorrects');
        }
        return $this->avecSession(new Reponse(200, ['cle_recup' => $compte['cle_recup']]), (int) $compte['id'], true);
    }

    private function deconnecter(Requete $r): Reponse
    {
        $jeton = $r->cookies[$this->nomCookie()] ?? '';
        if ($jeton !== '') {
            $this->sessions->fermer($jeton);
        }
        return (new Reponse(204))->cookie($this->nomCookie(), '', 0, (bool) $this->config->get('cookie_securise'));
    }

    /** Une session est-elle ouverte ? Répond toujours 200 : la page le demande à chaque ouverture. */
    /** Qui exploite l'installation, pour les pages Conditions et Confidentialité (aucune donnée de compte). */
    private function exploitant(): Reponse
    {
        $e = (array) $this->config->get('exploitant');
        $texte = static fn (string $k): string => mb_substr(trim((string) ($e[$k] ?? '')), 0, 200);
        return new Reponse(200, ['nom' => $texte('nom'), 'contact' => $texte('contact'), 'hebergement' => $texte('hebergement')]);
    }

    private function etatSession(Requete $r): Reponse
    {
        $s = $this->sessions->trouver($r->cookies[$this->nomCookie()] ?? '');
        $c = $s ? $this->comptes->parId($s['compte_id']) : null;
        if ($s === null || $c === null) {
            return new Reponse(200, ['ouverte' => false]);
        }
        return new Reponse(200, ['ouverte' => true, 'identifiant' => $c['identifiant'], 'recuperation' => $s['recuperation']]);
    }

    private function compte(Requete $r): Reponse
    {
        $s = $this->session($r, true);
        $c = $this->comptes->parId($s['compte_id']) ?? throw new ErreurApi(401, 'session_requise');
        return new Reponse(200, ['identifiant' => $c['identifiant'], 'recuperation' => $s['recuperation']]);
    }

    /** Nouveau mot de passe : avec l'ancien, ou depuis une session de récupération. Ferme toutes les sessions. */
    private function changerAcces(Requete $r): Reponse
    {
        $s = $this->session($r, true);
        $d = $r->json();
        if (!$s['recuperation']) {
            $this->exigerAcces($s['compte_id'], $d['acces_actuel'] ?? null);
        }
        $this->comptes->changerAcces(
            $s['compte_id'],
            Valider::derivation($d['derivation'] ?? null),
            Valider::cle($d['acces'] ?? null, 'acces'),
            Valider::enveloppe($d['cle_mdp'] ?? null, 'cle_mdp'),
        );
        $this->sessions->fermerTout($s['compte_id']);
        return $this->avecSession(new Reponse(200, ['ok' => true]), $s['compte_id'], false);
    }

    private function changerRecuperation(Requete $r): Reponse
    {
        $s = $this->session($r);
        $d = $r->json();
        $this->exigerAcces($s['compte_id'], $d['acces_actuel'] ?? null);
        $this->comptes->changerRecuperation(
            $s['compte_id'],
            Valider::cle($d['acces_recup'] ?? null, 'acces_recup'),
            Valider::enveloppe($d['cle_recup'] ?? null, 'cle_recup'),
        );
        return new Reponse(200, ['ok' => true]);
    }

    /** Droit à l'effacement : tout part, tout de suite, après confirmation par le mot de passe. */
    private function supprimerCompte(Requete $r): Reponse
    {
        $s = $this->session($r);
        $this->exigerAcces($s['compte_id'], $r->json()['acces'] ?? null);
        $this->comptes->supprimer($s['compte_id']);
        return (new Reponse(204))->cookie($this->nomCookie(), '', 0, (bool) $this->config->get('cookie_securise'));
    }

    // --- Coffre et relais ----------------------------------------------------------------------

    private function lireCoffre(Requete $r): Reponse
    {
        return new Reponse(200, $this->coffre->lire($this->session($r)['compte_id']));
    }

    private function ecrireCoffre(Requete $r): Reponse
    {
        $s = $this->session($r);
        $this->limiteur->compter('coffre', (string) $s['compte_id']);
        $d = $r->json();
        $contenu = $d['contenu'] ?? null;
        if (!is_string($contenu) || !preg_match('/^[A-Za-z0-9_-]*$/', $contenu)) {
            throw new ErreurApi(400, 'champ_invalide', ['champ' => 'contenu']);
        }
        if (strlen($contenu) > (int) $this->config->get('coffre_taille_max')) {
            throw new ErreurApi(413, 'coffre_trop_grand');
        }
        $version = $this->coffre->ecrire($s['compte_id'], Valider::entier($d['version'] ?? null, 'version'), $contenu);
        return new Reponse(200, ['version' => $version]);
    }

    private function relayer(Requete $r): Reponse
    {
        $s = $this->session($r);
        $this->limiteur->compter('relais', (string) $s['compte_id']);
        $d = $r->json();
        $url = $d['url'] ?? null;
        $json = $d['json'] ?? null;
        if (!is_string($url) || strlen($url) > 2048 || ($json !== null && !is_array($json))) {
            throw new ErreurApi(400, 'champ_invalide', ['champ' => 'url']);
        }
        return new Reponse(200, $this->relais->executer((string) ($d['methode'] ?? 'GET'), $url, $json));
    }

    // --- Outils --------------------------------------------------------------------------------

    /** @return array{compte_id: int, recuperation: bool} */
    private function session(Requete $r, bool $recuperationPermise = false): array
    {
        $s = $this->sessions->trouver($r->cookies[$this->nomCookie()] ?? '');
        if ($s === null) {
            throw new ErreurApi(401, 'session_requise');
        }
        if ($s['recuperation'] && !$recuperationPermise) {
            throw new ErreurApi(403, 'nouveau_mot_de_passe_requis');
        }
        return $s;
    }

    private function exigerAcces(int $compteId, mixed $acces): void
    {
        $this->limiteur->compter('confirmation', (string) $compteId);
        if (!$this->comptes->verifierParId($compteId, Valider::cle($acces, 'acces_actuel'))) {
            throw new ErreurApi(401, 'identifiants_incorrects');
        }
    }

    private function avecSession(Reponse $rep, int $compteId, bool $recuperation): Reponse
    {
        $jeton = $this->sessions->ouvrir($compteId, $recuperation);
        $duree = (int) $this->config->get($recuperation ? 'session_recuperation_duree' : 'session_duree');
        return $rep->cookie($this->nomCookie(), $jeton, $duree, (bool) $this->config->get('cookie_securise'));
    }

    public function nomCookie(): string
    {
        return $this->config->get('cookie_securise') ? '__Host-piston' : 'piston_session';
    }
}
