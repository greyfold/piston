# Construit Piston pour Windows : l'installateur dist\windows\Piston-<version>-installation.exe.
#   plateformes\windows\construire.ps1              construit (non signé)
#   plateformes\windows\construire.ps1 -Publier     construit une version à distribuer : signée (Authenticode, si
#                                                   PISTON_SIGNATURE est réglé), avec son flux de mises à jour
#                                                   (latest.json, signé par la clé de publication)
#   plateformes\windows\construire.ps1 -Store      construit le paquet du Microsoft Store :
#                                                   dist\windows\Piston-<version>.msix, que le Store signe
#                                                   (store\AppxManifest.xml) ; ses mises à jour passent par le
#                                                   Store, l'application n'en cherche pas elle-même
#                                                   (Piston-<version>-<arch>.msix : un paquet par architecture,
#                                                   x64 ou arm64, celle de la machine qui construit)
#   ... -Store -SignerPourEssai                     en plus, Piston-<version>-<arch>-essai.msix, signé par un
#                                                   certificat d'essai créé pour l'occasion (Piston-essai.cer
#                                                   à côté) : pour l'installer hors du Store, sur un PC de test
#                                                   ou dans la CI
#
# Comme l'application Mac (plateformes/macos/construire.sh), elle est autoportante : son Python (celui de
# python.org, signé par la Python Software Foundation), les dépendances aux versions et sommes de uv.lock, et le
# code (src, config, pyproject.toml) sont dans ses ressources, trouvés par un .pth relatif. La machine virtuelle
# est une distribution WSL2 créée au premier lancement (src/jobsearch/vm/wsl.py) : rien d'autre à installer.
#
# Il faut : uv, Rust (stable, MSVC), Node.js (pour l'outil de Tauri), CMake et LLVM (pour whisper.cpp, la
# dictée ; sur ARM64, clang-cl de LLVM et Ninja, du composant CMake de Visual Studio). Les runners Windows de GitHub les ont
# (.github/workflows/windows.yml).
#
# Aucun programme livré ne dépend du « Microsoft Visual C++ Redistributable », absent d'un Windows neuf :
# piston.exe lie le runtime en statique (app/.cargo/config.toml) et le Python de python.org livre son
# vcruntime140.dll ; verifier_runtime.py le contrôle à la fin, et la construction échoue sinon.
#
# Variables, toutes facultatives :
#   PISTON_CLE_MAJ                 clé publique des mises à jour (minisign) : sans elle, pas de mises à jour
#   TAURI_SIGNING_PRIVATE_KEY      clé privée correspondante (et _PASSWORD) : signe l'installateur pour le flux
#   PISTON_SIGNATURE               commande de signature Authenticode (%1 = fichier), p. ex. Azure Trusted Signing
#   PISTON_SANS_DICTEE=1           construit sans la dictée (pas de CMake ni de LLVM)
#   PISTON_STORE_NOM, PISTON_STORE_EDITEUR, PISTON_STORE_EDITEUR_AFFICHE
#                                  une autre identité pour le paquet du Store que celle de Piston (ci-dessous)
param([switch]$Publier, [switch]$Store, [switch]$SignerPourEssai)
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

if ($Publier -and $Store) { throw "-Publier et -Store : l'un ou l'autre (le Store signe et distribue son paquet)." }
if ($SignerPourEssai -and -not $Store) { throw "-SignerPourEssai ne sert qu'avec -Store." }
if ($Store) {
  # Les mises à jour d'une application du Store passent par le Store : sans clé, l'enveloppe n'en cherche
  # pas (app/src/majs.rs) et son menu ne les propose pas.
  $env:PISTON_CLE_MAJ = $null
  $env:TAURI_SIGNING_PRIVATE_KEY = $null
  $env:PISTON_SIGNATURE = $null
}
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
# Ce qui ne sert qu'à construire ou à installer des modules : pip (uv l'a remplacé), les en-têtes et les .lib ;
# et les sources du modèle Word de python-docx (default-docx-template, d'où vient default.docx, seul lu) : son
# [Content_Types].xml est un nom interdit dans un paquet MSIX.
Remove-Item -Recurse -Force (Join-Path $Site "pip"), (Join-Path $Site "pip-*.dist-info"), `
  (Join-Path $Site "docx\templates\default-docx-template"), `
  (Join-Path $Res "python\include"), (Join-Path $Res "python\libs") -ErrorAction SilentlyContinue
