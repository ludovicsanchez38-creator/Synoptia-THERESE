//! THÉRÈSE v2 - Tauri Library
//!
//! L'assistante souveraine des entrepreneurs français.
//! Gère le sidecar backend Python en mode release.

use std::sync::Mutex;
// Emitter ne sert que dans le bloc release (sidecar) - silencieux en dev
#[cfg_attr(debug_assertions, allow(unused_imports))]
use tauri::Emitter;
use tauri::Manager;
use tauri::RunEvent;

#[cfg(any(target_os = "macos", test))]
mod arret_mac;

/// IPC Commands module
mod commands;
mod arret_moteur;

#[cfg(target_os = "linux")]
mod placement_linux;
#[cfg(any(windows, test))]
mod placement_windows;
#[cfg(target_os = "linux")]
mod reprise_linux;

/// Port fixe du backend THÉRÈSE (port obscur, pas de conflit réaliste)
const BACKEND_PORT: u16 = 17293;

/// Écrit dans ~/.therese/logs/sidecar.log
fn log_sidecar(msg: &str) {
    if let Some(home) = dirs::home_dir() {
        let log_dir = home.join(".therese").join("logs");
        let _ = std::fs::create_dir_all(&log_dir);
        let log_file = log_dir.join("sidecar.log");
        if let Ok(mut f) = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&log_file)
        {
            use std::io::Write;
            let _ = writeln!(f, "{}", msg);
        }
    }
}

/// B-448 : le backend tient-il encore son port ? Borne l'attente du shutdown
/// graceful au temps réellement nécessaire, au lieu d'un sommeil fixe.
fn backend_ecoute_encore(port: u16) -> bool {
    let addr: std::net::SocketAddr = match format!("127.0.0.1:{}", port).parse() {
        Ok(a) => a,
        Err(_) => return false,
    };
    std::net::TcpStream::connect_timeout(&addr, std::time::Duration::from_millis(200)).is_ok()
}

/// B-1261 : la ligne de commande d'un moteur THÉRÈSE, et rien d'autre.
///
/// L'ancienne chasse (`pgrep -f "backend.*--host.*127.0.0.1"`) tuait toute
/// commande qui contenait ces mots : le moteur d'une autre fenêtre THÉRÈSE,
/// mais aussi un autre logiciel ou un shell. On exige ici un exécutable
/// nommé `backend` (ou `backend-<cible>`, `.exe` toléré), écoutant sur
/// 127.0.0.1 et sur le port de THÉRÈSE. Le chemin de l'exécutable peut
/// contenir des espaces : il s'arrête au premier argument « -- ».
#[cfg(any(unix, windows, test))]
#[cfg_attr(debug_assertions, allow(dead_code))]
fn est_moteur_therese(args: &str) -> bool {
    let args = args.trim();
    let (executable, reste) = match args.find(" --") {
        Some(i) => (&args[..i], &args[i..]),
        None => return false,
    };
    // Découpage à la main : `Path` ne connaît pas `\\` hors de Windows.
    let nom = executable.trim().trim_matches('"').rsplit(['/', '\\']).next().unwrap_or("");
    let nom = nom.strip_suffix(".exe").unwrap_or(nom);
    if nom != "backend" && !nom.starts_with("backend-") {
        return false;
    }
    let mots: Vec<&str> = reste.split_whitespace().collect();
    let port = BACKEND_PORT.to_string();
    // Seule la forme émise par le lanceur est sûre : une option répétée
    // peut changer la valeur effective retenue par le backend.
    mots.len() == 4
        && mots.windows(2).any(|w| w[0] == "--host" && w[1] == "127.0.0.1")
        && mots.windows(2).any(|w| w[0] == "--port" && w[1] == port)
}

/// B-1261 : les PID des moteurs THÉRÈSE en cours, hors le processus courant.
#[cfg(unix)]
#[cfg_attr(debug_assertions, allow(dead_code))]
fn pids_moteurs_therese() -> Vec<u32> {
    let courant = std::process::id();
    let sortie = match std::process::Command::new("ps")
        .args(["-eo", "pid=,args="])
        .output()
    {
        Ok(sortie) => sortie,
        Err(_) => return Vec::new(),
    };
    String::from_utf8_lossy(&sortie.stdout)
        .lines()
        .filter_map(|ligne| {
            let ligne = ligne.trim_start();
            let (pid, args) = ligne.split_once(char::is_whitespace)?;
            let pid: u32 = pid.parse().ok()?;
            (pid != courant && est_moteur_therese(args)).then_some(pid)
        })
        .collect()
}

