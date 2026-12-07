import { describe, expect, it } from 'vitest';
import { capabilities, capabilityGroups } from './CapabilityCenter';

describe('catalogue des capacités', () => {
  it('conserve les 31 capacités précédentes et ajoute quatre accès aux connexions', () => {
    // 0.91 : plus « Odoo, connecteur complet » (Ludo, carte val-2026-12-07-14, q2).
    expect(capabilities).toHaveLength(36);
  });

  it('utilise un identifiant unique pour chaque capacité', () => {
    const ids = capabilities.map((capability) => capability.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('préserve chaque capacité du catalogue et les nouveaux accès de la 0.88', () => {
    expect(capabilities.map((capability) => capability.id).sort()).toEqual([
      'actions',
      'agent-memory',
      'agents',
      'attention',
      'billing',
      'calculators',
      'calendar',
      'connecter-agenda',
      'connecter-gmail',
      'connecter-odoo',
      'connecter-odoo-complet',
      'connecter-outlook',
      'contacts-memory',
      'crm',
      'daily-brief',
      'decision-board',
      'deliverables',
      'document-workshop',
      'email',
      'files-rag',
      'images',
      'legal',
      'mcp',
      'office',
      'personalization',
      'privacy',
      'profile',
      'projects',
      'prompts-variables',
      'providers',
      'security',
      'skills-commands',
      'tasks',
      'usage',
      'voice',
      'web-research',
    ]);
  });

  it('rattache chaque capacité à une intention connue', () => {
    const groupIds = new Set(capabilityGroups.map((group) => group.id));
    expect(capabilityGroups).toHaveLength(6);

    for (const capability of capabilities) {
      expect(groupIds.has(capability.group)).toBe(true);
    }
  });

  it('donne à chaque capacité un parcours dédié ou un repli classique explicite', () => {
    for (const capability of capabilities) {
      expect(
        Boolean(capability.scenario) !== Boolean(capability.destination),
        `${capability.id} doit avoir exactement une destination`,
      ).toBe(true);
    }
  });

  it('n’envoie pas au chat les capacités qui exigent encore un raccord déterministe', () => {
    const pending = capabilities
      .filter((capability) => capability.destination?.kind === 'pending')
      .map((capability) => capability.id)
      .sort();
    const chatHandoffs = capabilities
      .filter((capability) => capability.destination?.kind === 'prompt')
      .map((capability) => capability.id)
      .sort();

    expect(capabilities.find(c => c.id === 'agent-memory')?.destination).toEqual({ kind: 'view', view: 'agent_memory' });
    expect(pending).toEqual([]);
    expect(chatHandoffs).toEqual(['legal', 'web-research']);
    expect(capabilities.find(c => c.id === 'skills-commands')?.destination).toEqual({ kind: 'competences' });
    expect(capabilities.find((capability) => capability.id === 'voice')?.destination?.kind).toBe('voice');
    expect(capabilities.find((capability) => capability.id === 'images')?.destination).toEqual({ kind: 'images' });
    expect(capabilities.find((capability) => capability.id === 'calculators')?.destination).toEqual({ kind: 'calculator' });
    expect(capabilities.find((capability) => capability.id === 'deliverables')?.destination).toEqual({ kind: 'deliverables' });
    expect(capabilities.find((capability) => capability.id === 'personalization')?.destination).toEqual({ kind: 'action', action: 'settings.open', settingsTab: 'advanced' });
  });

  it('range les accès de connexion dans leurs groupes fonctionnels', () => {
    const counts = Object.fromEntries(
      capabilityGroups.map((group) => [
        group.id,
        capabilities.filter((capability) => capability.group === group.id).length,
      ]),
    );

    expect(counts).toEqual({
      organize: 9,
      business: 7,
      create: 5,
      decide: 5,
      automate: 4,
      control: 6,
    });
  });
});
