// Piston installé par le Microsoft Store : un paquet MSIX (plateformes/windows/store/AppxManifest.xml), signé
// par Microsoft. L'application y a l'identité du paquet, et le chemin de son programme change à chaque mise à
// jour du Store : pour la rouvrir (après le redémarrage qui active WSL, à l'ouverture de session), on passe par
// son alias, %LOCALAPPDATA%\Microsoft\WindowsApps\<ALIAS>, qui reste le même et la lance avec son identité.
// Le paquet déclare aussi le lien piston:// : l'enveloppe ne l'inscrit pas elle-même dans le registre.

use std::path::PathBuf;

/// L'alias du paquet (AppxManifest.xml, windows.appExecutionAlias).
pub const ALIAS: &str = "piston-emploi.exe";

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

/// Le programme qui rouvre Piston : l'alias dans le paquet du Store, le programme lui-même sinon.
pub fn programme() -> Option<PathBuf> {
    if famille().is_some() {
        if let Some(base) = std::env::var_os("LOCALAPPDATA") {
            return Some(alias(PathBuf::from(base)));
        }
    }
    std::env::current_exe().ok()
}

fn alias(local_app_data: PathBuf) -> PathBuf {
    local_app_data.join("Microsoft").join("WindowsApps").join(ALIAS)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hors_du_store() {
        assert_eq!(famille(), None); // les tests ne tournent pas dans un paquet MSIX
        assert_eq!(programme(), std::env::current_exe().ok());
    }

    #[test]
    fn alias_du_paquet() {
        let a = alias(PathBuf::from("C:\\Users\\Jean Dupont\\AppData\\Local"));
        assert!(a.ends_with(PathBuf::from("Microsoft").join("WindowsApps").join("piston-emploi.exe")));
    }
}
