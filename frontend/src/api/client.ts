import type {
  AIQueryResponse,
  AbstractionLevel,
  AdminUserRecord,
  AuthUser,
  CaptchaChallenge,
  GraphNode,
  GraphStats,
  GroupClustersResponse,
  HealthResponse,
  ImpactResponse,
  IngestJobRecord,
  IngestResponse,
  LoginResponse,
  Neo4jConnectionInfo,
  NodeDetails,
  RegistrationConfig,
  RoleDefinition,
  SendVerificationResponse,
  SubgraphResponse,
  UserRole,
} from '../types/graph';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') || '';
export const AUTH_TOKEN_STORAGE_KEY = 'cognivex-auth-token';

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage failures in restricted browser environments
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function formatApiErrorDetail(data: unknown, status: number): string {
  const rec = data as { detail?: unknown; error?: string } | null;
  const detail = rec?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object' && 'msg' in item) {
          const obj = item as { loc?: unknown[]; msg?: unknown };
          const field = Array.isArray(obj.loc) ? String(obj.loc[obj.loc.length - 1] ?? '') : '';
          return field ? `${field}: ${String(obj.msg)}` : String(obj.msg);
        }
        return JSON.stringify(item);
      })
      .join('; ');
  }
  if (rec?.error && typeof rec.error === 'string') return rec.error;
  return `Request failed with status ${status}`;
}

let unauthorizedHandler: (() => void) | null = null;

export function registerUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

