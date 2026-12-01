import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { getAgentConfig, getAgentStatus } from '../../services/api/agents';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

vi.mock('../../services/api/agents', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../services/api/agents')>(),
  getAgentConfig: vi.fn(),
  getAgentStatus: vi.fn(),
  listAgentTasks: vi.fn(async () => ({ tasks: [], total: 0 })),
}));

it('relit les modèles et le dépôt après enregistrement des réglages Agents (BUG-149)', async () => {
  const config = {
    katia_enabled: true,
    zezette_enabled: true,
    katia_model: 'ancien-modèle-katia',
    zezette_model: 'ancien-modèle-zézette',
    available_models: [],
  };
  const statut = {
    git_available: true,
    repo_detected: null,
    active_tasks: 0,
    katia_ready: true,
    zezette_ready: true,
  };
  vi.mocked(getAgentConfig).mockResolvedValue(config);
  vi.mocked(getAgentStatus).mockResolvedValue(statut);
  window.history.replaceState({}, '', '/?interface=conversation-canvas&scenario=atelier');
  useNavigationStore.setState({ activeView: 'chat', history: [] });
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  usePanelStore.getState().closeSettings();
  render(<ConversationCanvasPrototype />);
  const avant = within(await screen.findByTestId('atelier-preflight'));
  expect(avant.getByText('ancien-modèle-katia')).toBeInTheDocument();
  expect(avant.getByText('Branche inconnue · état inconnu')).toBeInTheDocument();
  const consigne = 'Prépare le plan de vérification du carnet de commandes.';
  fireEvent.change(screen.getByLabelText('Mission à confier'), { target: { value: consigne } });

  const lecturesAvant = vi.mocked(getAgentConfig).mock.calls.length;
  act(() => usePanelStore.getState().openSettings('agents'));
  expect(getAgentConfig).toHaveBeenCalledTimes(lecturesAvant);
  vi.mocked(getAgentConfig).mockResolvedValue({
    ...config,
    katia_model: 'modele-openrouter-katia',
    zezette_model: 'modele-openrouter-zezette',
    source_path: '/depot-fictif',
  });
  vi.mocked(getAgentStatus).mockResolvedValue({
    ...statut,
    repo_detected: true,
    repo_path: '/depot-fictif',
    current_branch: 'main',
    working_tree_clean: true,
  });
  act(() => {
    window.dispatchEvent(new Event('therese:agents-config-updated'));
    usePanelStore.getState().closeSettings();
  });

  const apres = within(await screen.findByTestId('atelier-preflight'));
  expect(await apres.findByText('modele-openrouter-katia')).toBeInTheDocument();
  expect(apres.getByText('modele-openrouter-zezette')).toBeInTheDocument();
  expect(apres.getByText('/depot-fictif')).toBeInTheDocument();
  expect(apres.getByText('main · dépôt propre')).toBeInTheDocument();
  expect(screen.getByLabelText('Mission à confier')).toHaveValue(consigne);

  fireEvent.click(screen.getByRole('button', { name: 'Préparer la mission' }));
  expect(screen.getByTestId('atelier-confirmation')).toHaveTextContent('modele-openrouter-katia');
  vi.mocked(getAgentConfig).mockResolvedValue({
    ...config,
    katia_model: 'nouveau-modele-katia',
    zezette_model: 'modele-openrouter-zezette',
    source_path: '/depot-fictif',
  });
  act(() => window.dispatchEvent(new Event('therese:agents-config-updated')));

  expect(await screen.findByText('nouveau-modele-katia', { exact: true })).toBeInTheDocument();
  expect(screen.queryByTestId('atelier-confirmation')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Mission à confier')).toHaveValue(consigne);
  fireEvent.click(screen.getByRole('button', { name: 'Préparer la mission' }));
  expect(screen.getByTestId('atelier-confirmation')).toHaveTextContent('nouveau-modele-katia');
});
