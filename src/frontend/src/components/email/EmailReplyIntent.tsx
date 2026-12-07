import { useCallback, useEffect, useId, useState, type Dispatch, type SetStateAction } from 'react';
import { getVoiceLocalPreference, getVoiceLocalStatus } from '../../services/api/voice';
import { VoiceDictationButton } from '../chat/VoiceDictationButton';
import { Textarea } from '../ui/Textarea';

interface EmailReplyIntentProps {
  value: string;
  onChange: Dispatch<SetStateAction<string>>;
  onDictationBusy: (busy: boolean) => void;
  disabled: boolean;
  /** 0.91 : le même champ sert au nouveau mail, avec son propre libellé. */
  libelle?: string;
  exemple?: string;
}

export function EmailReplyIntent({
  value, onChange, onDictationBusy, disabled,
  libelle = 'Ce que je veux répondre',
  exemple = 'Facultatif. Par exemple : proposer un rendez-vous jeudi.',
}: EmailReplyIntentProps) {
  const id = useId();
  const [microDisponible, setMicroDisponible] = useState(false);
  const [erreurDictée, setErreurDictée] = useState<string | null>(null);

  useEffect(() => {
    if (getVoiceLocalPreference() === false) return;
    let actif = true;
    void getVoiceLocalStatus().then(statut => {
      if (actif) setMicroDisponible(statut.ready && getVoiceLocalPreference() !== false);
    }).catch(() => {});
    return () => { actif = false; };
  }, []);

  const ajouterDictée = useCallback((texte: string) => {
    setErreurDictée(null);
    onChange(consigne => [consigne.trim(), texte.trim()].filter(Boolean).join('\n'));
  }, [onChange]);

  return (
    <div className="mb-4 space-y-1.5">
      <label htmlFor={id} className="block text-sm font-semibold text-text">{libelle}</label>
      <div className="flex items-start gap-2">
        <Textarea
          id={id}
          data-dialog-autofocus
          value={value}
          onChange={event => onChange(event.target.value)}
          rows={3}
          disabled={disabled}
          placeholder={exemple}
        />
        {microDisponible && (
          <VoiceDictationButton
            localOnly
            onTranscript={ajouterDictée}
            onError={setErreurDictée}
            onBusyChange={onDictationBusy}
            disabled={disabled}
            testId="email-intent-micro"
          />
        )}
      </div>
      {erreurDictée && <p role="alert" className="text-sm text-error">{erreurDictée}</p>}
    </div>
  );
}
