# Construit Piston pour Windows : l'installateur dist\windows\Piston-<version>-installation.exe.
#   plateformes\windows\construire.ps1              construit (non signé)
#   plateformes\windows\construire.ps1 -Publier     construit une version à distribuer : signée (Authenticode, si
#                                                   PISTON_SIGNATURE est réglé), avec son flux de mises à jour
#                                                   (latest.json, signé par la clé de publication)
#
# Comme l'application Mac (plateformes/macos/construire.sh), elle est autoportante : son Python (celui de
# python.org, signé par la Python Software Foundation), les dépendances aux versions et sommes de uv.lock, et le
# code (src, config, pyproject.toml) sont dans ses ressources, trouvés par un .pth relatif. La machine virtuelle
# est une distribution WSL2 créée au premier lancement (src/jobsearch/vm/wsl.py) : rien d'autre à installer.
#
# Il faut : uv, Rust (stable, MSVC), Node.js (pour l'outil de Tauri), CMake et LLVM (pour whisper.cpp, la
# dictée). Les runners Windows de GitHub les ont (.github/workflows/windows.yml).
#
# Variables, toutes facultatives :
#   PISTON_CLE_MAJ                 clé publique des mises à jour (minisign) : sans elle, pas de mises à jour
#   TAURI_SIGNING_PRIVATE_KEY      clé privée correspondante (et _PASSWORD) : signe l'installateur pour le flux
#   PISTON_SIGNATURE               commande de signature Authenticode (%1 = fichier), p. ex. Azure Trusted Signing
#   PISTON_SANS_DICTEE=1           construit sans la dictée (pas de CMake ni de LLVM)
param([switch]$Publier)
$ErrorActionPreference = "Stop"
$Racine = (Resolve-Path "$PSScriptRoot\..\..").Path
$App = Join-Path $PSScriptRoot "app"
$Res = Join-Path $App "ressources"
$Sortie = Join-Path $Racine "dist\windows"
$AdresseMaj = "https://greyfold.ch/downloads/piston/windows"

function Lire($motif) {
  $m = Select-String -Path (Join-Path $Racine "pyproject.toml") -Pattern $motif | Select-Object -First 1
  if (-not $m) { throw "pyproject.toml : $motif introuvable" }
  return $m.Matches[0].Groups[1].Value
}
$Version = Lire '^version\s*=\s*"([^"]+)"'
$VersionPy = Lire 'requires-python\s*=\s*">=\s*([0-9]+\.[0-9]+)'
Write-Host "Piston $Version pour Windows (Python $VersionPy)"

if ($Publier) {
  if (-not $env:PISTON_CLE_MAJ) { throw "PISTON_CLE_MAJ manquante : une version publiée doit pouvoir se mettre à jour." }
  if (-not $env:TAURI_SIGNING_PRIVATE_KEY) { throw "TAURI_SIGNING_PRIVATE_KEY manquante : le flux de mises à jour ne serait pas signé." }
  if (-not $env:PISTON_SIGNATURE) { Write-Warning "PISTON_SIGNATURE absente : l'installateur ne sera pas signé (SmartScreen avertira)." }
}

# 0. Les ressources repartent de zéro.
if (Test-Path $Res) { Remove-Item -Recurse -Force $Res }
New-Item -ItemType Directory -Force (Join-Path $Res "racine") | Out-Null

