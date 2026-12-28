//! Sous Windows le minimum porte sur l'intérieur. Le cadre et la barre
//! des tâches doivent encore tenir, y compris au retour d'un grand écran.

type Taille = (u32, u32);

fn taille_utile(interieur: Taille, exterieur: Taille, zone: Taille) -> Option<Taille> {
    let largeur = zone.0.checked_sub(exterieur.0.checked_sub(interieur.0)?)?;
    let hauteur = zone.1.checked_sub(exterieur.1.checked_sub(interieur.1)?)?;
    let taille = (largeur.min(interieur.0), hauteur.min(interieur.1));
    (taille != interieur && taille.0 > 0 && taille.1 > 0).then_some(taille)
}

#[cfg(windows)]
pub(crate) fn ajuster(fenetre: &tauri::WebviewWindow, premier: bool) -> tauri::Result<()> {
    // Garder le plein écran et les placements volontaires à cheval sur deux écrans.
    if fenetre.is_fullscreen()? || (!premier && fenetre.available_monitors()?.len() > 1) {
        return Ok(());
    }
    let Some(moniteur) = fenetre.current_monitor()? else {
        return Ok(());
    };
    let zone = moniteur.work_area();
    let interieur = fenetre.inner_size()?;
    let exterieur = fenetre.outer_size()?;
    let Some((largeur, hauteur)) = taille_utile(
        (interieur.width, interieur.height),
        (exterieur.width, exterieur.height),
        (zone.size.width, zone.size.height),
    ) else {
        return Ok(());
    };

    let taille = tauri::PhysicalSize::new(largeur, hauteur);
    let logique = taille.to_logical::<f64>(moniteur.scale_factor());
    let agrandie = fenetre.is_maximized()?;
    if logique.width < 800.0 || logique.height < 600.0 {
        fenetre.set_min_size(Some(tauri::LogicalSize::new(
            logique.width.min(800.0),
            logique.height.min(600.0),
        )))?;
        // Modifier le minimum rétablit la fenêtre dans sa taille normale.
        if agrandie {
            return fenetre.maximize();
        }
    }
    if !agrandie {
        fenetre.set_size(taille)?;
        // Le centrage Windows peut exclure l’ombre. Garder la même mesure
        // extérieure que pour la réduction, même si la barre est en haut.
        let dx = (zone.size.width - (exterieur.width - interieur.width + largeur)) / 2;
        let dy = (zone.size.height - (exterieur.height - interieur.height + hauteur)) / 2;
        fenetre.set_position(tauri::PhysicalPosition::new(
            zone.position.x.saturating_add_unsigned(dx),
            zone.position.y.saturating_add_unsigned(dy),
        ))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::taille_utile;

    #[test]
    fn portable_1366_par_768_a_125_et_150_pour_cent() {
        assert_eq!(
            taille_utile((1175, 768), (1195, 816), (1366, 708)),
            Some((1175, 660))
        );
        assert_eq!(
            taille_utile((1350, 900), (1374, 960), (1366, 696)),
            Some((1342, 636))
        );
    }

    #[test]
    fn reprise_depuis_un_grand_ecran() {
        assert_eq!(
            taille_utile((1700, 920), (1724, 980), (1366, 696)),
            Some((1342, 636))
        );
    }

    #[test]
    fn garder_une_fenetre_qui_tient_ou_des_mesures_inexploitables() {
        assert_eq!(taille_utile((940, 528), (960, 576), (1366, 708)), None);
        assert_eq!(taille_utile((940, 528), (960, 576), (1366, 0)), None);
        assert_eq!(taille_utile((940, 528), (960, 0), (1366, 708)), None);
    }
}