/// Tue les anciens process backend THÉRÈSE zombies restés actifs.
/// Nécessaire lors des mises à jour (ex: v0.1.4 → v0.1.5+).
/// Appelée uniquement en release (bloc not(debug_assertions)).
#[cfg_attr(debug_assertions, allow(dead_code))]
fn kill_zombie_backends() {
    log_sidecar("Recherche de process backend zombies...");

    #[cfg(unix)]
    {
        let zombies = pids_moteurs_therese();
        for pid in &zombies {
            log_sidecar(&format!("Zombie détecté (PID: {}), envoi SIGTERM...", pid));
            let _ = std::process::Command::new("kill")
                .args(["-15", &pid.to_string()])
                .output();
        }

        if !zombies.is_empty() {
            std::thread::sleep(std::time::Duration::from_secs(2));

            // Force kill les survivants
            for pid in pids_moteurs_therese() {
                log_sidecar(&format!("Zombie résistant (PID: {}), SIGKILL...", pid));
                let _ = std::process::Command::new("kill")
                    .args(["-9", &pid.to_string()])
                    .output();
                let _ = std::process::Command::new("pkill")
                    .args(["-9", "-P", &pid.to_string()])
                    .output();
            }
        }
    }

    #[cfg(windows)]
    {
        let current_pid = std::process::id();
        let mut found_pids: Vec<u32> = Vec::new();

        // wmic fournit les lignes de commande quand il est disponible.
        // Le filtre WMI est approximatif : valider chaque résultat ensuite.
        let wmic_result = std::process::Command::new("wmic")
            .args([
                "process", "where",
                // B-1261 : le port de THÉRÈSE en plus de l'hôte.
                "name='backend.exe' and commandline like '%--host%127.0.0.1%' and commandline like '%--port%17293%'",
                "get", "CommandLine,ProcessId", "/format:list",
            ])
            .stdin(std::process::Stdio::null())
            .output();

        if let Ok(output) = &wmic_result {
            if output.status.success() {
                // WMIC peut émettre de l'UTF-16LE lorsque sa sortie est redirigée.
                let text = if output.stdout.starts_with(&[0xff, 0xfe])
                    || output.stdout.get(1) == Some(&0)
                {
                    let octets = output.stdout.strip_prefix(&[0xff, 0xfe]).unwrap_or(&output.stdout);
                    let unites: Vec<u16> = octets.chunks_exact(2)
                        .map(|paire| u16::from_le_bytes([paire[0], paire[1]]))
                        .collect();
                    String::from_utf16_lossy(&unites)
                } else {
                    String::from_utf8_lossy(&output.stdout).into_owned()
                };
                let mut command_line = None;
                let mut process_id = None;
                for line in text.lines().chain(Some("")) {
                    let line = line.trim();
                    if line.is_empty() {
                        if let (Some(args), Some(pid)) = (command_line, process_id) {
                            if pid != current_pid && est_moteur_therese(args) {
                                found_pids.push(pid);
                            }
                        }
                        command_line = None;
                        process_id = None;
                    } else if let Some(args) = line.strip_prefix("CommandLine=") {
                        command_line = Some(args);
                    } else if let Some(pid) = line.strip_prefix("ProcessId=") {
                        process_id = pid.trim().parse::<u32>().ok();
                    }
                }
                if !found_pids.is_empty() {
                    log_sidecar(&format!("wmic : {} zombie(s) détecté(s)", found_pids.len()));
                }
            }
        }

        // Sans WMIC, tasklist ne fournit que des candidats : ne jamais arrêter
        // un PID sans avoir contrôlé sa ligne de commande avec CIM.
        if found_pids.is_empty() {
            let tasklist_result = std::process::Command::new("tasklist")
                .args(["/FI", "IMAGENAME eq backend.exe", "/FO", "CSV", "/NH"])
                .stdin(std::process::Stdio::null())
                .output();

            if let Ok(output) = tasklist_result {
                if output.status.success() {
                    let text = String::from_utf8_lossy(&output.stdout);
                    for line in text.lines() {
                        let pid = line.split(',').nth(1)
                            .and_then(|champ| champ.trim().trim_matches('"').parse::<u32>().ok());
                        if let Some(pid) = pid.filter(|pid| *pid != current_pid) {
                            let script = format!(
                                "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); (Get-CimInstance -ClassName Win32_Process -Filter 'ProcessId = {}' -ErrorAction Stop).CommandLine",
                                pid
                            );
                            let details = std::process::Command::new("powershell")
                                .args(["-NoProfile", "-NonInteractive", "-Command", &script])
                                .stdin(std::process::Stdio::null())
                                .output();
                            if let Ok(details) = details {
                                if details.status.success()
                                    && est_moteur_therese(&String::from_utf8_lossy(&details.stdout))
                                {
                                    found_pids.push(pid);
                                }
                            }
                        }
                    }
                }
            }
        }

        // Tuer les zombies détectés
        for pid in &found_pids {
            log_sidecar(&format!("Zombie Windows (PID: {}), taskkill /T /F...", pid));
            let _ = std::process::Command::new("taskkill")
                .args(["/T", "/F", "/PID", &pid.to_string()])
                .stdin(std::process::Stdio::null())
                .output();
        }

        // Attendre que Windows libère les handles fichier après taskkill
        if !found_pids.is_empty() {
            log_sidecar("Attente 3s pour libération des handles fichier...");
            std::thread::sleep(std::time::Duration::from_secs(3));
        }
    }

    // Nettoyer le fichier .lock Qdrant
    if let Some(home) = dirs::home_dir() {
        let lock_file = home.join(".therese").join("qdrant").join(".lock");
        if lock_file.exists() {
            log_sidecar("Nettoyage du fichier .lock Qdrant...");
            let _ = std::fs::remove_file(&lock_file);
        }

        // Nettoyer les anciens dossiers _MEI* residuels de PyInstaller
        // Un crash pendant l'extraction laisse un dossier incomplet qui bloque
        // les lancements suivants
        let runtime_dir = home.join(".therese").join("runtime");
        if runtime_dir.exists() {
            if let Ok(entries) = std::fs::read_dir(&runtime_dir) {
                for entry in entries.flatten() {
                    let name = entry.file_name();
                    let name_str = name.to_string_lossy();
                    if name_str.starts_with("_MEI") && entry.path().is_dir() {
                        log_sidecar(&format!("Nettoyage ancien dossier PyInstaller : {}", name_str));
                        let _ = std::fs::remove_dir_all(entry.path());
                    }
                }
            }
        }
    }

    log_sidecar("Nettoyage des zombies terminé");
}

