// Piston installé par le Microsoft Store : un paquet MSIX (plateformes/windows/store/AppxManifest.xml), signé
// par Microsoft. L'application y a l'identité du paquet, et Windows virtualise ses écritures dans AppData et
// dans HKCU : un fichier créé dans %LOCALAPPDATA% ou une valeur écrite dans HKCU n'y est visible que de
// l'application, pas du service WSL, de l'Explorateur ou de Word. Piston ne demande pas à en être dispensé
// (la capacité restreinte unvirtualizedResources, refusée par le Store) :
// - ses données vont dans le dossier du paquet (`LocalState`), un vrai dossier que les autres programmes
//   voient : la machine virtuelle WSL y lit `partage-vm`, comme l'app Ubuntu du Store y range son disque ;
//   Windows l'efface à la désinstallation. Une première fois, les données d'une installation sans le Store
//   (%LOCALAPPDATA%\Recherche emploi) y sont copiées, jamais déplacées (`migrer`) ;
// - l'ouverture à la connexion passe par la tâche de démarrage du manifeste (ouverture.rs), pas par Run ;
// - la réouverture après le redémarrage qui active WSL passe par RegisterApplicationRestart, pas par RunOnce.
// Le paquet déclare aussi le lien piston:// et l'alias piston-emploi.exe : l'enveloppe ne les inscrit pas.

use std::fs;
use std::io;
use std::path::{Path, PathBuf};

/// Le nom du dossier des données, le même partout (jobsearch.hote.dossier_application()).
pub const NOM_DONNEES: &str = "Recherche emploi";

/// Ce qui n'est pas copié d'une installation sans le Store : le disque de la VM (la distribution WSL garde son
/// nom et son disque là où il est), l'image Ubuntu en cache (re-téléchargeable), et ce qui ne vaut que pour un
/// processus vivant (verrous, PID).
const NON_COPIES: [&str; 3] = ["wsl", "vm/images", "vm/garde.pid"];

/// Le fichier laissé dans les nouvelles données : d'où elles viennent.
pub const MARQUE_MIGRATION: &str = "copie-depuis-l-installation-precedente.txt";

/// Le nom de famille du paquet MSIX quand l'application vient du Store ; None sinon (installateur, développement).
pub fn famille() -> Option<String> {
    #[cfg(windows)]
    {
        #[link(name = "kernel32")]
        extern "system" {
            fn GetCurrentPackageFamilyName(longueur: *mut u32, nom: *mut u16) -> i32;
        }
        const ERROR_INSUFFICIENT_BUFFER: i32 = 122;
        let mut longueur = 0u32;
        // Sans paquet : APPMODEL_ERROR_NO_PACKAGE (15700).
        if unsafe { GetCurrentPackageFamilyName(&mut longueur, std::ptr::null_mut()) } != ERROR_INSUFFICIENT_BUFFER {
            return None;
        }
        let mut tampon = vec![0u16; longueur as usize];
        if unsafe { GetCurrentPackageFamilyName(&mut longueur, tampon.as_mut_ptr()) } != 0 {
            return None;
        }
        let fin = tampon.iter().position(|&c| c == 0).unwrap_or(tampon.len());
        Some(String::from_utf16_lossy(&tampon[..fin]))
    }
    #[cfg(not(windows))]
    None
}

/// Le dossier LocalState du paquet : demandé à Windows (ApplicationData), sinon déduit du nom de famille.
fn local_state(famille: &str) -> Option<PathBuf> {
    #[cfg(windows)]
    {
        let par_windows = std::thread::spawn(|| -> windows::core::Result<String> {
            let dossier = windows::Storage::ApplicationData::Current()?.LocalFolder()?;
            Ok(dossier.Path()?.to_string())
        })
        .join()
        .ok()
        .and_then(Result::ok);
        if let Some(p) = par_windows.filter(|p| !p.is_empty()) {
            return Some(PathBuf::from(p));
        }
    }
    std::env::var_os("LOCALAPPDATA").map(|base| local_state_deduit(Path::new(&base), famille))
}

