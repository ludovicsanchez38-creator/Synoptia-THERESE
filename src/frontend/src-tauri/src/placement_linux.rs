//! Position physique d’une fenêtre restaurée sur un bureau à un seul écran.

/// Conserver les deux coordonnées tant qu’elles conviennent. Si la fenêtre ne
/// tient pas, laisser le dimensionnement initial calculer sa taille et son centre.
pub(crate) fn position_visible(
    (x, y): (i32, i32),
    (largeur, hauteur): (u32, u32),
    (gauche, haut): (i32, i32),
    (largeur_utile, hauteur_utile): (u32, u32),
) -> Option<(i32, i32)> {
    let marge_x = largeur_utile.checked_sub(largeur)?;
    let marge_y = hauteur_utile.checked_sub(hauteur)?;
    Some((
        x.clamp(gauche, gauche.saturating_add_unsigned(marge_x)),
        y.clamp(haut, haut.saturating_add_unsigned(marge_y)),
    ))
}

#[cfg(test)]
mod tests {
    use super::position_visible;

    #[test]
    fn le_bord_droit_redevient_accessible_sans_deplacer_la_fenetre_en_hauteur() {
        let origine = (550, 152);
        let taille = (800, 600);
        assert_eq!(position_visible(origine, taille, (0, 0), (1024, 768)), Some((224, 152)));
        assert_eq!(position_visible(origine, taille, (0, 0), (1366, 768)), Some(origine));
    }

    #[test]
    fn respecte_le_panneau_du_bureau_et_les_coordonnees_negatives() {
        let zone = (-1024, 28);
        let taille = (800, 600);
        assert_eq!(position_visible((-1050, 0), taille, zone, (1024, 740)), Some(zone));
        assert_eq!(position_visible((-900, 200), taille, zone, (1024, 740)), Some((-900, 168)));
        assert_eq!(position_visible((12, 48), taille, zone, taille), Some(zone));
    }

    #[test]
    fn une_taille_excessive_garde_le_redimensionnement_initial() {
        assert_eq!(position_visible((0, 0), (1238, 792), (0, 0), (1024, 768)), None);
        assert_eq!(position_visible((0, 0), (800, 601), (0, 0), (800, 600)), None);
    }
}