/// Port du backend, accessible depuis le frontend via IPC
pub struct BackendPort(pub Mutex<u16>);

/// État du sidecar backend (release uniquement)
pub(crate) struct SidecarState {
    pub(crate) child: Mutex<Option<tauri_plugin_shell::process::CommandChild>>,
    /// Revue 0.40 : arrêt volontaire (quit, relance post-update) - dans ce cas
    /// une terminaison du sidecar ne doit PAS déclencher de redémarrage.
    pub(crate) shutting_down: std::sync::atomic::AtomicBool,
    /// Revue COCO 0.67 : le port lâché ne signifie pas le nettoyage terminé.
    /// Uvicorn ferme son port AVANT d'exécuter le lifespan (MCP, bases,
    /// synchronisations) ; ce drapeau passe à vrai à la vraie fin du processus.
    pub(crate) sidecar_termine: std::sync::atomic::AtomicBool,
    /// Relances consécutives depuis le dernier run stable (>2 min).
    /// (Lu uniquement par le code sidecar, compilé en release.)
    #[cfg_attr(debug_assertions, allow(dead_code))]
    pub(crate) restart_attempts: std::sync::atomic::AtomicU32,
    /// Invalide les anciennes relances et sérialise leurs lancements.
    #[cfg_attr(debug_assertions, allow(dead_code))]
    pub(crate) generation_relance: std::sync::atomic::AtomicU64,
    #[cfg_attr(debug_assertions, allow(dead_code))]
    pub(crate) verrou_relance: Mutex<()>,
}

