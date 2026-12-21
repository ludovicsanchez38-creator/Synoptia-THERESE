import { expect, it } from 'vitest';
import { objetDeReponse } from './reponseCourriel';

it('ne répète pas « Re: » en répondant à une réponse', () => {
  expect(['Devis', 'Re: Devis', 'RE : Devis', 'Rebonds', null].map(objetDeReponse))
    .toEqual(['Re: Devis', 'Re: Devis', 'RE : Devis', 'Re: Rebonds', 'Re: ']);
});
