<?php
// Lance les tests du serveur : php plateformes/web/tests/lancer.php
// Chaque fichier *Test.php rend un tableau « nom du test » => fonction.

declare(strict_types=1);

require __DIR__ . '/outils.php';

$reussis = 0;
$echecs = [];
foreach (glob(__DIR__ . '/*Test.php') ?: [] as $fichier) {
    foreach (tests_fichier($fichier) as $nom => $test) {
        $libelle = basename($fichier, '.php') . ' › ' . $nom;
        try {
            $test();
            $reussis++;
            echo '.';
        } catch (\Throwable $e) {
            $echecs[] = sprintf("✗ %s\n  %s: %s (%s:%d)", $libelle, $e::class, $e->getMessage(), basename($e->getFile()), $e->getLine());
            echo 'F';
        }
    }
}
echo "\n\n" . implode("\n\n", $echecs) . ($echecs ? "\n\n" : '');
printf("%d réussi(s), %d échec(s)\n", $reussis, count($echecs));
exit($echecs ? 1 : 0);
