//! Tauri IPC Commands
//!
//! Commands callable from the frontend via invoke().

use serde::Serialize;

#[path = "linux_distribution.rs"]
mod linux_distribution;

/// Simple greeting command for testing
#[tauri::command]
pub fn greet(name: &str) -> String {
    format!("Bonjour {} ! Je suis THÉRÈSE, votre assistante.", name)
}

/// System information for debugging
#[derive(Serialize)]
pub struct SystemInfo {
    pub os: String,
    pub arch: String,
    pub version: String,
    pub linux_debian: bool,
}

#[tauri::command]
pub fn get_system_info() -> SystemInfo {
    SystemInfo {
        os: std::env::consts::OS.to_string(),
        arch: std::env::consts::ARCH.to_string(),
        version: env!("CARGO_PKG_VERSION").to_string(),
        linux_debian: cfg!(target_os = "linux") && linux_distribution::est_debian(),
    }
}

/// Retourne le port du backend (17293 par défaut)
#[tauri::command]
pub fn get_backend_port(state: tauri::State<'_, crate::BackendPort>) -> u16 {
    *state.0.lock().unwrap()
}

fn dossier_de_donnees() -> Result<std::path::PathBuf, String> {
    match std::env::var_os("THERESE_DATA_DIR") {
        Some(path) => Ok(std::path::PathBuf::from(path)),
        None => dirs::home_dir()
            .map(|home| home.join(".therese"))
            .ok_or_else(|| "Dossier personnel introuvable.".to_string()),
    }
}

/// Lit le jeton dans le fichier privé du compte courant, sans distribution HTTP.
#[tauri::command]
pub fn get_session_token() -> Result<String, String> {
    let token = std::fs::read_to_string(dossier_de_donnees()?.join(".session_token"))
        .map_err(|_| "Jeton de session indisponible.".to_string())?;
    let token = token.trim();
    if token.is_empty() {
        return Err("Jeton de session indisponible.".to_string());
    }
    Ok(token.to_string())
}

/// Ouvre le dossier des livrables du profil courant dans le gestionnaire de fichiers.
#[tauri::command]
pub fn ouvrir_dossier_livrables(app: tauri::AppHandle) -> Result<(), String> {
    use tauri_plugin_opener::OpenerExt;

    let profil = dossier_de_donnees()?;
    let dossier = profil.join("outputs");
    let profil_reel = profil
        .canonicalize()
        .map_err(|_| "Le profil actif est introuvable.".to_string())?;
    let dossier_reel = dossier
        .canonicalize()
        .map_err(|_| "Le dossier des fichiers générés est introuvable.".to_string())?;
    if dossier_reel != profil_reel.join("outputs") || !dossier_reel.is_dir() {
        return Err("Le dossier des fichiers générés est indisponible.".into());
    }
    app.opener()
        .open_path(dossier.to_string_lossy(), None::<&str>)
        .map_err(|_| "Le gestionnaire de fichiers n’a pas pu ouvrir ce dossier.".to_string())
}

/// Relance le moteur local à la demande (bouton « Relancer le moteur local »).
///
/// Revue 0.40 : après 3 relances automatiques épuisées, l'interface offre une
/// relance manuelle qui remet le compteur à zéro. En dev, le backend est géré
/// par `make dev` : la commande répond une erreur explicite.
#[tauri::command]
pub fn restart_backend(app: tauri::AppHandle) -> Result<u64, String> {
    #[cfg(not(debug_assertions))]
    {
        use std::sync::atomic::Ordering;
        use tauri::Manager;

        let state = app.state::<crate::SidecarState>();
        let _garde = state.verrou_relance.lock().unwrap();
        let generation = state.generation_relance.fetch_add(1, Ordering::SeqCst) + 1;
        state.shutting_down.store(false, Ordering::SeqCst);
        state.restart_attempts.store(0, Ordering::SeqCst);
        // Un éventuel process suspendu (vivant mais muet) ne doit pas survivre
        // à la relance : le port doit être libre pour le nouveau sidecar.
        if let Some(old) = state.child.lock().unwrap().take() {
            let _ = old.kill();
        }
        crate::spawn_backend_sidecar(&app);
        Ok(generation)
    }
    #[cfg(debug_assertions)]
    {
        let _ = app;
        Err("Mode développement : relance le backend via make dev".to_string())
    }
}

/// US-005. Ne pas relancer le moteur pendant l’installation. Si l’arrêt
/// est refusé, réarmer la surveillance sans tuer le moteur qui travaille.
#[tauri::command]
pub async fn prepare_backend_shutdown(app: tauri::AppHandle) -> Result<(), String> {
    use std::sync::atomic::Ordering;
    use tauri::Manager;

    let state = app.state::<crate::SidecarState>();
    let port = *app.state::<crate::BackendPort>().0.lock().unwrap();
    state.shutting_down.store(true, Ordering::SeqCst);
    if state.sidecar_termine.load(Ordering::SeqCst) || state.child.lock().unwrap().is_none() {
        return Ok(());
    }
    let arret = tauri::async_runtime::spawn_blocking(move || crate::arret_moteur::demander(port))
        .await
        .unwrap_or(Err("Arrêt interrompu"));
    if arret.is_err() {
        state.shutting_down.store(false, Ordering::SeqCst);
    }
    arret.map_err(str::to_owned)
}

/// Ouvre seulement le PDF de la facture résolue par le moteur authentifié.
/// Aucun chemin ni programme d'ouverture n'est accepté depuis la webview.
#[tauri::command]
pub async fn ouvrir_pdf_facture(
    app: tauri::AppHandle,
    invoice_id: String,
    token: String,
) -> Result<(), String> {
    use tauri::Manager;
    use tauri_plugin_opener::OpenerExt;

    if invoice_id.is_empty() || !invoice_id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-') {
        return Err("Identifiant de facture invalide.".into());
    }
    let port = *app.state::<crate::BackendPort>().0.lock().unwrap();
    let client = reqwest::Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(std::time::Duration::from_secs(10))
        .build().map_err(|_| "Impossible de joindre le moteur local.".to_string())?;
    let response = client.get(format!("http://127.0.0.1:{port}/api/invoices/{invoice_id}/pdf-ouverture"))
        .header("X-Therese-Token", token)
        .send().await.map_err(|_| "Impossible de joindre le moteur local.".to_string())?;
    if !response.status().is_success() {
        return Err("Le moteur n’a pas autorisé l’ouverture de cette facture.".into());
    }
    #[derive(serde::Deserialize)]
    struct Pdf { pdf_path: String }
    let pdf: Pdf = response.json().await.map_err(|_| "Réponse du moteur illisible.".to_string())?;
    let path = std::path::PathBuf::from(pdf.pdf_path);
    if !path.is_absolute() || path.extension().and_then(|s| s.to_str()) != Some("pdf") || !path.is_file() {
        return Err("Le fichier PDF de cette facture est introuvable.".into());
    }
    // La portée est le fichier que le moteur vient de résoudre pour cet ID.
    app.opener().open_path(path.to_string_lossy(), None::<&str>)
        .map_err(|_| "Le lecteur PDF n’a pas pu ouvrir cette facture.".to_string())
}
