import { API_BASE, apiDelete, apiGet, apiPatch, apiPost } from "./client";

export interface Revision {
  rev: number;
  label: string;
  tool: string;
  operation: string;
  params: Record<string, unknown>;
  size_bytes: number;
  created_at: string;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  tags: string[];
  is_builtin: boolean;
  seed_slug: string | null;
  current_rev: number;
  created_at: string;
  updated_at: string;
  revisions?: Revision[];
  /** Open Inkscape working copy (only on GET /projects/:id; undefined elsewhere). */
  edit?: EditStatus | null;
}

export interface EditStatus {
  path: string;
  base_rev: number;
  opened_at: string;
  /** Saved in Inkscape since it was opened. */
  modified: boolean;
  reused?: boolean;
}

export interface QuickAction {
  id: string;
  label: string;
  group: string;
  description: string;
  tool: string;
  operation: string;
  params: Record<string, unknown>;
}

export interface ApplyResult {
  success: boolean;
  /** True when element counts or canvas size changed (bytes always differ). */
  changed?: boolean;
  diff?: {
    elements: Record<string, number>;
    canvas: Record<string, [string | null, string | null]>;
  };
  error?: string;
  project: Project;
}

const base = "/api/depot/projects";

export const projectsApi = {
  list: () => apiGet<Project[]>(base),
  get: (id: string) => apiGet<Project>(`${base}/${id}`),
  create: (body: {
    name: string;
    description?: string;
    tags?: string[];
    svg?: string;
  }) => apiPost<Project>(base, body),
  update: (
    id: string,
    body: Partial<Pick<Project, "name" | "description" | "tags">>,
  ) => apiPatch<Project>(`${base}/${id}`, body),
  remove: (id: string) => apiDelete<{ success: boolean }>(`${base}/${id}`),
  duplicate: (id: string, name?: string) =>
    apiPost<Project>(`${base}/${id}/duplicate`, { name }),
  apply: (
    id: string,
    body: {
      tool: string;
      operation: string;
      params?: Record<string, unknown>;
      label?: string;
    },
  ) => apiPost<ApplyResult>(`${base}/${id}/apply`, body),
  revert: (id: string, rev: number) =>
    apiPost<Project>(`${base}/${id}/revert`, { rev }),
  quickActions: () => apiGet<QuickAction[]>(`${base}/quick-actions`),
  /** Opens the Inkscape app on a working copy (same machine as the server only). */
  openInInkscape: (id: string) =>
    apiPost<{ success: boolean; edit: EditStatus }>(`${base}/${id}/open`),
  commitEdit: (id: string) => apiPost<ApplyResult>(`${base}/${id}/edit/commit`),
  discardEdit: (id: string) =>
    apiDelete<{ success: boolean; discarded: boolean }>(`${base}/${id}/edit`),

  /** Revision files never change, so `rev` + `current_rev` make a stable cache key. */
  svgUrl: (p: Pick<Project, "id" | "current_rev">, rev?: number) =>
    `${API_BASE}${base}/${p.id}/svg?rev=${rev ?? p.current_rev}`,
  downloadUrl: (p: Pick<Project, "id" | "current_rev">, rev?: number) =>
    `${API_BASE}${base}/${p.id}/svg?rev=${rev ?? p.current_rev}&download=true`,
};
