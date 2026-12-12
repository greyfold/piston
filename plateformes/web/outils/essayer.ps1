# Essai de bout en bout de l'API de Piston web, contre un serveur qui tourne (Docker ou hébergement).
#   powershell -File plateformes/web/outils/essayer.ps1
#   powershell -File plateformes/web/outils/essayer.ps1 -Adresse https://piston.exemple.ch
# Crée un compte jetable, l'éprouve, puis l'efface. Les clés sont aléatoires (pas de vrai chiffrement :
# c'est le rôle du navigateur, étape 2) ; le serveur ne fait pas la différence, c'est voulu.

param(
    [string]$Adresse = 'http://localhost:8790',
    [switch]$SansRelais
)

$ErrorActionPreference = 'Stop'
$script:Session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$script:Echecs = 0

function Get-Cle([int]$Octets) {
    $o = New-Object byte[] $Octets
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($o)
    [Convert]::ToBase64String($o).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Invoke-Api([string]$Methode, [string]$Chemin, $Corps = $null, [hashtable]$Entetes = @{ 'X-Piston' = '1' }) {
    $script:Session.Headers.Clear()   # la session de PowerShell garderait sinon les en-têtes de l'appel précédent
    $p = @{ Uri = "$Adresse/api$Chemin"; Method = $Methode; Headers = $Entetes; WebSession = $script:Session; UseBasicParsing = $true }
    if ($null -ne $Corps) {
        $p.Body = [Text.Encoding]::UTF8.GetBytes(($Corps | ConvertTo-Json -Depth 8 -Compress))
        $p.ContentType = 'application/json'
    }
    try {
        $r = Invoke-WebRequest @p
        $json = $null
        if ($r.Content) { $json = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray()) | ConvertFrom-Json }
        return [pscustomobject]@{ Statut = [int]$r.StatusCode; Json = $json }
    } catch {
        $rep = $_.Exception.Response
        if ($null -eq $rep) { throw "Serveur injoignable ($Adresse) : $($_.Exception.Message)" }
        return [pscustomobject]@{ Statut = [int]$rep.StatusCode; Json = $null }
    }
}

function Test-Etape([string]$Nom, [bool]$Ok, [string]$Detail = '') {
    if ($Ok) { Write-Host "  [ok] $Nom" -ForegroundColor Green }
    else { Write-Host "  [ÉCHEC] $Nom $Detail" -ForegroundColor Red; $script:Echecs++ }
}

$pseudo = 'essai-' + (Get-Random -Maximum 999999)
$cles = @{
    derivation = @{ algo = 'PBKDF2-SHA256'; iterations = 600000; sel = (Get-Cle 16) }
    acces = (Get-Cle 32); acces_recup = (Get-Cle 32); cle_mdp = (Get-Cle 60); cle_recup = (Get-Cle 60)
}
Write-Host "Piston web — essai de $Adresse avec le compte jetable « $pseudo »`n"

Write-Host 'Protections'
Test-Etape 'sans en-tête X-Piston : refusé (403)' ((Invoke-Api POST '/derivation' @{ identifiant = $pseudo } @{}).Statut -eq 403)
$r = Invoke-Api POST '/derivation' @{ identifiant = $pseudo } @{ 'X-Piston' = '1'; 'Origin' = 'https://evil.example' }
Test-Etape 'autre origine : refusée (403)' ($r.Statut -eq 403)
Test-Etape 'coffre sans session : refusé (401)' ((Invoke-Api GET '/coffre').Statut -eq 401)
Test-Etape 'pseudonyme invalide : refusé (400)' ((Invoke-Api POST '/derivation' @{ identifiant = '<script>' }).Statut -eq 400)