/// Lance (ou relance) le sidecar backend - release uniquement.
///
/// Revue 0.40 : extrait du setup pour permettre le redémarrage contrôlé après
/// un crash (une panne du moteur local imposait de relancer toute l'app).
#[cfg(not(debug_assertions))]
pub(crate) fn spawn_backend_sidecar(app: &tauri::AppHandle) {
    use tauri_plugin_shell::ShellExt;
    use tauri_plugin_shell::process::CommandEvent;

    let generation = app.state::<SidecarState>()
        .generation_relance.load(std::sync::atomic::Ordering::SeqCst);

    // Tuer les anciens process backend zombies AVANT le lancement
    kill_zombie_backends();

    // Revue COCO 0.67 : un sidecar relancé repart avec un drapeau de fin à faux,
    // sinon la fermeture suivante le tuerait sans attendre son nettoyage.
    app.state::<SidecarState>()
        .sidecar_termine
        .store(false, std::sync::atomic::Ordering::SeqCst);

    let port = BACKEND_PORT;
    let port_str = port.to_string();

    // Stocker le port pour le frontend
    let backend_port = app.state::<BackendPort>();
    *backend_port.0.lock().unwrap() = port;

    let home_dir = dirs::home_dir().unwrap_or_default();
    let models_path = home_dir
        .join(".therese/models")
        .to_string_lossy()
        .to_string();

    // Rediriger le dossier TEMP du sidecar vers ~/.therese/runtime/
    // Evite le scan antivirus sur %TEMP% qui bloque l'extraction PyInstaller
    let runtime_path = home_dir
        .join(".therese/runtime")
        .to_string_lossy()
        .to_string();
    let _ = std::fs::create_dir_all(&runtime_path);

    log_sidecar(&format!("Démarrage sidecar sur port {}", port));

    // macOS : supprimer la quarantaine préventivement (ciblé, pas tous les xattr)
    #[cfg(target_os = "macos")]
    {
        if let Ok(exe) = std::env::current_exe() {
            if let Some(macos_dir) = exe.parent() {
                log_sidecar(&format!("Suppression quarantaine : {}", macos_dir.display()));
                let _ = std::process::Command::new("xattr")
                    .args(["-dr", "com.apple.quarantine", &macos_dir.to_string_lossy()])
                    .output();
            }
        }
    }

    // Créer la commande sidecar (peut échouer si binaire introuvable)
    match app.shell().sidecar("backend") {
        Ok(cmd) => {
            let cmd = cmd
                .args(["--host", "127.0.0.1", "--port", &port_str])
                .env("THERESE_PORT", &port_str)
                .env("THERESE_ENV", "production")
                .env("SENTENCE_TRANSFORMERS_HOME", &models_path)
                // Rediriger TEMP/TMP/TMPDIR vers ~/.therese/runtime/
                // PyInstaller --onefile extrait dans TEMP/_MEIxxxx
                // %TEMP% est scanne par Windows Defender, causant des crashs silencieux
                // TMPDIR est prioritaire sur macOS/Linux
                .env("TMPDIR", &runtime_path)
                .env("TEMP", &runtime_path)
                .env("TMP", &runtime_path);

            // BUG-044 / BUG-051 : Linux onedir - passer le chemin des libs au wrapper shell.
            // PyInstaller onedir produit backend/ (dossier) au lieu d'un binaire unique.
            // Le sidecar est un wrapper shell qui utilise THERESE_BACKEND_LIBS pour
            // trouver le vrai binaire et configurer LD_LIBRARY_PATH.
            // BUG-051 : tauri.linux.conf.json déclare les resources dans binaries/backend-libs/*,
            // donc resource_dir() doit joindre "binaries/backend-libs" (pas juste "backend-libs").
            #[cfg(target_os = "linux")]
            let cmd = {
                let libs_path = match app.path().resource_dir() {
                    Ok(p) => p.join("binaries").join("backend-libs").to_string_lossy().to_string(),
                    Err(e) => {
                        log_sidecar(&format!("resource_dir() erreur : {}", e));
                        String::new()
                    }
                };
                log_sidecar(&format!("THERESE_BACKEND_LIBS = {}", libs_path));
                cmd.env("THERESE_BACKEND_LIBS", libs_path)
            };

            match cmd.spawn() {
                Ok((mut rx, child)) => {
                    let msg = format!("Sidecar démarré (PID: {}, port: {})", child.pid(), port);
                    println!("[THÉRÈSE] {}", msg);
                    log_sidecar(&msg);

                    // Stocker le child pour le kill propre à la fermeture
                    let state = app.state::<SidecarState>();
                    *state.child.lock().unwrap() = Some(child);
                    emit_sidecar_status(app, "running", 0, generation);

                    // Logger stdout/stderr du sidecar + surveiller sa fin
                    // pour la relance contrôlée (revue 0.40)
                    let handle = app.clone();
                    let started_at = std::time::Instant::now();
                    tauri::async_runtime::spawn(async move {
                        while let Some(event) = rx.recv().await {
                            match event {
                                CommandEvent::Stdout(line) => {
                                    let text = String::from_utf8_lossy(&line);
                                    print!("[backend] {}", text);
                                    log_sidecar(&format!("[stdout] {}", text.trim()));
                                }
                                CommandEvent::Stderr(line) => {
                                    let text = String::from_utf8_lossy(&line);
                                    eprint!("[backend] {}", text);
                                    log_sidecar(&format!("[stderr] {}", text.trim()));
                                }
                                CommandEvent::Terminated(payload) => {
                                    let state = handle.state::<SidecarState>();
                                    let _garde = state.verrou_relance.lock().unwrap();
                                    // Une terminaison de l'ancien moteur peut arriver
                                    // après son remplacement par la relance manuelle.
                                    if state.generation_relance.load(std::sync::atomic::Ordering::SeqCst) != generation {
                                        break;
                                    }
                                    let msg = format!(
                                        "Sidecar terminé (code: {:?}, signal: {:?})",
                                        payload.code, payload.signal
                                    );
                                    println!("[THÉRÈSE] {}", msg);
                                    log_sidecar(&msg);
                                    handle
                                        .state::<SidecarState>()
                                        .sidecar_termine
                                        .store(true, std::sync::atomic::Ordering::SeqCst);
                                    // Revue 0.40 : une panne du sidecar
                                    // n'impose plus de relancer toute l'app
                                    handle_sidecar_termination(&handle, started_at, payload.code);
                                    break;
                                }
                                _ => {}
                            }
                        }
                    });
                }
                Err(e) => {
                    let msg = format!("Erreur lancement sidecar : {}", e);
                    eprintln!("[THÉRÈSE] {}", msg);
                    log_sidecar(&msg);
                    if let Some(window) = app.get_webview_window("main") {
                        let _ = window.emit("sidecar-error", serde_json::json!({ "message": msg, "generation": generation }));
                    }
                    // Revue 0.40.1 (F9) : l'échec de spawn entre dans le
                    // cycle de relance (sinon cul-de-sac muet).
                    schedule_sidecar_retry(app);
                }
            }
        }
        Err(e) => {
            let msg = format!("Binaire sidecar introuvable : {}", e);
            eprintln!("[THÉRÈSE] {}", msg);
            log_sidecar(&msg);
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.emit("sidecar-error", serde_json::json!({ "message": msg, "generation": generation }));
            }
            // Revue 0.40.1 (F9) : même cul-de-sac -> cycle de relance
            // (utile si le binaire apparaît après coup, sinon état failed).
            schedule_sidecar_retry(app);
        }
    }
}

