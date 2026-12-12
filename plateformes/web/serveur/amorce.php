<?php
// Charge les classes `Piston\…` depuis ce dossier. Aucune dépendance extérieure (pas de Composer) :
// le serveur se dépose tel quel sur un hébergement PHP mutualisé.

declare(strict_types=1);

spl_autoload_register(static function (string $classe): void {
    if (!str_starts_with($classe, 'Piston\\')) {
        return;
    }
    $fichier = __DIR__ . '/' . str_replace('\\', '/', substr($classe, 7)) . '.php';
    if (is_file($fichier)) {
        require $fichier;
    }
});
