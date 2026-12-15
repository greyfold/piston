// « Ouvrir à la connexion » : l'entrée « Piston » de Run, dans le registre du compte (sans droits
// d'administrateur), avec --cache (seulement l'icône, comme sur Mac). Installée par l'installateur : le
// greffon autostart de Tauri. Dans le paquet du Store : la même entrée, vers l'alias du paquet (paquet.rs),
// car le chemin du programme change à chaque mise à jour du Store.

use tauri::AppHandle;
use tauri_plugin_autostart::ManagerExt;

pub const ARGUMENTS: [&str; 1] = ["--cache"];

#[cfg(windows)]
fn dans_le_paquet(app: &AppHandle) -> Option<auto_launch::AutoLaunch> {
    crate::paquet::famille()?;
    let programme = crate::paquet::programme()?;
    auto_launch::AutoLaunchBuilder::new()
        .set_app_name(&app.package_info().name)
        // Entre guillemets : le chemin du compte peut contenir des espaces (C:\Users\Jean Dupont\…).
        .set_app_path(&format!("\"{}\"", programme.display()))
        .set_windows_enable_mode(auto_launch::WindowsEnableMode::CurrentUser)
        .set_args(&ARGUMENTS)
        .build()
        .ok()
}

pub fn active(app: &AppHandle) -> bool {
    #[cfg(windows)]
    if let Some(a) = dans_le_paquet(app) {
        return a.is_enabled().unwrap_or(false);
    }
    app.autolaunch().is_enabled().unwrap_or(false)
}

/// Active ou désactive ; rend l'erreur s'il y en a une.
pub fn basculer(app: &AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    if let Some(a) = dans_le_paquet(app) {
        let r = if a.is_enabled().unwrap_or(false) { a.disable() } else { a.enable() };
        return r.map_err(|e| e.to_string());
    }
    let a = app.autolaunch();
    let r = if a.is_enabled().unwrap_or(false) { a.disable() } else { a.enable() };
    r.map_err(|e| e.to_string())
}