/// Programme une relance du sidecar : jusqu'à 3 tentatives avec délai
/// progressif (1 s, 3 s, 10 s), puis état `failed` (bouton Relancer côté UI).
/// Utilisé après une terminaison inattendue ET après un échec de spawn
/// (revue 0.40.1, F9 : un spawn en erreur entrait dans un cul-de-sac muet).
#[cfg(not(debug_assertions))]
fn schedule_sidecar_retry(app: &tauri::AppHandle) {
    use std::sync::atomic::Ordering;

    let state = app.state::<SidecarState>();
    if state.shutting_down.load(Ordering::SeqCst) {
        return; // quit ou relance post-update : rien à faire
    }
    let generation = state.generation_relance.load(Ordering::SeqCst);
    let attempt = state.restart_attempts.fetch_add(1, Ordering::SeqCst) + 1;
    if attempt > 3 {
        log_sidecar("Sidecar : 3 relances épuisées, abandon (bouton Relancer côté interface)");
        emit_sidecar_status(app, "failed", attempt - 1, generation);
        return;
    }
    let delay_s = [1u64, 3, 10][(attempt as usize) - 1];
    log_sidecar(&format!("Relance du sidecar dans {} s (tentative {}/3)", delay_s, attempt));
    emit_sidecar_status(app, "restarting", attempt, generation);
    let handle = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_secs(delay_s));
        // L'app a pu se fermer pendant l'attente : re-vérifier avant de relancer.
        let state = handle.state::<SidecarState>();
        let _garde = state.verrou_relance.lock().unwrap();
        if state.shutting_down.load(Ordering::SeqCst)
            || state.generation_relance.load(Ordering::SeqCst) != generation
        {
            return;
        }
        spawn_backend_sidecar(&handle);
    });
}

/// Réaction à une terminaison du sidecar. Un run stable de plus de 2 minutes
/// remet le compteur à zéro : seuls les crashs en boucle épuisent les
/// tentatives.
#[cfg(not(debug_assertions))]
fn handle_sidecar_termination(
    app: &tauri::AppHandle,
    started_at: std::time::Instant,
    exit_code: Option<i32>,
) {
    use std::sync::atomic::Ordering;

    let state = app.state::<SidecarState>();
    if state.shutting_down.load(Ordering::SeqCst) {
        return; // quit ou relance post-update : rien à faire
    }
    // Revue 0.40.1 (F8) : un exit code 0 est un arrêt DEMANDÉ (ex. POST
    // /api/shutdown par l'updater avant relaunch) - relancer le backend à ce
    // moment reprendrait un verrou sur l'exécutable et casserait la mise à
    // jour Windows. Un crash réel sort avec un code non nul ou un signal.
    if exit_code == Some(0) {
        log_sidecar("Sidecar terminé proprement (code 0) : arrêt volontaire, pas de relance");
        return;
    }
    if started_at.elapsed() > std::time::Duration::from_secs(120) {
        state.restart_attempts.store(0, Ordering::SeqCst);
    }
    schedule_sidecar_retry(app);
}

/// Informe le frontend de l'état du moteur local (bandeau de statut).
#[cfg(not(debug_assertions))]
fn emit_sidecar_status(app: &tauri::AppHandle, status: &str, attempt: u32, generation: u64) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.emit(
            "sidecar-status",
            serde_json::json!({ "state": status, "attempt": attempt, "generation": generation }),
        );
    }
}

