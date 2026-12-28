import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { installLocalStorageStub } from '../../test/localStorage-stub';
import { AgentCatalog } from './AgentCatalog';

vi.mock('../../services/api/agents', () => ({
  getAgentProfiles: async () => [],
  getAgentConfig: async () => ({
    available_models: [
      { id: 'mistral-5-0-flash', name: '5 Flash', provider: 'mistral' },
      { id: 'mistral-large-4-0', name: 'Mistral Large 4.0', provider: 'mistral' },
    ],
  }),
}));

it.each(['mistral-large-4', 'mistral::mistral-large-4', 'mistral::mistral-large-4-0'])(
  'un seul Large dans le catalogue, même après un choix enregistré sous %s', async ancien => {
    installLocalStorageStub();
    localStorage.setItem('therese-agent-model', ancien);
    render(<AgentCatalog onSelectAgent={vi.fn()} />);
    const liste = await screen.findByLabelText('Modèle de l’agent');
    expect(liste).toHaveValue('mistral-large-4-0');
    expect(screen.getAllByRole('option')).toHaveLength(2);
  },
);