# 1. Python autonome : le paquet NuGet de python.org, à la version et aux sommes épinglées ici. Ses programmes,
#    ses DLL et ses modules sont signés par la Python Software Foundation, que l'antivirus de Windows connaît ;
#    le Python de python-build-standalone (jusqu'à la 0.7.3) ne l'est pas, et Defender le soupçonnait. Le paquet
#    est relocalisable et n'a pas de fichier ._pth : site-packages et le .pth de l'étape 3 marchent comme avant.
#    Pour changer de version : la somme SHA-256 de
#    https://api.nuget.org/v3-flatcontainer/<paquet>/<version>/<paquet>.<version>.nupkg, pour les deux paquets.
$PythonOrg = @{
  Version = "3.14.11"
  X64 = @{ Paquet = "python"; Sha256 = "8a4fa1ea5416120d30b6488ac4757cd0ccca3f132e3b7da22d696ccad30090ae" }
  Arm64 = @{ Paquet = "pythonarm64"; Sha256 = "489926ee800e40f04a1f1193c781747cc6d19e226a97c7ad41f1fd1d247676f4" }
}
if (-not $PythonOrg.Version.StartsWith("$VersionPy.")) {
  throw "Python $($PythonOrg.Version) épinglé dans construire.ps1, mais pyproject.toml demande $VersionPy"
}
$Arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
$PyPaquet = $PythonOrg[$Arch]
if (-not $PyPaquet) { throw "Pas de Python de python.org prévu pour l'architecture $Arch" }
$nom = "$($PyPaquet.Paquet).$($PythonOrg.Version)"
$nupkg = Join-Path $env:TEMP "$nom.zip"                    # un .nupkg est une archive zip
Invoke-WebRequest -UseBasicParsing -OutFile $nupkg `
  -Uri "https://api.nuget.org/v3-flatcontainer/$($PyPaquet.Paquet)/$($PythonOrg.Version)/$nom.nupkg"
$somme = (Get-FileHash -Algorithm SHA256 $nupkg).Hash.ToLower()
if ($somme -ne $PyPaquet.Sha256) { throw "Python de python.org ($nom) : somme inattendue $somme" }
$PyExtrait = Join-Path $env:TEMP "piston-$nom"
if (Test-Path $PyExtrait) { Remove-Item -Recurse -Force $PyExtrait }
Expand-Archive -Path $nupkg -DestinationPath $PyExtrait
Copy-Item -Recurse (Join-Path $PyExtrait "tools") (Join-Path $Res "python")
foreach ($f in "python.exe", "pythonw.exe", "python3.dll", "python$($VersionPy.Replace('.', '')).dll") {
  $s = Get-AuthenticodeSignature (Join-Path $Res "python\$f")
  if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
    throw "$f : la signature de la Python Software Foundation manque ($($s.Status))"
  }
}
$Py = Join-Path $Res "python\python.exe"
$Site = (& $Py -c "import sysconfig; print(sysconfig.get_path('purelib'))").Trim()

# 2. Le code, tel que la machine virtuelle le copie.
Copy-Item (Join-Path $Racine "pyproject.toml"), (Join-Path $Racine "uv.lock") (Join-Path $Res "racine")
foreach ($d in "src", "config") {
  robocopy (Join-Path $Racine $d) (Join-Path $Res "racine\$d") /E /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "copie de $d impossible" }
}
$global:LASTEXITCODE = 0

# 3. Les dépendances, aux versions et aux sommes du verrou ; le code par un .pth relatif
#    (python\Lib\site-packages → ..\..\..\racine\src) : l'application peut être déplacée.
$Deps = Join-Path $env:TEMP "piston-dependances.txt"
uv export --project $Racine --frozen --no-dev --no-emit-project -q -o $Deps
uv pip install --python $Py --no-config --require-hashes -q -r $Deps
Set-Content -Path (Join-Path $Site "jobsearch.pth") -Value "..\..\..\racine\src" -Encoding ascii
& $Py -c "import jobsearch.cli, jobsearch.web.app, jobsearch.hote, winrt.windows.ui.notifications, winrt.windows.data.xml.dom; assert jobsearch.hote.SYSTEME == 'windows'"
if ($LASTEXITCODE -ne 0) { throw "Le code embarqué ne se charge pas." }
& $Py -m compileall -q (Join-Path $Res "racine\src") $Site | Out-Null
# Ce qui ne sert qu'à construire ou à installer des modules : pip (uv l'a remplacé), les en-têtes et les .lib.
Remove-Item -Recurse -Force (Join-Path $Site "pip"), (Join-Path $Site "pip-*.dist-info"), `
  (Join-Path $Res "python\include"), (Join-Path $Res "python\libs") -ErrorAction SilentlyContinue

# 4. Les icônes, tirées de l'icône maîtresse commune (ressources\icone.png).
Push-Location $App
npx --yes @tauri-apps/cli@2 icon (Join-Path $Racine "ressources\icone.png") -o icons | Out-Null