/// Rectifie la position restaurée et renvoie vrai si la taille doit aussi changer.
#[cfg(target_os = "linux")]
fn ajuster_placement_restaure(
    chemin: &std::path::Path,
    fenetre: &tauri::WebviewWindow,
) -> bool {
    #[derive(serde::Deserialize)]
    struct EtatFenetre {
        x: Option<i32>,
        y: Option<i32>,
        width: u32,
        height: u32,
        maximized: bool,
        fullscreen: bool,
    }

    let Ok(contenu) = std::fs::read(chemin) else {
        return false;
    };
    let Ok(etats) = serde_json::from_slice::<std::collections::HashMap<String, EtatFenetre>>(&contenu)
    else {
        return false;
    };
    let Some(etat) = etats.get(fenetre.label()) else {
        return false;
    };
    if etat.maximized || etat.fullscreen {
        return false;
    }

    let Ok(moniteurs) = fenetre.available_monitors() else {
        return false;
    };
    // Une position mémorisée à droite d’un grand bureau peut cacher Fermer
    // même si la fenêtre tient sur le nouvel écran. Sur plusieurs écrans,
    // conserver le placement volontaire à cheval sur deux moniteurs.
    if let ([moniteur], Some(x), Some(y)) = (moniteurs.as_slice(), etat.x, etat.y) {
        let zone = moniteur.work_area();
        let Some((gauche, haut)) = placement_linux::position_visible(
            (x, y),
            placement_linux::taille_restauree((etat.width, etat.height), moniteur.scale_factor()),
            (zone.position.x, zone.position.y),
            (zone.size.width, zone.size.height),
        ) else {
            return true;
        };
        if (gauche, haut) != (x, y) {
            let _ = fenetre.set_position(tauri::PhysicalPosition::new(gauche, haut));
        }
        return false;
    }

    if moniteurs.is_empty() || moniteurs.iter().any(|moniteur| {
        let zone = moniteur.work_area();
        etat.width <= zone.size.width && etat.height <= zone.size.height
    }) {
        return false;
    }
    let (Some(x), Some(y)) = (etat.x, etat.y) else {
        return true;
    };
    let zones = moniteurs.iter().map(|moniteur| {
        let zone = moniteur.work_area();
        (zone.position.x, zone.position.y, zone.size.width, zone.size.height)
    });
    !placement_linux::couverte_par_les_ecrans((x, y), (etat.width, etat.height), zones)
}