Write-Host 'Compte'
$r = Invoke-Api POST '/comptes' (@{ identifiant = $pseudo } + $cles)
Test-Etape 'création (201)' ($r.Statut -eq 201) "statut $($r.Statut)"
$r = Invoke-Api GET '/compte'
Test-Etape 'session ouverte, pseudonyme rendu' ($r.Statut -eq 200 -and $r.Json.identifiant -eq $pseudo)
Test-Etape 'même pseudonyme : refusé (409)' ((Invoke-Api POST '/comptes' (@{ identifiant = $pseudo } + $cles)).Statut -eq 409)
Test-Etape 'déconnexion (204)' ((Invoke-Api DELETE '/session').Statut -eq 204)
Test-Etape 'plus de session après déconnexion (401)' ((Invoke-Api GET '/compte').Statut -eq 401)
Test-Etape 'mauvais mot de passe : refusé (401)' ((Invoke-Api POST '/session' @{ identifiant = $pseudo; acces = (Get-Cle 32) }).Statut -eq 401)
$r = Invoke-Api POST '/session' @{ identifiant = $pseudo; acces = $cles.acces }
Test-Etape 'connexion : clé du coffre rendue' ($r.Statut -eq 200 -and $r.Json.cle_mdp -eq $cles.cle_mdp)

Write-Host 'Coffre'
$r = Invoke-Api GET '/coffre'
Test-Etape 'vide à la création (version 0)' ($r.Statut -eq 200 -and $r.Json.version -eq 0)
$r = Invoke-Api PUT '/coffre' @{ version = 0; contenu = 'Q29mZnJlQ2hpZmZyZQ' }
Test-Etape 'écriture (version 1)' ($r.Statut -eq 200 -and $r.Json.version -eq 1)
Test-Etape 'écriture sur version dépassée : refusée (409)' ((Invoke-Api PUT '/coffre' @{ version = 0; contenu = 'YQ' }).Statut -eq 409)
Test-Etape 'relecture identique' ((Invoke-Api GET '/coffre').Json.contenu -eq 'Q29mZnJlQ2hpZmZyZQ')

if (-not $SansRelais) {
    Write-Host 'Relais'
    $r = Invoke-Api POST '/relais' @{
        methode = 'POST'
        url = 'https://www.job-room.ch/jobadservice/api/jobAdvertisements/_search?page=0&size=3'
        json = @{ keywords = @('manager'); cantonCodes = @('VD'); onlineSince = 30 }
    }
    $ok = $r.Statut -eq 200 -and $r.Json.statut -eq 200
    Test-Etape 'recherche Job-Room relayée' $ok "statut $($r.Statut)"
    if ($ok) {
        Write-Host ("        {0} annonces en tout ; les premières :" -f $r.Json.entetes.'x-total-count')
        foreach ($a in ($r.Json.corps | ConvertFrom-Json)) {
            Write-Host ('        - ' + $a.jobAdvertisement.jobContent.jobDescriptions[0].title)
        }
    }
    Test-Etape 'site hors liste : refusé (403)' ((Invoke-Api POST '/relais' @{ url = 'https://evil.example/' }).Statut -eq 403)
    Test-Etape 'adresse interne : refusée (403)' ((Invoke-Api POST '/relais' @{ url = 'http://169.254.169.254/' }).Statut -eq 403)
}

Write-Host 'Effacement (RGPD)'
Test-Etape 'mauvaise confirmation : refusée (401)' ((Invoke-Api DELETE '/compte' @{ acces = (Get-Cle 32) }).Statut -eq 401)
Test-Etape 'compte effacé (204)' ((Invoke-Api DELETE '/compte' @{ acces = $cles.acces }).Statut -eq 204)
Test-Etape 'plus de connexion possible (401)' ((Invoke-Api POST '/session' @{ identifiant = $pseudo; acces = $cles.acces }).Statut -eq 401)

Write-Host ''
if ($script:Echecs -eq 0) { Write-Host 'Tout est bon.' -ForegroundColor Green; exit 0 }
Write-Host "$($script:Echecs) échec(s)." -ForegroundColor Red; exit 1
