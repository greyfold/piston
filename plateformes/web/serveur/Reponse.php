<?php

declare(strict_types=1);

namespace Piston;

/** Une réponse JSON, avec ses cookies ; `envoyer()` la rend au navigateur. */
final class Reponse
{
    /** @var list<string> */
    public array $cookies = [];

    /** @param array<string, mixed>|null $corps */
    public function __construct(public int $statut = 200, public ?array $corps = null)
    {
    }

    public function cookie(string $nom, string $valeur, int $duree, bool $securise): self
    {
        $this->cookies[] = sprintf(
            '%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s',
            $nom,
            $valeur,
            $duree,
            $securise ? '; Secure' : '',
        );
        return $this;
    }

    public function envoyer(): void
    {
        http_response_code($this->statut);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        header('X-Content-Type-Options: nosniff');
        foreach ($this->cookies as $c) {
            header('Set-Cookie: ' . $c, false);
        }
        if ($this->corps !== null) {
            echo json_encode($this->corps, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
        }
    }
}