/// Initialize Tauri plugins and setup
pub fn run() {
    let app = tauri::Builder::default()
        // B-1261 : en premier (exigence du plugin). Un second lancement ne
        // démarre rien : il rend la main à la fenêtre ouverte et se ferme.
        // Sans lui, chaque instance tuait le moteur de l'autre en boucle, et
        // fermer l'une éteignait le moteur partagé de l'autre.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(fenetre) = app.get_webview_window("main") {
                let _ = fenetre.unminimize();
                let _ = fenetre.show();
                let _ = fenetre.set_focus();
            }
        }))
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_fs::init())
        // Les dossiers choisis via le dialogue natif entrent dans la portée
        // fs. Sans persistance, cette autorisation disparaissait au prochain
        // démarrage et l'explorateur revenait silencieusement au home (B-318).
        .plugin(tauri_plugin_persisted_scope::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_mic_recorder::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        // Mémorise taille/position/maximisé entre les sessions
        // (.window-state.json dans app_config_dir). VISIBLE exclu : le show()
        // différé de 100 ms du setup reste seul maître de l'affichage.
        .plugin(
            tauri_plugin_window_state::Builder::default()
                .with_state_flags(
                    tauri_plugin_window_state::StateFlags::SIZE
                        | tauri_plugin_window_state::StateFlags::POSITION
                        | tauri_plugin_window_state::StateFlags::MAXIMIZED
                        | tauri_plugin_window_state::StateFlags::FULLSCREEN,
                )
                .build(),
        )
        .manage(SidecarState {
            child: Mutex::new(None),
            shutting_down: std::sync::atomic::AtomicBool::new(false),
            sidecar_termine: std::sync::atomic::AtomicBool::new(false),
            restart_attempts: std::sync::atomic::AtomicU32::new(0),
            generation_relance: std::sync::atomic::AtomicU64::new(0),
            verrou_relance: Mutex::new(()),
        })
        .manage(BackendPort(Mutex::new(BACKEND_PORT)))
        .setup(|app| {
            // Get main window
            if let Some(window) = app.get_webview_window("main") {
                #[cfg(target_os = "linux")]
                if let Err(erreur) = window.with_webview(|vue| {
                    reprise_linux::surveiller(&vue.inner());
                }) {
                    log_sidecar(&format!("Surveillance de l’affichage indisponible ({erreur})"));
                }

                // macOS: Make the title bar transparent
                #[cfg(target_os = "macos")]
                {
                    use tauri::TitleBarStyle;
                    let _ = window.set_title_bar_style(TitleBarStyle::Overlay);
                }

                // Au premier lancement, dimensionner et centrer la fenêtre.
                // Sous Linux, corriger la position restaurée avant de
                // redimensionner si aucun écran ne peut accueillir la fenêtre.
                let etat_fenetre = app
                    .path()
                    .app_config_dir()
                    .ok()
                    .map(|d| d.join(".window-state.json"));
                let ajuster_fenetre = !etat_fenetre.as_ref().is_some_and(|chemin| chemin.exists());
                #[cfg(target_os = "linux")]
                let ajuster_fenetre = ajuster_fenetre
                    || etat_fenetre
                        .as_deref()
                        .is_some_and(|chemin| ajuster_placement_restaure(chemin, &window));
                if ajuster_fenetre {
                    if let Ok(Some(monitor)) = window.current_monitor() {
                        let scale = monitor.scale_factor();
                        #[cfg(target_os = "linux")]
                        let zone = monitor.work_area();
                        #[cfg(target_os = "linux")]
                        let screen = zone.size.to_logical::<f64>(scale);
                        #[cfg(not(target_os = "linux"))]
                        let screen = monitor.size().to_logical::<f64>(scale);
                        let width = (screen.width * 0.86).clamp(900.0, 1480.0).min(screen.width);
                        let height = (screen.height * 0.88).clamp(660.0, 1040.0).min(screen.height);
                        let taille = tauri::LogicalSize::new(width, height);
                        let _ = window.set_size(taille);
                        #[cfg(target_os = "linux")]
                        {
                            // GTK actualise la taille après la requête.
                            // Calculer le centre à partir de la taille demandée.
                            let taille_physique = taille.to_physical::<u32>(scale);
                            let decalage_x = zone.size.width.saturating_sub(taille_physique.width) / 2;
                            let decalage_y = zone.size.height.saturating_sub(taille_physique.height) / 2;
                            let _ = window.set_position(tauri::PhysicalPosition::new(
                                zone.position.x.saturating_add(decalage_x as i32),
                                zone.position.y.saturating_add(decalage_y as i32),
                            ));
                        }
                        #[cfg(not(target_os = "linux"))]
                        let _ = window.center();
                    }
                }
                #[cfg(windows)]
                let _ = placement_windows::ajuster(&window, ajuster_fenetre);

                // Afficher la fenêtre rapidement.
                // F-09 (macOS) : réduit à 100ms (vs 300ms) car index.html contient
                // maintenant un spinner CSS natif qui s'affiche immédiatement,
                // supprimant le besoin d'un délai plus long pour masquer le flash blanc.
                // Sur Windows, le délai est aussi réduit (même bénéfice).
                let w = window.clone();
                std::thread::spawn(move || {
                    std::thread::sleep(std::time::Duration::from_millis(100));
                    let _ = w.show();
                    let _ = w.set_focus();
                });
            }

            // En release uniquement : lancer le sidecar backend
            // (extrait dans spawn_backend_sidecar pour permettre la relance
            // contrôlée après un crash - revue 0.40)
            #[cfg(not(debug_assertions))]
            spawn_backend_sidecar(app.handle());

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::greet,
            commands::ouvrir_pdf_facture,
            commands::ouvrir_dossier_livrables,
            commands::get_system_info,
            commands::get_backend_port,
            commands::get_session_token,
            commands::restart_backend,
            commands::prepare_backend_shutdown,
        ])
        .build(tauri::generate_context!())
        .expect("error while building THÉRÈSE");

    app.run(|app_handle, event| {
        // Revue 0.40 : dès qu'une sortie est demandée, marquer l'arrêt comme
        // volontaire pour que la fin du sidecar ne déclenche aucune relance.
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            app_handle
                .state::<SidecarState>()
                .shutting_down
                .store(true, std::sync::atomic::Ordering::SeqCst);
        }
        if let RunEvent::Exit = event {
            let state = app_handle.state::<SidecarState>();
            let mut guard = state.child.lock().unwrap();
            if let Some(child) = guard.take() {
                let pid = child.pid();
                let port = *app_handle.state::<BackendPort>().0.lock().unwrap();
                println!("[THÉRÈSE] Arrêt du sidecar backend (PID: {}, port: {})...", pid, port);
                log_sidecar(&format!("Arrêt du sidecar (PID: {}, port: {})", pid, port));

                // Étape 1 : Shutdown graceful via HTTP POST /api/shutdown
                match arret_moteur::demander(port) {
                    Ok(()) => log_sidecar("Arrêt accepté par le moteur"),
                    Err(motif) => log_sidecar(motif),
                }

                // Étape 2 : Attendre le shutdown graceful (uvicorn + lifespan cleanup)
                // BUG-077 : jusqu'à 5 s pour laisser Windows libérer les handles.
                // B-448 : mais on s'arrête dès que le backend a lâché son port,
                // au lieu de dormir cinq secondes quoi qu'il arrive.
                let debut = std::time::Instant::now();
                while backend_ecoute_encore(port)
                    && debut.elapsed() < std::time::Duration::from_secs(5)
                {
                    std::thread::sleep(std::time::Duration::from_millis(100));
                }
                // Revue COCO 0.67 : le port est lâché avant le nettoyage du
                // lifespan (MCP, bases, synchronisations). On attend la vraie
                // fin du processus, dans le même budget de cinq secondes.
                while !state
                    .sidecar_termine
                    .load(std::sync::atomic::Ordering::SeqCst)
                    && debut.elapsed() < std::time::Duration::from_secs(5)
                {
                    std::thread::sleep(std::time::Duration::from_millis(100));
                }
                log_sidecar(&format!(
                    "Shutdown graceful attendu {} ms (processus terminé : {})",
                    debut.elapsed().as_millis(),
                    state.sidecar_termine.load(std::sync::atomic::Ordering::SeqCst)
                ));

                // Étape 3 : Force kill si toujours vivant
                // B-667. Sur Mac, relever et arrêter les enfants tant que
                // le lanceur nous appartient encore. Après, ils changent de parent.
                #[cfg(target_os = "macos")]
                if !state.sidecar_termine.load(std::sync::atomic::Ordering::SeqCst) {
                    arret_mac::arreter_enfants(pid);
                }
                let _ = child.kill();
                log_sidecar("Force kill envoyé");

                // Étape 4 : Nettoyer les processus enfants orphelins
                // PyInstaller onefile = 2 process (bootloader + Python child)
                // child.kill() ne tue que le process direct, les enfants survivent
                #[cfg(all(unix, not(target_os = "macos")))]
                {
                    let _ = std::process::Command::new("pkill")
                        .args(["-9", "-P", &pid.to_string()])
                        .output();
                }
                #[cfg(windows)]
                {
                    // Kill par PID tree
                    let _ = std::process::Command::new("taskkill")
                        .args(["/T", "/F", "/PID", &pid.to_string()])
                        .stdin(std::process::Stdio::null())
                        .output();

                    // BUG-077 : attendre que Windows libère les file handles
                    std::thread::sleep(std::time::Duration::from_secs(2));

                    // B-547 : plus de `taskkill /IM backend.exe` : il tuait aussi le
                    // backend d'une seconde instance ou d'un dev en parallèle.
                    // L'arbre de PID (/T) couvre déjà les enfants du sidecar.
                }

                log_sidecar("Nettoyage terminé");
            }
        }
    });
}

