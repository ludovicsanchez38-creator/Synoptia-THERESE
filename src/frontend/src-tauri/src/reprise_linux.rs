//! Le moteur peut être prêt alors que le processus de la page a disparu.
//! La décision et le message restent donc dans la fenêtre native.
use gtk::prelude::*;
use std::cell::{Cell, OnceCell};
use std::rc::Rc;
use webkit2gtk::{WebProcessTerminationReason as Motif, WebView, WebViewExt};

#[derive(Debug, PartialEq)]
enum Suite {
    Ignorer,
    Recharger,
    Proposer,
}

fn suite(motif: Motif, deja_relance: bool) -> Suite {
    match motif {
        Motif::TerminatedByApi => Suite::Ignorer,
        _ if deja_relance => Suite::Proposer,
        _ => Suite::Recharger,
    }
}

fn reouvrir(vue: &WebView, adresse: &OnceCell<gtk::glib::GString>) {
    if let Some(depart) = adresse.get() {
        vue.load_uri(depart);
    } else {
        vue.reload();
    }
}

pub(crate) fn surveiller(vue: &WebView) {
    // Avant la première page, WebKit n’a encore rien à recharger. Retenir
    // seulement l’adresse initiale de l’application, jamais les navigations.
    let adresse = Rc::new(OnceCell::new());
    let initiale = adresse.clone();
    let memoriser = move |web: &WebView| {
        if let Some(uri) = web.uri().filter(|u| !u.is_empty() && *u != "about:blank") {
            let _ = initiale.set(uri);
        }
    };
    memoriser(vue);
    vue.connect_load_changed(move |web, phase| {
        if phase == webkit2gtk::LoadEvent::Started {
            memoriser(web);
        }
    });
    // Une seule reprise automatique par fenêtre, même si la page disparaît
    // avant son premier chargement. Aucun redémarrage du moteur.
    let deja_relance = Cell::new(false);
    let avertissement = gtk::glib::WeakRef::<gtk::MessageDialog>::new();
    vue.connect_web_process_terminated(move |vue, motif| {
        if vue.in_destruction() || avertissement.upgrade().is_some() {
            return;
        }
        let Some(parent) = vue.toplevel().and_then(|w| w.downcast::<gtk::Window>().ok()) else {
            return;
        };
        match suite(motif, deja_relance.get()) {
            Suite::Ignorer => (),
            Suite::Recharger => {
                deja_relance.set(true);
                reouvrir(vue, &adresse);
            }
            Suite::Proposer => {
                let message = gtk::MessageDialog::new(
                    Some(&parent),
                    gtk::DialogFlags::MODAL | gtk::DialogFlags::DESTROY_WITH_PARENT,
                    gtk::MessageType::Warning,
                    gtk::ButtonsType::None,
                    "L’affichage de THÉRÈSE s’est arrêté à nouveau.",
                );
                message.add_button("Réessayer", gtk::ResponseType::Accept);
                message.set_default_response(gtk::ResponseType::Accept);
                avertissement.set(Some(&message));
                let faible = vue.downgrade();
                let adresse = adresse.clone();
                message.connect_response(move |dialogue, reponse| {
                    if reponse == gtk::ResponseType::Accept {
                        dialogue.close();
                        if let Some(vue) = faible.upgrade() {
                            reouvrir(&vue, &adresse);
                        }
                    }
                });
                message.show_all();
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn un_seul_rechargement_spontane() {
        for motif in [Motif::Crashed, Motif::ExceededMemoryLimit] {
            assert_eq!(suite(motif, false), Suite::Recharger);
            assert_eq!(suite(motif, true), Suite::Proposer);
        }
    }

    #[test]
    fn ne_pas_reouvrir_une_page_arretee_volontairement() {
        for deja_relance in [false, true] {
            assert_eq!(suite(Motif::TerminatedByApi, deja_relance), Suite::Ignorer);
        }
    }
}
