/**
 * THÉRÈSE v2 - Tasks API Module
 *
 * Gestion des tâches utilisateur.
 */

import { API_BASE, apiFetch } from './core';

export interface Task {
  id: string;
  title: string;
  description: string | null;
  status: 'todo' | 'in_progress' | 'done' | 'cancelled';
  priority: 'low' | 'medium' | 'high' | 'urgent';
  due_date: string | null;
  project_id: string | null;
  /** P-134 : la personne concernée (relance, rappel). */
  contact_id?: string | null;
  tags: string[] | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CreateTaskRequest {
  title: string;
  description?: string;
  status?: string;
  priority?: string;
  due_date?: string;
  project_id?: string;
  contact_id?: string;
  tags?: string[];
}

export interface UpdateTaskRequest {
  title?: string;
  /** Un champ facultatif transmis à null est effacé. */
  description?: string | null;
  status?: string;
  priority?: string;
  due_date?: string | null;
  /** P-150 : null détache la tâche du projet. */
  project_id?: string | null;
  /** null retire la personne liée. */
  contact_id?: string | null;
  tags?: string[] | null;
}

/**
 * Plafond d'une page de tâches (borne haute de la route, `le=1000`). La vue
 * Tâches demande une seule page : au plafond, elle dit que sa liste est
 * peut-être incomplète (revue P-148, constat 10 ; passe 2, constat 4).
 */
export const PLAFOND_TACHES = 1000;

export async function listTasks(params?: {
  status?: string;
  priority?: string;
  project_id?: string;
  limit?: number;
  offset?: number;
}): Promise<Task[]> {
  const queryParams = new URLSearchParams();
  if (params?.status) queryParams.set('status', params.status);
  if (params?.priority) queryParams.set('priority', params.priority);
  if (params?.project_id) queryParams.set('project_id', params.project_id);
  // Revue adversariale US-016 : le backend pagine désormais (défaut 200).
  // Sans limit explicite, les tâches au-delà disparaissaient de l'UI sans
  // indicateur. 1000 = plafond API, palliatif honnête en attendant une
  // vraie pagination dans TasksPanel.
  queryParams.set('limit', String(params?.limit ?? PLAFOND_TACHES));
  if (params?.offset) queryParams.set('offset', String(params.offset));

  const response = await apiFetch(`${API_BASE}/api/tasks?${queryParams}`);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || data.message || `Erreur ${response.status}`);
  }
  return response.json();
}

export async function getTask(taskId: string): Promise<Task> {
  const response = await apiFetch(`${API_BASE}/api/tasks/${taskId}`);
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function createTask(req: CreateTaskRequest): Promise<Task> {
  const response = await apiFetch(`${API_BASE}/api/tasks`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function updateTask(taskId: string, req: UpdateTaskRequest): Promise<Task> {
  const response = await apiFetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function deleteTask(taskId: string): Promise<any> {
  const response = await apiFetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: 'DELETE',
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function completeTask(taskId: string): Promise<Task> {
  const response = await apiFetch(`${API_BASE}/api/tasks/${taskId}/complete`, {
    method: 'PATCH',
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}

export async function uncompleteTask(taskId: string): Promise<Task> {
  const response = await apiFetch(`${API_BASE}/api/tasks/${taskId}/uncomplete`, {
    method: 'PATCH',
  });
  if (!response.ok) { const d = await response.json().catch(() => ({})); throw new Error(d.detail || d.message || `Erreur ${response.status}`); }
  return response.json();
}