#[cfg(test)]
mod tests_b1261 {
    use super::est_moteur_therese;

    #[test]
    fn les_moteurs_therese_sont_reconnus() {
        for ligne in [
            "/usr/lib/THERESE/binaries/backend-libs/backend --host 127.0.0.1 --port 17293",
            "/Applications/THERESE.app/Contents/MacOS/backend --host 127.0.0.1 --port 17293",
            "/Users/jo/Mes Apps/THERESE.app/Contents/MacOS/backend --host 127.0.0.1 --port 17293",
            "C:\\Program Files\\THERESE\\backend.exe --host 127.0.0.1 --port 17293",
            "/tmp/x/backend-x86_64-unknown-linux-gnu --port 17293 --host 127.0.0.1",
            "  /usr/lib/THERESE/binaries/backend-libs/backend --host 127.0.0.1 --port 17293  ",
        ] {
            assert!(est_moteur_therese(ligne), "{ligne}");
        }
    }

    #[test]
    fn rien_d_autre_n_est_vise() {
        for ligne in [
            // Le shell tué pendant la reproduction du 27/10/2026.
            "/bin/bash -c pgrep -f backend.*--host.*127.0.0.1 && curl http://127.0.0.1:17293/health",
            "python -m backend --host 127.0.0.1 --port 17293",
            "uvicorn backend.main:app --host 127.0.0.1 --port 8000",
            "/opt/autre/backend --host 127.0.0.1 --port 8000",
            "/opt/autre/backend --host 0.0.0.0 --port 17293",
            "/usr/bin/vim backend --host 127.0.0.1 --port 17293",
            "grep backend --host 127.0.0.1 --port 17293",
            "/opt/backendeur --host 127.0.0.1 --port 17293",
            "/usr/lib/THERESE/binaries/backend-libs/backend",
            "/usr/lib/THERESE/binaries/backend-libs/backend --host 127.0.0.1 --port 172930",
            "",
        ] {
            assert!(!est_moteur_therese(ligne), "{ligne}");
        }
    }
}