async function requestJson<T>(path: string, init?: RequestInit, timeoutMs = 30000): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const token = getAuthToken();
    const headers = new Headers(init?.headers ?? undefined);
    if (token && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${token}`);
    }
    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
    });
    const text = await res.text();
    let data: unknown = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text || `HTTP ${res.status}` };
    }
    if (!res.ok) {
      if (res.status === 401 && path !== '/api/auth/login') {
        unauthorizedHandler?.();
      }
      throw new ApiError(formatApiErrorDetail(data, res.status), res.status);
    }
    return data as T;
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error('Request timed out while waiting for backend response.');
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
  }
}

export const api = {
  health: () => requestJson<HealthResponse>('/api/health', undefined, 8000),
  connection: () => requestJson<Neo4jConnectionInfo>('/api/graph/connection', undefined, 8000),
  stats: (project?: string) =>
    requestJson<GraphStats>(project ? `/api/graph/stats?project=${encodeURIComponent(project)}` : '/api/graph/stats'),
  overview: (
    level: AbstractionLevel,
    limit = 140,
    programId?: string | null,
    offset = 0,
    systemId?: string | null,
    nodeTypes?: string[],
    relTypes?: string[],
    cursor?: string | null,
  ) => {
    const params = new URLSearchParams({ level, limit: String(limit), offset: String(offset) });
    if (programId) params.set('program_id', programId);
    if (systemId) params.set('system_id', systemId);
    if (cursor) params.set('cursor', cursor);
    nodeTypes?.forEach((t) => params.append('node_types', t));
    relTypes?.forEach((r) => params.append('rel_types', r));
    return requestJson<SubgraphResponse>(`/api/graph/overview?${params.toString()}`);
  },
  groups: (
    groupBy: 'system' | 'program',
    limit = 80,
    offset = 0,
    systemId?: string | null,
    nodeTypes?: string[],
    relTypes?: string[],
    includeSubgraph = true,
  ) => {
    const params = new URLSearchParams({ group_by: groupBy, limit: String(limit), offset: String(offset) });
    if (systemId) params.set('system_id', systemId);
    if (!includeSubgraph) params.set('include_subgraph', 'false');
    nodeTypes?.forEach((t) => params.append('node_types', t));
    relTypes?.forEach((r) => params.append('rel_types', r));
    return requestJson<GroupClustersResponse>(`/api/graph/groups?${params.toString()}`);
  },
  search: (q: string, nodeTypes?: string[], limit = 30, systemId?: string) => {
    const params = new URLSearchParams({ q, limit: String(limit) });
    nodeTypes?.forEach((t) => params.append('node_types', t));
    if (systemId) params.set('system_id', systemId);
    return requestJson<{ query: string; results: GraphNode[] }>(`/api/graph/search?${params.toString()}`);
  },
  expand: (
    nodeId: string,
    limit = 50,
    offset = 0,
    nodeTypes?: string[],
    relTypes?: string[],
    cursor?: string | null,
  ) => {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (cursor) params.set('cursor', cursor);
    nodeTypes?.forEach((t) => params.append('node_types', t));
    relTypes?.forEach((r) => params.append('rel_types', r));
    return requestJson<SubgraphResponse>(`/api/graph/expand/${encodeURIComponent(nodeId)}?${params.toString()}`);
  },
  nodeDetails: (nodeId: string) =>
    requestJson<NodeDetails>(`/api/graph/node/${encodeURIComponent(nodeId)}`),
  ingestSamples: (ingestKey?: string, includeSchemas = true) => {
    const form = new FormData();
    form.append('include_schemas', String(includeSchemas));
    return requestJson<IngestResponse>(
      '/api/ingest/samples',
      {
        method: 'POST',
        body: form,
        headers: ingestKey ? { 'X-Ingest-Key': ingestKey } : undefined,
      },
      60000,
    );
  },
  ingestFiles: (
    files: FileList | Array<File | { file: File; relativePath?: string }>,
    systemName?: string,
    ingestKey?: string,
    origin: 'upload' | 'folder' = 'upload',
  ) => {
    const form = new FormData();
    Array.from(files).forEach((entry) => {
      const file = entry instanceof File ? entry : entry.file;
      const customRel = entry instanceof File ? undefined : entry.relativePath;
      form.append('files', file);
      const webkitRel = (file as File & { webkitRelativePath?: string }).webkitRelativePath;
      const resolvedRel = customRel && customRel.length > 0 ? customRel : webkitRel && webkitRel.length > 0 ? webkitRel : file.name;
      form.append('relative_paths', resolvedRel);
    });
    if (systemName) form.append('system_name', systemName);
    form.append('origin', origin);
    return requestJson<IngestResponse>(
      '/api/ingest/files',
      {
        method: 'POST',
        body: form,
        headers: ingestKey ? { 'X-Ingest-Key': ingestKey } : undefined,
      },
      120000,
    );
  },
  ingestZip: (file: File, systemName?: string, ingestKey?: string) => {
    const form = new FormData();
    form.append('file', file);
    if (systemName) form.append('system_name', systemName);
    return requestJson<IngestResponse>(
      '/api/ingest/zip',
      {
        method: 'POST',
        body: form,
        headers: ingestKey ? { 'X-Ingest-Key': ingestKey } : undefined,
      },
      180000,
    );
  },
  ingestGithub: (
    payload: {
      repo_url: string;
      branch?: string;
      system_name?: string;
      access_token?: string;
    },
    ingestKey?: string,
  ) =>
    requestJson<IngestResponse>(
      '/api/ingest/github',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(ingestKey ? { 'X-Ingest-Key': ingestKey } : {}),
        },
        body: JSON.stringify(payload),
      },
      180000,
    ),
  ingestMariadb: (
    payload: {
      host: string;
      port: number;
      user: string;
      password: string;
      database: string;
      system_name?: string;
    },
    ingestKey?: string,
  ) =>
    requestJson<IngestResponse>(
      '/api/ingest/mariadb',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(ingestKey ? { 'X-Ingest-Key': ingestKey } : {}),
        },
        body: JSON.stringify(payload),
      },
      60000,
    ),
  impact: (nodeId: string, direction: 'upstream' | 'downstream' | 'both' = 'both', maxDepth = 4) => {
    const params = new URLSearchParams({ direction, max_depth: String(maxDepth) });
    return requestJson<ImpactResponse>(
      `/api/impact/${encodeURIComponent(nodeId)}?${params.toString()}`,
    );
  },
  askAI: (question: string, project?: string) =>
    requestJson<AIQueryResponse>(
      '/api/ai/query',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(project ? { question, project } : { question }),
      },
      75000,
    ),
  login: async (username: string, password: string): Promise<LoginResponse> => {
    const res = await requestJson<LoginResponse>('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });
    setAuthToken(res.accessToken);
    return res;
  },
  getCaptcha: () => requestJson<CaptchaChallenge>('/api/auth/captcha', undefined, 8000),
  registrationConfig: () => requestJson<RegistrationConfig>('/api/auth/registration-config', undefined, 8000),
  sendVerification: (payload: {
    username: string;
    email: string;
    phone: string;
    role: UserRole;
    password: string;
    confirm_password: string;
    captcha_id: string;
    captcha_answer: string;
    accepted_terms: boolean;
    admin_invite_code?: string;
  }) =>
    requestJson<SendVerificationResponse>('/api/auth/send-verification', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  resendVerification: (payload: {
    verification_id: string;
    username: string;
    email: string;
    phone: string;
    role: UserRole;
    display_name?: string;
    admin_invite_code?: string;
  }) =>
    requestJson<SendVerificationResponse>('/api/auth/resend-verification', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  registerAccount: async (payload: {
    verification_id: string;
    verification_code: string;
    username: string;
    display_name?: string;
    email: string;
    phone: string;
    role: UserRole;
    password: string;
    confirm_password: string;
    accepted_terms: boolean;
    admin_invite_code?: string;
  }): Promise<LoginResponse> => {
    const res = await requestJson<LoginResponse>('/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    setAuthToken(res.accessToken);
    return res;
  },
  demoLogin: async (): Promise<LoginResponse> => {
    const res = await requestJson<LoginResponse>('/api/auth/demo', { method: 'POST' });
    setAuthToken(res.accessToken);
    return res;
  },
  logout: async () => {
    try {
      return await requestJson<{ status: string; username: string }>('/api/auth/logout', {
        method: 'POST',
      });
    } finally {
      setAuthToken(null);
    }
  },
  me: () => requestJson<{ user: AuthUser }>('/api/auth/me', undefined, 8000),
  changePassword: async (currentPassword: string, newPassword: string) => {
    const res = await requestJson<{ status: string; accessToken: string; user: AuthUser }>(
      '/api/auth/change-password',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      },
    );
    setAuthToken(res.accessToken);
    return res;
  },
  adminRoles: () => requestJson<{ roles: RoleDefinition[] }>('/api/admin/roles'),
  adminListUsers: () => requestJson<{ users: AdminUserRecord[] }>('/api/admin/users'),
  adminCreateUser: (payload: {
    username: string;
    display_name: string;
    role: UserRole;
    password: string;
    allowed_projects: string[];
  }) =>
    requestJson<{ user: AdminUserRecord }>('/api/admin/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  adminUpdateUser: (
    username: string,
    payload: {
      display_name?: string;
      role?: UserRole;
      allowed_projects?: string[];
      disabled?: boolean;
      password?: string;
    },
  ) =>
    requestJson<{ user: AdminUserRecord }>(`/api/admin/users/${encodeURIComponent(username)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  adminDeleteUser: (username: string) =>
    requestJson<{ username: string; status: string }>(`/api/admin/users/${encodeURIComponent(username)}`, {
      method: 'DELETE',
    }),
  adminConnection: () => requestJson<Neo4jConnectionInfo>('/api/admin/connection', undefined, 8000),
  adminMigrateCobol: () =>
    requestJson<{ status: string; migrated: number }>('/api/admin/migrate-cobol', { method: 'POST' }),
  submitZipJob: (file: File, systemName?: string, ingestKey?: string) => {
    const form = new FormData();
    form.append('file', file);
    if (systemName) form.append('system_name', systemName);
    return requestJson<IngestJobRecord>(
      '/api/ingest/jobs/zip',
      {
        method: 'POST',
        body: form,
        headers: ingestKey ? { 'X-Ingest-Key': ingestKey } : undefined,
      },
      60000,
    );
  },
  submitGithubJob: (
    payload: {
      repo_url: string;
      branch?: string;
      system_name?: string;
      access_token?: string;
    },
    ingestKey?: string,
  ) =>
    requestJson<IngestJobRecord>(
      '/api/ingest/jobs/github',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(ingestKey ? { 'X-Ingest-Key': ingestKey } : {}),
        },
        body: JSON.stringify(payload),
      },
      30000,
    ),
  getIngestJob: (jobId: string) =>
    requestJson<IngestJobRecord>(`/api/ingest/jobs/${encodeURIComponent(jobId)}`, undefined, 10000),
  cancelIngestJob: (jobId: string, ingestKey?: string) =>
    requestJson<IngestJobRecord>(
      `/api/ingest/jobs/${encodeURIComponent(jobId)}/cancel`,
      {
        method: 'POST',
        headers: ingestKey ? { 'X-Ingest-Key': ingestKey } : undefined,
      },
      10000,
    ),
  platformOverview: () =>
    requestJson<{
      totalUsers: number;
      countsByRole: Record<string, number>;
      companies: Array<{ company: string; admins: number; operators: number; viewers: number; total: number }>;
    }>('/api/admin/overview', undefined, 8000),
  collabListLinks: () =>
    requestJson<{
      links: Array<{
        id: string;
        admin_username: string;
        operator_username?: string;
        status: string;
        invite_token?: string | null;
        created_at: number;
        updated_at: number;
      }>;
    }>('/api/collab/links'),
  collabRequestLink: (operator_username: string) =>
    requestJson<{ link: { id: string; status: string; invite_token?: string | null } }>('/api/collab/links/request', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ operator_username }),
    }),
  collabAcceptLink: (payload: { link_id?: string; invite_token?: string }) =>
    requestJson<{ link: { id: string; status: string } }>('/api/collab/links/accept', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  collabDeclineLink: (linkId: string) =>
    requestJson<{ id: string; status: string }>(`/api/collab/links/${encodeURIComponent(linkId)}/decline`, {
      method: 'POST',
    }),
  collabRevokeLink: (operatorUsername: string) =>
    requestJson<{ operatorUsername: string; status: string }>(
      `/api/collab/links/${encodeURIComponent(operatorUsername)}/revoke`,
      { method: 'POST' },
    ),
  collabListShares: () =>
    requestJson<{
      shares: Array<{ token: string; nodeId: string; nodeLabel: string; projectName: string; revoked: boolean; createdAt: number }>;
    }>('/api/collab/shares'),
  collabCreateShare: (payload: { node_id: string; node_label: string; project_name?: string }) =>
    requestJson<{ share: { token: string; nodeId: string; nodeLabel: string } }>('/api/collab/shares', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  collabRevokeShare: (token: string) =>
    requestJson<{ token: string; revoked: boolean }>(`/api/collab/shares/${encodeURIComponent(token)}/revoke`, {
      method: 'POST',
    }),
  collabGetNodeNote: (nodeId: string) =>
    requestJson<{ nodeId: string; note: string }>(`/api/collab/nodes/${encodeURIComponent(nodeId)}/note`),
  collabSaveNodeNote: (nodeId: string, note: string, project_name?: string) =>
    requestJson<{ nodeId: string; note: string }>(`/api/collab/nodes/${encodeURIComponent(nodeId)}/note`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ note, project_name }),
    }),
  collabGetActivity: () =>
    requestJson<{
      events: Array<{ id: string; actor: string; role: string; action: string; target: string; silent: boolean; createdAt: number }>;
    }>('/api/collab/activity'),
  collabExportActivity: () =>
    requestJson<{ admin: string; count: number; integritySha256: string; events: Array<Record<string, unknown>> }>(
      '/api/collab/activity/export',
    ),
};
