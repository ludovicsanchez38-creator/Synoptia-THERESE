use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::time::Duration;

fn requete(port: u16, jeton: &str) -> Option<String> {
    // Le moteur écrit un jeton de session en base64 URL sans remplissage.
    if jeton.is_empty()
        || !jeton.bytes().all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'))
    {
        return None;
    }
    Some(format!(
        "POST /api/shutdown HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-Therese-Token: {jeton}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
    ))
}

fn confirme(mut flux: impl Read) -> bool {
    let mut debut = [0; 13];
    flux.read_exact(&mut debut).is_ok()
        && matches!(&debut, b"HTTP/1.1 200 " | b"HTTP/1.0 200 ")
}

/// US-005. Même demande depuis la fenêtre et la mise à jour. Aucun renvoi
/// vers une autre adresse et aucun jeton dans un journal ou un message IPC.
pub(crate) fn demander(port: u16) -> Result<(), &'static str> {
    let jeton = crate::commands::get_session_token().map_err(|_| "Session indisponible")?;
    let demande = requete(port, &jeton).ok_or("Session invalide")?;
    let adresse = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    let delai = Duration::from_secs(2);
    let mut flux = TcpStream::connect_timeout(&adresse, delai).map_err(|_| "Moteur injoignable")?;
    flux.set_write_timeout(Some(delai)).map_err(|_| "Délai indisponible")?;
    flux.set_read_timeout(Some(delai)).map_err(|_| "Délai indisponible")?;
    flux.write_all(demande.as_bytes()).map_err(|_| "Échec de la demande d’arrêt")?;
    if !confirme(flux) {
        return Err("Arrêt non confirmé");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn le_jeton_est_uniquement_dans_son_entete() {
        let demande = requete(18274, "session_fictive-1").unwrap();
        assert_eq!(demande.matches("session_fictive-1").count(), 1);
        assert!(demande.starts_with("POST /api/shutdown HTTP/1.1\r\nHost: 127.0.0.1:18274\r\n"));
        assert!(demande.contains("\r\nX-Therese-Token: session_fictive-1\r\n"));
        assert!(demande.ends_with("\r\n\r\n"));
        for invalide in ["", " ", "session\r\ninvalide"] {
            assert!(requete(18274, invalide).is_none());
        }
    }

    #[test]
    fn un_refus_ou_une_coupure_ne_confirment_pas_l_arret() {
        assert!(confirme("HTTP/1.1 200 OK".as_bytes()));
        for refuse in ["", "HTTP/1.1 20", "HTTP/1.1 401 ", "HTTP/1.1 503 ", "HTTP/1.1 302 "] {
            assert!(!confirme(refuse.as_bytes()));
        }
    }
}
