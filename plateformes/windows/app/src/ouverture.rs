// « Ouvrir à la connexion », avec --cache (seulement l'icône, comme sur Mac).
// - Installée par l'installateur : l'entrée « Piston » de Run, dans le registre du compte (sans droits
//   d'administrateur), écrite par le greffon autostart de Tauri.
// - Dans le paquet du Store : la tâche de démarrage déclarée par le manifeste (windows.startupTask, TaskId
//   ci-dessous), que Windows lance avec --cache. Le Store virtualise les écritures du paquet dans HKCU : une
//   valeur Run n'y serait vue que de Piston, pas de Windows. La personne la retrouve et peut la couper dans
//   Paramètres › Applications › Démarrage ; Piston ne peut alors plus la rallumer lui-même (DisabledByUser).

use tauri::AppHandle;
use tauri_plugin_autostart::ManagerExt;

pub const ARGUMENTS: [&str; 1] = ["--cache"];

/// La tâche de démarrage du paquet (AppxManifest.xml, uap5:StartupTask TaskId).
#[cfg_attr(not(windows), allow(dead_code))]
pub const TACHE: &str = "PistonDemarrage";

#[cfg(windows)]
mod tache {
    use windows::ApplicationModel::{StartupTask, StartupTaskState};

    /// Les appels WinRT, sur un fil à part (appartement multithread) : jamais d'attente bloquante sur le fil de
    /// la fenêtre, qui est un appartement monothread.
    fn a_part<T: Send + 'static>(f: impl FnOnce() -> windows::core::Result<T> + Send + 'static) -> Result<T, String> {
        std::thread::spawn(f).join().map_err(|_| "erreur interne".to_string())?.map_err(|e| e.message().to_string())
    }

    fn obtenir() -> windows::core::Result<StartupTask> {
        StartupTask::GetAsync(&windows::core::HSTRING::from(super::TACHE))?.join()
    }

    pub fn active() -> bool {
        a_part(|| {
            let s = obtenir()?.State()?;
            Ok(s == StartupTaskState::Enabled || s == StartupTaskState::EnabledByPolicy)
        })
        .unwrap_or(false)
    }

    pub fn basculer() -> Result<(), String> {
        let etat = a_part(|| obtenir()?.State())?;
        if etat == StartupTaskState::Enabled {
            return a_part(|| obtenir()?.Disable());
        }
        if etat == StartupTaskState::DisabledByUser {
            return Err("tu l'as coupée dans les Paramètres de Windows : rallume « Piston Emploi » dans \
                        Paramètres › Applications › Démarrage"
                .into());
        }
        if etat == StartupTaskState::DisabledByPolicy || etat == StartupTaskState::EnabledByPolicy {
            return Err("ce réglage est fixé par l'administrateur de ce PC".into());
        }
        let apres = a_part(|| obtenir()?.RequestEnableAsync()?.join())?;
        if apres == StartupTaskState::Enabled {
            Ok(())
        } else {
            Err("Windows a refusé de l'activer".into())
        }
    }
}

pub fn active(app: &AppHandle) -> bool {
    #[cfg(windows)]
    if crate::paquet::famille().is_some() {
        return tache::active();
    }
    app.autolaunch().is_enabled().unwrap_or(false)
}

/// Active ou désactive ; rend l'erreur s'il y en a une.
pub fn basculer(app: &AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    if crate::paquet::famille().is_some() {
        return tache::basculer();
    }
    let a = app.autolaunch();
    let r = if a.is_enabled().unwrap_or(false) { a.disable() } else { a.enable() };
    r.map_err(|e| e.to_string())
}