fn local_state_deduit(local_app_data: &Path, famille: &str) -> PathBuf {
    local_app_data.join("Packages").join(famille).join("LocalState")
}

/// Le dossier des données dans le paquet du Store ; None hors du Store.
pub fn donnees() -> Option<PathBuf> {
    let f = famille()?;
    Some(local_state(&f)?.join(NOM_DONNEES))
}

/// Des données de la personne : sa base ou son profil (le reste se recrée).
fn a_des_donnees(d: &Path) -> bool {
    d.join("jobsearch.db").is_file() || d.join("profil.yaml").is_file()
}

/// Copie, une seule fois, les données d'une installation sans le Store vers celles du paquet. Rien n'est fait
/// si les nouvelles données ont déjà une base ou un profil, ou si l'ancien dossier n'en a pas. La copie se fait
/// dans un dossier à part, renommé à la fin : interrompue ou en échec, elle reprend de zéro au lancement
/// suivant, et les nouvelles données ne sont jamais à moitié remplies. Ce que le dossier du paquet contenait
/// déjà (journaux d'un lancement précédent) est gardé à côté, dans « … avant la copie ». L'ancien dossier n'est
/// pas touché. Rend le nombre de fichiers copiés.
pub fn migrer(ancien: &Path, nouveau: &Path) -> io::Result<Option<usize>> {
    if ancien == nouveau || !a_des_donnees(ancien) || a_des_donnees(nouveau) {
        return Ok(None);
    }
    let parent = nouveau.parent().ok_or_else(|| io::Error::other("dossier des données sans parent"))?;
    fs::create_dir_all(parent)?;
    let temporaire = parent.join(format!("{NOM_DONNEES}.copie-en-cours"));
    if temporaire.exists() {
        fs::remove_dir_all(&temporaire)?;
    }
    let mut n = 0;
    copier(ancien, &temporaire, Path::new(""), &mut n)?;
    fs::write(
        temporaire.join(MARQUE_MIGRATION),
        format!(
            "Ces données ont été copiées le {} depuis :\n{}\n\nL'ancien dossier n'a pas été modifié. La machine virtuelle \
             garde son disque dans son dossier « wsl ».\n",
            horodatage(),
            ancien.display()
        ),
    )?;
    if nouveau.exists() {
        let avant = parent.join(format!("{NOM_DONNEES} avant la copie"));
        if avant.exists() {
            fs::remove_dir_all(&avant)?;
        }
        fs::rename(nouveau, &avant)?;
    }
    fs::rename(&temporaire, nouveau)?;
    Ok(Some(n))
}

fn copier(source: &Path, cible: &Path, relatif: &Path, n: &mut usize) -> io::Result<()> {
    fs::create_dir_all(cible)?;
    for entree in fs::read_dir(source)? {
        let entree = entree?;
        let nom = entree.file_name();
        let rel = relatif.join(&nom);
        let rel_txt = rel.to_string_lossy().replace('\\', "/");
        let nom_txt = nom.to_string_lossy();
        if NON_COPIES.contains(&rel_txt.as_str()) || nom_txt.ends_with(".lock") {
            continue;
        }
        let type_ = entree.file_type()?;
        // Aucun lien suivi : un lien posé dans les données ne fait pas copier un autre dossier du PC.
        if type_.is_symlink() {
            continue;
        }
        if type_.is_dir() {
            copier(&entree.path(), &cible.join(&nom), &rel, n)?;
        } else if type_.is_file() {
            fs::copy(entree.path(), cible.join(&nom))?;
            *n += 1;
        }
    }
    Ok(())
}

fn horodatage() -> String {
    let s = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    format!("{s} (secondes depuis 1970, UTC)")
}