# Les parties de pywin32 que Piston n'utilise pas (il ne se sert que de win32com.client, pour Outlook) et qui
# demandent un runtime absent d'un Windows neuf : l'éditeur Pythonwin et win32ui (MFC, mfc140u.dll), MAPI
# (MSVCP140.dll).
Remove-Item -Recurse -Force (Join-Path $Site "pythonwin"), (Join-Path $Site "win32comext\mapi") -ErrorAction SilentlyContinue
& $Py -c "import win32com.client, pythoncom"
if ($LASTEXITCODE -ne 0) { throw "pywin32 ne se charge plus sans Pythonwin ni MAPI." }
# Les lanceurs .exe des commandes des modules (python\Scripts) et ceux de venv : Piston lance tout par
# `python -m`, et ces petits programmes non signés, qui lancent un processus, sont ce que l'antivirus et le kit de
# certification du Store relèvent.
Get-ChildItem (Join-Path $Res "python\Scripts") -Filter *.exe -ErrorAction SilentlyContinue | Remove-Item -Force
Remove-Item -Force (Join-Path $Res "python\Lib\venv\scripts\nt\*.exe") -ErrorAction SilentlyContinue

# 4. Les icônes, tirées de l'icône maîtresse commune (ressources\icone.png).
Push-Location $App
npx --yes @tauri-apps/cli@2 icon (Join-Path $Racine "ressources\icone.png") -o icons | Out-Null

# 5. L'enveloppe et l'installateur (NSIS, par utilisateur, sans droits d'administrateur).
#    Sur ARM64, whisper.cpp (ggml) refuse le compilateur de Microsoft (« MSVC is not supported for ARM, use
#    clang »). Le crate cmake impose au générateur Visual Studio la chaîne de Microsoft (-Thost=x64), qui
#    contredit ClangCL : whisper.cpp est donc construit avec Ninja et clang-cl (LLVM), dans l'environnement de
#    développement ARM64 de Visual Studio (en-têtes, bibliothèques, Ninja), avec le même runtime statique (/MT).
#    Les variables suffixées par la cible ne valent que pour aarch64-pc-windows-msvc.
#    Sur ARM64, la dictée n'est pas encore construite : whisper.cpp s'y compile (Ninja et clang-cl, ci-dessous),
#    mais les liaisons Rust que bindgen en tire ont une disposition fausse (whisper_full_params), et celles que
#    livre whisper-rs-sys décrivent la glibc de Linux. L'application ARM64 sort donc sans dictée, et l'enveloppe
#    n'en montre pas le bouton. PISTON_DICTEE_ARM64=1 reprend l'essai.
if ($Arch -eq "Arm64" -and -not $env:PISTON_DICTEE_ARM64 -and -not $env:PISTON_SANS_DICTEE) {
  Write-Warning "ARM64 : construction sans la dictée (PISTON_DICTEE_ARM64=1 pour l'essayer)."
  $env:PISTON_SANS_DICTEE = "1"
}
#    whisper.cpp vise tous les PC, pas le processeur de la machine qui construit (app/ggml-portable.cmake :
#    sans lui, ggml s'optimisait pour le runner et pouvait planter ailleurs, à la première dictée).
if (-not $env:PISTON_SANS_DICTEE) {
  $env:CMAKE_PROJECT_INCLUDE = (Join-Path $App "ggml-portable.cmake").Replace('\', '/')
}
if ($Arch -eq "Arm64" -and -not $env:PISTON_SANS_DICTEE) {
  $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
  $vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.ARM64 -property installationPath
  if (-not $vs) { throw "Visual Studio avec les outils C++ ARM64 introuvable (Microsoft.VisualStudio.Component.VC.Tools.ARM64)." }
  Import-Module (Join-Path $vs "Common7\Tools\Microsoft.VisualStudio.DevShell.dll")
  Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments "-arch=arm64 -host_arch=arm64" | Out-Null
  $clang = (Get-Command clang-cl -ErrorAction SilentlyContinue | Select-Object -First 1).Source
  if (-not $clang) { $clang = Join-Path $env:ProgramFiles "LLVM\bin\clang-cl.exe" }
  if (-not (Test-Path $clang)) { throw "clang-cl introuvable : installer LLVM (winget install LLVM.LLVM)." }
  if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) { throw "Ninja introuvable dans l'environnement de Visual Studio (composant CMake)." }
  $env:CMAKE_GENERATOR_aarch64_pc_windows_msvc = "Ninja"
  $env:CC_aarch64_pc_windows_msvc = $clang
  $env:CXX_aarch64_pc_windows_msvc = $clang
  # Avec Ninja, le crate cmake remplace les drapeaux C++ par ceux du crate cc, sans les exceptions C++ que le
  # générateur Visual Studio activait de lui-même (gguf.cpp : « cannot use 'try' with exceptions disabled »).
  $env:CXXFLAGS_aarch64_pc_windows_msvc = "/EHsc"
  Write-Host "whisper.cpp pour ARM64 : Ninja et $clang"
}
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
$options = if ($Store) { @("build", "--no-bundle", "--config", $fichierConfig) } else { @("build", "--bundles", "nsis", "--config", $fichierConfig) }
if ($env:PISTON_SANS_DICTEE) { $options += @("--", "--no-default-features") }
npx --yes @tauri-apps/cli@2 @options
if ($LASTEXITCODE -ne 0) { throw "construction de l'enveloppe en échec" }
Pop-Location
$Programme = Join-Path $App "target\release\piston.exe"
$Verifier = Join-Path $PSScriptRoot "verifier_runtime.py"

