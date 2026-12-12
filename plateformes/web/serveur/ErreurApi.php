<?php

declare(strict_types=1);

namespace Piston;

/** Une erreur rendue telle quelle au navigateur : un statut HTTP et un code stable. */
final class ErreurApi extends \RuntimeException
{
    /** @param array<string, mixed> $details */
    public function __construct(
        public readonly int $statut,
        public readonly string $cle,
        public readonly array $details = [],
    ) {
        parent::__construct($cle);
    }
}
