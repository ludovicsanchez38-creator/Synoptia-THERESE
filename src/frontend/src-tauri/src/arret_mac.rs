//! B-667. Le lanceur PyInstaller et le moteur sont deux processus distincts.
//! Dès que le lanceur disparaît, le moteur est réattribué à un autre parent.

fn enfants(table: &str, application: u32, lanceur: u32) -> Vec<u32> {
    let mut reconnu = false;
    let mut directs = Vec::new();
    for ligne in table.lines() {
        let mut champs = ligne.split_whitespace();
        let (Some(pid), Some(parent), None) = (champs.next(), champs.next(), champs.next()) else {
            continue;
        };
        let (Ok(pid), Ok(parent)) = (pid.parse::<u32>(), parent.parse::<u32>()) else {
            continue;
        };
        if pid == lanceur && parent == application {
            reconnu = true;
        }
        if parent == lanceur && pid > 1 && pid != application && pid != lanceur {
            directs.push(pid);
        }
    }
    if reconnu { directs } else { Vec::new() }
}

#[cfg(target_os = "macos")]
pub(crate) fn arreter_enfants(lanceur: u32) {
    // Une seule photographie, sans lire les arguments des processus.
    let Ok(sortie) = std::process::Command::new("/bin/ps")
        .args(["-axo", "pid=,ppid="])
        .output()
    else {
        return;
    };
    if !sortie.status.success() {
        return;
    }
    let table = String::from_utf8_lossy(&sortie.stdout);
    for pid in enfants(&table, std::process::id(), lanceur) {
        let _ = std::process::Command::new("/bin/kill")
            .args(["-9", &pid.to_string()])
            .output();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn seulement_les_enfants_directs_de_notre_lanceur() {
        let table = " 18  14\n 19  18\n 14  11\n 77  2\n 24  14";
        assert_eq!(enfants(table, 11, 14), vec![18, 24]);
        assert!(enfants(table, 11, 18).is_empty());
    }

    #[test]
    fn lanceur_deja_parti_ou_reutilise() {
        for table in ["", "18 14", "14 77\n18 14", "14 11 autre\n18 14"] {
            assert!(enfants(table, 11, 14).is_empty());
        }
    }

    #[test]
    fn ne_jamais_viser_le_systeme_le_lanceur_ou_la_fenetre() {
        let table = "14 11\n0 14\n1 14\n-1 14\n14 14\n11 14\n12 14 invalide";
        assert!(enfants(table, 11, 14).is_empty());
    }
}