/// Le programme qui rouvre Piston hors du Store (RunOnce, après le redémarrage qui active WSL) ; None dans le
/// paquet du Store, qui passe par `rouvrir_apres_redemarrage`.
pub fn programme() -> Option<PathBuf> {
    if famille().is_some() {
        return None;
    }
    std::env::current_exe().ok()
}

/// Dans le paquet du Store : demande à Windows de rouvrir Piston (avec --cache, l'icône seule) après un
/// redémarrage du PC, à la place d'une valeur RunOnce. Le redémarrage qui finit l'activation de WSL passe
/// EWX_RESTARTAPPS (jobsearch.hote.windows.redemarrer). Ni après un plantage, ni après un blocage.
pub fn rouvrir_apres_redemarrage() {
    #[cfg(windows)]
    if famille().is_some() {
        use windows::Win32::System::Recovery::{RegisterApplicationRestart, RESTART_NO_CRASH, RESTART_NO_HANG};
        let r = unsafe { RegisterApplicationRestart(windows::core::w!("--cache"), RESTART_NO_CRASH | RESTART_NO_HANG) };
        if let Err(e) = r {
            eprintln!("RegisterApplicationRestart : {e}");
        }
    }
}

/// Lancée par la tâche de démarrage du paquet (ouverture de session) : Windows le dit à l'application.
pub fn lancee_au_demarrage() -> bool {
    #[cfg(windows)]
    if famille().is_some() {
        return std::thread::spawn(|| -> windows::core::Result<bool> {
            use windows::ApplicationModel::Activation::ActivationKind;
            let args = windows::ApplicationModel::AppInstance::GetActivatedEventArgs()?;
            Ok(args.Kind()? == ActivationKind::StartupTask)
        })
        .join()
        .ok()
        .and_then(Result::ok)
        .unwrap_or(false);
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ecrire(chemin: &Path, contenu: &str) {
        fs::create_dir_all(chemin.parent().unwrap()).unwrap();
        fs::write(chemin, contenu).unwrap();
    }

    fn dossier_d_essai(nom: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("piston-paquet-{nom}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn hors_du_store() {
        assert_eq!(famille(), None); // les tests ne tournent pas dans un paquet MSIX
        assert_eq!(donnees(), None);
        assert_eq!(programme(), std::env::current_exe().ok());
        assert!(!lancee_au_demarrage());
        rouvrir_apres_redemarrage(); // sans effet hors du paquet
    }

    #[test]
    fn local_state_du_paquet() {
        let p = local_state_deduit(Path::new("C:\\Users\\Jean Dupont\\AppData\\Local"), "Greyfold.PistonEmploi_abc");
        assert!(p.ends_with(PathBuf::from("Packages").join("Greyfold.PistonEmploi_abc").join("LocalState")));
    }

    #[test]
    fn copie_les_donnees_une_seule_fois_sans_le_disque_de_la_vm() {
        let d = dossier_d_essai("copie");
        let ancien = d.join("ancien").join(NOM_DONNEES);
        let nouveau = d.join("LocalState").join(NOM_DONNEES);
        ecrire(&ancien.join("jobsearch.db"), "base");
        ecrire(&ancien.join("profil.yaml"), "profil");
        ecrire(&ancien.join("dossiers").join("1").join("lettre.docx"), "lettre");
        ecrire(&ancien.join("partage-vm").join("jeton"), "jeton");
        ecrire(&ancien.join("wsl").join("Piston-emploi").join("ext4.vhdx"), "disque");
        ecrire(&ancien.join("vm").join("images").join("ubuntu.tar.gz"), "image");
        ecrire(&ancien.join("vm").join("garde.pid"), "123");
        ecrire(&ancien.join("vm").join("demarrage.json"), "{}");
        ecrire(&ancien.join("passage.lock"), "");

        assert_eq!(migrer(&ancien, &nouveau).unwrap(), Some(5)); // base, profil, lettre, jeton, demarrage.json
        assert_eq!(fs::read_to_string(nouveau.join("jobsearch.db")).unwrap(), "base");
        assert_eq!(fs::read_to_string(nouveau.join("dossiers").join("1").join("lettre.docx")).unwrap(), "lettre");
        assert!(nouveau.join("partage-vm").join("jeton").is_file());
        assert!(nouveau.join("vm").join("demarrage.json").is_file());
        assert!(!nouveau.join("wsl").exists());
        assert!(!nouveau.join("vm").join("images").exists());
        assert!(!nouveau.join("vm").join("garde.pid").exists());
        assert!(!nouveau.join("passage.lock").exists());
        assert!(fs::read_to_string(nouveau.join(MARQUE_MIGRATION)).unwrap().contains(&ancien.display().to_string()));
        assert!(!d.join("LocalState").join(format!("{NOM_DONNEES}.copie-en-cours")).exists());
        // L'ancien dossier est intact.
        assert!(ancien.join("wsl").join("Piston-emploi").join("ext4.vhdx").is_file());
        assert_eq!(fs::read_to_string(ancien.join("jobsearch.db")).unwrap(), "base");

        // Une seule fois : les nouvelles données ne sont jamais écrasées.
        ecrire(&nouveau.join("jobsearch.db"), "nouvelle base");
        assert_eq!(migrer(&ancien, &nouveau).unwrap(), None);
        assert_eq!(fs::read_to_string(nouveau.join("jobsearch.db")).unwrap(), "nouvelle base");
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn rien_a_copier() {
        let d = dossier_d_essai("rien");
        let nouveau = d.join("LocalState").join(NOM_DONNEES);
        assert_eq!(migrer(&d.join("absent"), &nouveau).unwrap(), None);
        fs::create_dir_all(d.join("vide")).unwrap();
        assert_eq!(migrer(&d.join("vide"), &nouveau).unwrap(), None);
        // Une installation jamais configurée (ni base ni profil) : rien à reprendre.
        ecrire(&d.join("sans-profil").join("logs").join("superviseur.log"), "x");
        assert_eq!(migrer(&d.join("sans-profil"), &nouveau).unwrap(), None);
        assert!(!nouveau.exists());
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn une_copie_ratee_reprend_au_lancement_suivant() {
        let d = dossier_d_essai("reprise");
        let ancien = d.join("ancien");
        let nouveau = d.join("LocalState").join(NOM_DONNEES);
        ecrire(&ancien.join("profil.yaml"), "profil");
        // Un lancement précédent a créé les données du paquet sans base ni profil (copie en échec), et une copie
        // interrompue a laissé son dossier temporaire.
        ecrire(&nouveau.join("logs").join("superviseur.log"), "journal");
        ecrire(&d.join("LocalState").join(format!("{NOM_DONNEES}.copie-en-cours")).join("reste"), "x");
        assert_eq!(migrer(&ancien, &nouveau).unwrap(), Some(1));
        assert!(nouveau.join("profil.yaml").is_file());
        assert!(!nouveau.join("reste").exists());
        let avant = d.join("LocalState").join(format!("{NOM_DONNEES} avant la copie"));
        assert_eq!(fs::read_to_string(avant.join("logs").join("superviseur.log")).unwrap(), "journal");
        let _ = fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn aucun_lien_n_est_suivi() {
        let d = dossier_d_essai("lien");
        let ancien = d.join("ancien");
        let ailleurs = d.join("ailleurs");
        ecrire(&ailleurs.join("secret.txt"), "secret");
        ecrire(&ancien.join("profil.yaml"), "profil");
        std::os::unix::fs::symlink(&ailleurs, ancien.join("dossiers")).unwrap();
        let nouveau = d.join("LocalState").join(NOM_DONNEES);
        assert_eq!(migrer(&ancien, &nouveau).unwrap(), Some(1));
        assert!(!nouveau.join("dossiers").exists());
        assert!(ailleurs.join("secret.txt").is_file());
        let _ = fs::remove_dir_all(&d);
    }
}
