<?php

declare(strict_types=1);

namespace Piston;

/** Ce que le navigateur envoie, vérifié avant tout usage. */
final class Valider
{
    public static function b64url(string $octets): string
    {
        return rtrim(strtr(base64_encode($octets), '+/', '-_'), '=');
    }

    /** Pseudonyme : 3 à 64 caractères, minuscules, chiffres, « . », « _ », « - ». */
    public static function identifiant(mixed $v): string
    {
        $v = is_string($v) ? strtolower(trim($v)) : '';
        if (!preg_match('/^[a-z0-9][a-z0-9._-]{2,63}$/', $v)) {
            throw new ErreurApi(400, 'identifiant_invalide');
        }
        return $v;
    }

    /** Une clé dérivée de 32 octets, en base64url sans remplissage. */
    public static function cle(mixed $v, string $champ): string
    {
        if (!is_string($v) || !preg_match('/^[A-Za-z0-9_-]{43}$/', $v)) {
            throw new ErreurApi(400, 'champ_invalide', ['champ' => $champ]);
        }
        return $v;
    }

    /** Une clé chiffrée (nonce + texte chiffré + étiquette), opaque pour le serveur. */
    public static function enveloppe(mixed $v, string $champ): string
    {
        if (!is_string($v) || !preg_match('/^[A-Za-z0-9_-]{40,255}$/', $v)) {
            throw new ErreurApi(400, 'champ_invalide', ['champ' => $champ]);
        }
        return $v;
    }

    /** Les paramètres de dérivation : un objet JSON court avec au moins `algo` et `sel`. */
    public static function derivation(mixed $v): string
    {
        $d = is_array($v) ? $v : null;
        if ($d === null || array_is_list($d) || !is_string($d['algo'] ?? null) || !is_string($d['sel'] ?? null)
            || !preg_match('/^[A-Za-z0-9_-]{22,64}$/', $d['sel'])) {
            throw new ErreurApi(400, 'champ_invalide', ['champ' => 'derivation']);
        }
        $json = (string) json_encode($d, JSON_UNESCAPED_SLASHES);
        if (strlen($json) > 512) {
            throw new ErreurApi(400, 'champ_invalide', ['champ' => 'derivation']);
        }
        return $json;
    }

    public static function entier(mixed $v, string $champ): int
    {
        if (!is_int($v) || $v < 0) {
            throw new ErreurApi(400, 'champ_invalide', ['champ' => $champ]);
        }
        return $v;
    }
}