# 5. L'enveloppe et l'installateur (NSIS, par utilisateur, sans droits d'administrateur).
$config = @{ version = $Version; bundle = @{ createUpdaterArtifacts = [bool]$env:TAURI_SIGNING_PRIVATE_KEY } }
if ($env:PISTON_SIGNATURE) { $config.bundle.windows = @{ signCommand = $env:PISTON_SIGNATURE } }
# La section plugins > updater : la même clé publique et le même flux que l'application (majs.rs). Elle est
# exigée par createUpdaterArtifacts (sinon « plugins > updater doesn't exist »), et dès que PISTON_CLE_MAJ est
# fournie, même sans clé privée (construction de la CI) : majs.rs enregistre alors le greffon, qui panique au
# démarrage s'il ne trouve pas sa configuration.
if ($env:TAURI_SIGNING_PRIVATE_KEY -or $env:PISTON_CLE_MAJ) {
  $config.plugins = @{ updater = @{ pubkey = $env:PISTON_CLE_MAJ; endpoints = @("$AdresseMaj/latest.json") } }
}
$fichierConfig = Join-Path $env:TEMP "piston-tauri.json"
$config | ConvertTo-Json -Depth 5 | Set-Content -Path $fichierConfig -Encoding utf8
$options = @("build", "--bundles", "nsis", "--config", $fichierConfig)
if ($env:PISTON_SANS_DICTEE) { $options += @("--", "--no-default-features") }
npx --yes @tauri-apps/cli@2 @options
if ($LASTEXITCODE -ne 0) { throw "construction de l'enveloppe en échec" }
Pop-Location

# 6. Dans dist\windows : l'installateur, et pour une publication, latest.json (le flux des mises à jour).
New-Item -ItemType Directory -Force $Sortie | Out-Null
$nsis = Get-ChildItem (Join-Path $App "target\release\bundle\nsis") -Filter "*.exe" | Select-Object -First 1
$installateur = Join-Path $Sortie "Piston-$Version-installation.exe"
Copy-Item $nsis.FullName $installateur -Force
Write-Host "Installateur : $installateur"
# Vérifiable par le testeur : la somme SHA-256 publiée à côté, et la signature Authenticode contrôlée ici même.
# Avec PISTON_SIGNATURE, une signature absente ou invalide arrête la publication : sinon Edge et SmartScreen
# bloqueraient un installateur qu'on croyait signé, et on demanderait au testeur de passer outre.
$somme = (Get-FileHash -Algorithm SHA256 $installateur).Hash.ToLower()
Set-Content -Path "$installateur.sha256" -Value "$somme  Piston-$Version-installation.exe" -Encoding ascii
Write-Host "SHA-256 : $somme"
$signature = Get-AuthenticodeSignature $installateur
Write-Host "Authenticode : $($signature.Status)$(if ($signature.SignerCertificate) { ' (' + $signature.SignerCertificate.Subject + ')' })"
if ($env:PISTON_SIGNATURE -and $signature.Status -ne 'Valid') {
  throw "Installateur mal signé ($($signature.Status)) : $($signature.StatusMessage)"
}
$sig = "$($nsis.FullName).sig"
if (Test-Path $sig) {
  Copy-Item $sig "$installateur.sig" -Force
  $notes = ""
  $chg = Get-Content (Join-Path $Racine "CHANGELOG.md") -Encoding utf8
  $dedans = $false
  foreach ($l in $chg) {
    if ($l -match '^## ') { if ($dedans) { break }; if ($l.StartsWith("## $Version ")) { $dedans = $true; continue } }
    if ($dedans) { $notes += "$l`n" }
  }
  $flux = @{
    version = $Version
    notes = $notes.Trim()
    pub_date = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    platforms = @{ "windows-x86_64" = @{ signature = (Get-Content $sig -Raw).Trim(); url = "$AdresseMaj/Piston-$Version-installation.exe" } }
  }
  $flux | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $Sortie "latest.json") -Encoding utf8
  Write-Host "Flux des mises à jour : $(Join-Path $Sortie 'latest.json') (à déposer en dernier dans $AdresseMaj/)"
}