New-Item -ItemType Directory -Force $Sortie | Out-Null
if ($Store) {
  # 6 bis. Le paquet du Store : le programme, ses ressources à côté de lui (où l'enveloppe les cherche,
  #        app/src/chemins.rs), les icônes et le manifeste, assemblés par MakeAppx (SDK de Windows).
  $VersionPaquet = ([regex]::Match($Version, '^\d+\.\d+\.\d+')).Value + ".0"   # le Store exige X.Y.Z.0
  #        L'identité du produit « Piston Emploi » (Partner Center › Identité du produit, Store ID 9PH0G8W0TB5W) :
  #        publique, elle figure dans chaque paquet.
  $Identite = @{
    "{NOM}" = if ($env:PISTON_STORE_NOM) { $env:PISTON_STORE_NOM } else { "Greyfold.PistonEmploi" }
    "{EDITEUR}" = if ($env:PISTON_STORE_EDITEUR) { $env:PISTON_STORE_EDITEUR } else { "CN=21997282-03BF-4299-9AA6-8978AFED1CD0" }
    "{EDITEUR_AFFICHE}" = if ($env:PISTON_STORE_EDITEUR_AFFICHE) { $env:PISTON_STORE_EDITEUR_AFFICHE } else { "Greyfold" }
    "{VERSION}" = $VersionPaquet
    "{ARCH}" = $Arch.ToLower()
  }
  $Disposition = Join-Path $env:TEMP "piston-msix"
  if (Test-Path $Disposition) { Remove-Item -Recurse -Force $Disposition }
  New-Item -ItemType Directory -Force (Join-Path $Disposition "Assets") | Out-Null
  Copy-Item $Programme $Disposition
  Copy-Item -Recurse (Join-Path $Res "python"), (Join-Path $Res "racine") $Disposition
  foreach ($icone in "StoreLogo.png", "Square44x44Logo.png", "Square150x150Logo.png") {
    Copy-Item (Join-Path $App "icons\$icone") (Join-Path $Disposition "Assets")
  }
  $manifeste = Get-Content (Join-Path $PSScriptRoot "store\AppxManifest.xml") -Raw -Encoding utf8
  foreach ($cle in $Identite.Keys) { $manifeste = $manifeste.Replace($cle, [System.Security.SecurityElement]::Escape($Identite[$cle])) }
  if ($manifeste -match '\{[A-Z_]+\}') { throw "AppxManifest.xml : $($Matches[0]) n'est pas rempli" }
  Set-Content -Path (Join-Path $Disposition "AppxManifest.xml") -Value $manifeste -Encoding utf8

  # Les noms qu'un paquet MSIX refuse (MakeAppx : 0x8007007b) : crochets et autres caractères réservés,
  # noms de périphérique (CON, NUL…), point ou espace final.
  $interdits = Get-ChildItem -Recurse $Disposition | Where-Object {
    $_.Name -match '[\[\]#%{}^`<>|"?]' -or $_.Name -match '^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$' -or $_.Name -match '[. ]$'
  }
  if ($interdits) { $interdits.FullName | Write-Host; throw "Des noms de fichiers sont refusés dans un paquet MSIX (ci-dessus)." }

  # Le runtime Visual C++ : chaque programme du paquet, tel qu'il sera installé.
  & $Py -I -X utf8 $Verifier $Disposition --manifeste (Join-Path $Disposition "AppxManifest.xml")
  if ($LASTEXITCODE -ne 0) { throw "Le paquet dépend d'un runtime Visual C++ absent d'un Windows neuf (ci-dessus)." }

  $Kits = Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"
  $outils = Get-ChildItem $Kits -Directory | Where-Object { $_.Name -match '^\d+\.\d+\.\d+\.\d+$' } |
    Sort-Object { [version]$_.Name } -Descending | ForEach-Object { Join-Path $_.FullName "x64" } |
    Where-Object { Test-Path (Join-Path $_ "makeappx.exe") } | Select-Object -First 1
  if (-not $outils) { throw "MakeAppx introuvable : il faut le SDK de Windows (Windows Kits\10)." }
  $msix = Join-Path $Sortie "Piston-$Version-$($Identite['{ARCH}']).msix"
  $journal = & (Join-Path $outils "makeappx.exe") pack /o /h SHA256 /d $Disposition /p $msix 2>&1
  if ($LASTEXITCODE -ne 0) { $journal | Select-Object -Last 40 | Write-Host; throw "MakeAppx : le paquet ne se construit pas" }
  if ($SignerPourEssai) {
    # Un certificat d'essai au nom de l'éditeur du manifeste : Windows n'installe un paquet que signé par lui.
    $cert = New-SelfSignedCertificate -Type Custom -Subject $Identite["{EDITEUR}"] -KeyUsage DigitalSignature `
      -FriendlyName "Piston (essai)" -CertStoreLocation "Cert:\CurrentUser\My" `
      -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
    $pfx = Join-Path $env:TEMP "piston-essai.pfx"
    $mdp = [guid]::NewGuid().ToString()
    Export-PfxCertificate -Cert $cert -FilePath $pfx -Password (ConvertTo-SecureString $mdp -AsPlainText -Force) | Out-Null
    Export-Certificate -Cert $cert -FilePath (Join-Path $Sortie "Piston-essai.cer") | Out-Null
    # Le paquet pour Partner Center reste tel quel (le Store le signe) ; la copie d'essai est signée.
    $essai = Join-Path $Sortie "Piston-$Version-$($Identite['{ARCH}'])-essai.msix"
    Copy-Item $msix $essai -Force
    & (Join-Path $outils "signtool.exe") sign /q /fd SHA256 /f $pfx /p $mdp $essai
    if ($LASTEXITCODE -ne 0) { throw "signature d'essai en échec" }
    Remove-Item $pfx -Force
    Remove-Item "Cert:\CurrentUser\My\$($cert.Thumbprint)" -Force
  }
  Write-Host "Paquet du Store : $msix ($($Identite['{NOM}']) $VersionPaquet, $($Identite['{ARCH}']))"
  return
}

# 6. Le runtime Visual C++ : le programme et les ressources que l'installateur pose.
& $Py -I -X utf8 $Verifier $Programme $Res
if ($LASTEXITCODE -ne 0) { throw "L'application dépend d'un runtime Visual C++ absent d'un Windows neuf (ci-dessus)." }

# 7. Dans dist\windows : l'installateur, et pour une publication, latest.json (le flux des mises à jour).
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
