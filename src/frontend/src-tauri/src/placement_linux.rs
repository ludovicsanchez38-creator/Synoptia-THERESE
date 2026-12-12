//! Position physique d’une fenêtre restaurée sur les zones utiles du bureau.

/// Le greffon mémorise des pixels physiques. GTK impose au moins les
/// 800 × 600 pixels logiques de la fenêtre principale sur l’écran actuel.
pub(crate) fn taille_restauree((largeur, hauteur): (u32, u32), echelle: f64) -> (u32, u32) {
    (
        largeur.max((800.0 * echelle).round() as u32),
        hauteur.max((600.0 * echelle).round() as u32),
    )
}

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

/// Une fenêtre peut tenir à cheval sur plusieurs écrans. Dans chaque
/// bande horizontale délimitée par leurs bords, vérifier la continuité
/// de la surface utile, sans compter deux fois les écrans en miroir.
pub(crate) fn couverte_par_les_ecrans(
    (x, y): (i32, i32),
    (largeur, hauteur): (u32, u32),
    zones: impl Iterator<Item = (i32, i32, u32, u32)>,
) -> bool {
    let (x, y) = (i64::from(x), i64::from(y));
    let droite = x + i64::from(largeur);
    let bas = y + i64::from(hauteur);
    let mut bords = vec![y, bas];
    let mut ecrans = Vec::new();
    for (gauche, haut, l, h) in zones {
        let (gauche, haut) = (i64::from(gauche), i64::from(haut));
        let fin = haut + i64::from(h);
        if haut < bas && fin > y {
            bords.extend([haut.max(y), fin.min(bas)]);
            ecrans.push((gauche, gauche + i64::from(l), haut, fin));
        }
    }
    bords.sort_unstable();
    bords.dedup();
    ecrans.sort_unstable();
    bords.windows(2).all(|bande| {
        let mut couvert = x;
        for &(debut, fin, haut, bas) in &ecrans {
            if debut <= couvert && haut <= bande[0] && bas >= bande[1] {
                couvert = couvert.max(fin);
            }
        }
        couvert >= droite
    })
}

#[cfg(test)]
mod tests {
    use super::{couverte_par_les_ecrans, position_visible, taille_restauree};

    #[test]
    fn le_minimum_logique_suit_le_nouvel_ecran_sans_reduire_la_taille_memorisee() {
        for (echelle, attendu) in [(1.0, (1760, 840)), (1.25, (1560, 690)), (2.0, (960, 240))] {
            let taille = taille_restauree((800, 600), echelle);
            assert_eq!(position_visible((3000, 2000), taille, (0, 0), (2560, 1440)), Some(attendu));
        }
        assert_eq!(taille_restauree((1800, 900), 2.0), (1800, 1200));
        assert_eq!(taille_restauree((1800, 1300), 2.0), (1800, 1300));
    }

    #[test]
    fn deux_ecrans_jointifs_couvrent_la_fenetre_meme_avec_une_origine_negative() {
        let zones = [(0, 0, 1920, 1080), (-1920, 0, 1920, 1080)];
        let tient = |largeur| couverte_par_les_ecrans((-1820, 50), (largeur, 900), zones.into_iter());
        assert!(tient(3000));
        assert!(tient(3740));
        assert!(!tient(3741));
    }

    #[test]
    fn un_trou_ou_un_miroir_ne_fournit_pas_de_surface_utile() {
        let tient = |autre| couverte_par_les_ecrans(
            (100, 50), (3000, 900), [(0, 0, 1920, 1080), autre].into_iter(),
        );
        assert!(!tient((1921, 0, 1920, 1080)));
        assert!(!tient((1920, 51, 1920, 1080)));
        assert!(!tient((0, 0, 1920, 1080)));
        assert!(tient((1920, 50, 1920, 1080)));
    }

    #[test]
    fn trois_ecrans_en_mosaique_peuvent_couvrir_la_fenetre() {
        let zones = [(0, 0, 1920, 2160), (1920, 0, 1920, 1080), (1920, 1080, 1920, 1080)];
        assert!(couverte_par_les_ecrans((100, 50), (3000, 2000), zones.into_iter()));
    }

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
