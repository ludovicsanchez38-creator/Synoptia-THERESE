import { libelleDuFournisseur } from '../../lib/libellesFournisseurs';

/** Texte validé le 22 décembre, partagé par la case et la relecture. */
export function TexteAccord({ services }: { services: string[] }) {
  const noms = [...new Set(services.map(libelleDuFournisseur))];
  const destination = new Intl.ListFormat('fr').format(noms);
  const forfait = services.some(id => id === 'chatgpt' || id.startsWith('chatgpt-'));

  return (
    <div className="text-sm">
      <p id="security-consent-titre" className="text-text font-medium">
        J'accepte que THÉRÈSE envoie mes demandes à {destination}
      </p>{' '}
      <div id="security-consent-details" className="mt-2 space-y-2 text-text-muted">
        <p><strong className="text-text">Ce qui part avec chaque message</strong> : ta demande, le fil de la conversation, ton profil et tes consignes s'ils sont remplis, et ce que THÉRÈSE lit pour te répondre (mails, fiches contacts, factures, agenda, tâches). Il y aura donc des informations sur tes clients.</p>{' '}
        <p><strong className="text-text">Ce qui demande un autre accord, la première fois</strong> : le contenu de tes documents, tes fiches mémoire, ta voix, les images.</p>{' '}
        <p><strong className="text-text">Ce qui ne part jamais</strong> : les mots de passe et les clés que tu enregistres dans THÉRÈSE. N'en écris pas dans la conversation.</p>{' '}
        <p>Tes clients te confient leurs informations : n'envoie pas celles que la loi ou un contrat t'interdit de confier à un prestataire, comme un dossier médical.</p>{' '}
        <p>Tu peux retirer cet accord dans Paramètres, Sécurité et confidentialité.</p>
        {forfait && (
          <p className="border-t border-border pt-2">
            <strong className="text-text">Avec le forfait ChatGPT</strong>, OpenAI reçoit du texte, y compris le texte extrait de tes documents si tu l’as autorisé. Ce forfait fonctionne sans accès direct aux outils de messagerie, de contacts, de facturation, d’agenda ou de tâches.
          </p>
        )}
      </div>
    </div>
  );
}
