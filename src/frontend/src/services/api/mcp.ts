/**
 * THÉRÈSE v2 - MCP API Module
 *
 * Model Context Protocol - Gestion des serveurs et outils MCP.
 */

import { request } from './core';

export type MCPServerStatus = 'stopped' | 'starting' | 'running' | 'error';

export interface MCPTool {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  server_id: string;
  server_name?: string;
}

export interface MCPServer {
  id: string;
  name: string;
  command: string;
  args: string[];
  env: Record<string, string>;
  enabled: boolean;
  status: MCPServerStatus;
  tools: MCPTool[];
  error: string | null;
  /** Lot odoo3 : phrase lisible d'un refus connu (la trace reste dans `error`). */
  aide?: string | null;
  /** Lot odoo3 : l'utilisateur Odoo lu au contrôle de connexion. */
  connecte_en_tant_que?: string | null;
  created_at: string;
}

export interface MCPServerCreate {
  name: string;
  command: string;
  args?: string[];
  env?: Record<string, string>;
  enabled?: boolean;
}

export interface MCPPreset {
  id: string;
  name: string;
  description: string;
  category?: string;
  popular?: boolean;
  url?: string;
  risk_level?: 'low' | 'medium' | 'high';
  risk_warning?: string;
  command: string;
  args: string[];
  env_required?: string[];
  /** Ce qu'il faut côté service avant de saisir les réglages (Odoo : module « MCP Server »). */
  prerequis?: string;
  /** Ce qu'il faut vérifier quand le connecteur ne démarre pas, à la place de la trace technique. */
  aide_demarrage?: string;
  /** Lot odoo3 : un choix dans la fenêtre (Odoo avec ou sans le module). */
  variantes?: MCPPresetVariante[];
  installed: boolean;
}

export interface MCPPresetVariante {
  id: string;
  libelle: string;
  /** Ce que ce choix change, en une phrase. */
  explication?: string;
  env_required: string[];
  prerequis?: string;
  /** Ce que THÉRÈSE verra avec ces réglages, avant la clé. */
  droits?: string;
  /** Le risque de ce choix, à la place de celui du préréglage dans la fenêtre. */
  risk_warning?: string;
}

export interface MCPStatus {
  total_servers: number;
  running_servers: number;
  total_tools: number;
  servers: Record<string, {
    name: string;
    status: MCPServerStatus;
    tools_count: number;
  }>;
}

export interface ToolCallResult {
  tool_name: string;
  server_id: string;
  success: boolean;
  result: unknown;
  error: string | null;
  execution_time_ms: number;
}

// MCP Servers
export async function listMCPServers(signal?: AbortSignal): Promise<MCPServer[]> {
  return request<MCPServer[]>('/api/mcp/servers', { signal });
}

export async function createMCPServer(server: MCPServerCreate): Promise<MCPServer> {
  return request<MCPServer>('/api/mcp/servers', {
    method: 'POST',
    body: JSON.stringify(server),
  });
}

export async function getMCPServer(serverId: string): Promise<MCPServer> {
  return request<MCPServer>(`/api/mcp/servers/${serverId}`);
}

export function lireAccesFichiers(serverId: string, signal: AbortSignal) {
  return request<{ etat: 'verifie' | 'a_verifier' | 'arrete' | 'inconnu'; dossier: string | null }>(
    `/api/mcp/servers/${encodeURIComponent(serverId)}/access`, { signal },
  );
}

export async function updateMCPServer(
  serverId: string,
  updates: Partial<MCPServerCreate>
): Promise<MCPServer> {
  return request<MCPServer>(`/api/mcp/servers/${serverId}`, {
    method: 'PUT',
    body: JSON.stringify(updates),
  });
}

export async function deleteMCPServer(serverId: string): Promise<void> {
  await request<{ deleted: boolean }>(`/api/mcp/servers/${serverId}`, {
    method: 'DELETE',
  });
}

/**
 * B-1473 : un premier démarrage télécharge le serveur (npx, uvx) ; le moteur
 * attend jusqu'à 150 s (initialize 90 s, liste des outils 60 s). Le client
 * ne coupe pas avant lui.
 */
const DELAI_DEMARRAGE_MS = 180_000;

export async function startMCPServer(serverId: string): Promise<MCPServer> {
  return request<MCPServer>(`/api/mcp/servers/${serverId}/start`, {
    method: 'POST',
    timeoutMs: DELAI_DEMARRAGE_MS,
  });
}

export async function stopMCPServer(serverId: string): Promise<MCPServer> {
  return request<MCPServer>(`/api/mcp/servers/${serverId}/stop`, {
    method: 'POST',
  });
}

export async function restartMCPServer(serverId: string): Promise<MCPServer> {
  return request<MCPServer>(`/api/mcp/servers/${serverId}/restart`, {
    method: 'POST',
    timeoutMs: DELAI_DEMARRAGE_MS,
  });
}

// MCP Tools
export async function listMCPTools(): Promise<MCPTool[]> {
  return request<MCPTool[]>('/api/mcp/tools');
}

export async function callMCPTool(
  toolName: string,
  args: Record<string, unknown> = {},
  serverId?: string
): Promise<ToolCallResult> {
  return request<ToolCallResult>('/api/mcp/tools/call', {
    method: 'POST',
    body: JSON.stringify({ tool_name: toolName, arguments: args, server_id: serverId }),
  });
}

// MCP Status
export async function getMCPStatus(signal?: AbortSignal): Promise<MCPStatus> {
  return request<MCPStatus>('/api/mcp/status', { signal });
}

// MCP Presets
export async function listMCPPresets(signal?: AbortSignal): Promise<MCPPreset[]> {
  return request<MCPPreset[]>('/api/mcp/presets', { signal });
}

// BUG-083 : Verification des prerequis systeme (npx, python, etc.)
export interface MCPRequirementsCheck {
  /** B-1473 : `aide` dit quoi installer pour que la commande existe. */
  commands: Record<string, { available: boolean; path: string | null; aide?: string }>;
  all_satisfied: boolean;
  help_message: string | null;
}

export async function checkMCPPresetRequirements(): Promise<MCPRequirementsCheck> {
  return request<MCPRequirementsCheck>('/api/mcp/presets/check-requirements');
}

export async function installMCPPreset(
  presetId: string,
  env?: Record<string, string>,
  variante?: string,
): Promise<MCPServer> {
  const suite = variante ? `?variante=${encodeURIComponent(variante)}` : '';
  return request<MCPServer>(`/api/mcp/presets/${presetId}/install${suite}`, {
    method: 'POST',
    body: JSON.stringify(env || {}),
    timeoutMs: DELAI_DEMARRAGE_MS,
  });
}
