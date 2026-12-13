<?php
// Avant une mise en ligne : copie la feuille du design system Nexus, ses polices et champs.js depuis l'application
// de bureau (src/jobsearch/web/static, la seule source de vérité) vers public/nexus/.
//   php plateformes/web/outils/preparer.php
// En local, Docker monte ce dossier directement (docker-compose.yml) : rien à copier.

declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    exit(1);
}
$source = dirname(__DIR__, 3) . '/src/jobsearch/web/static';
$cible = dirname(__DIR__) . '/public/nexus';
if (!is_file($source . '/style.css')) {
    fwrite(STDERR, "Introuvable : $source/style.css\n");
    exit(1);
}
@mkdir($cible . '/polices', 0755, true);
$fichiers = ['style.css', 'champs.js'];
foreach (glob($source . '/polices/*') ?: [] as $f) {
    $fichiers[] = 'polices/' . basename($f);
}
foreach ($fichiers as $f) {
    copy($source . '/' . $f, $cible . '/' . $f) || exit(1);
}
printf("%d fichiers copiés dans public/nexus/\n", count($fichiers));
