import type {
  AIQueryResponse,
  AbstractionLevel,
  GraphNode,
  GraphStats,
  GroupClustersResponse,
  HealthResponse,
  ImpactResponse,
  IngestResponse,
  Neo4jConnectionInfo,
  NodeDetails,
  SubgraphResponse,
} from '../types/graph';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') || '';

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

async function requestJson<T>(path: string, init?: RequestInit, timeoutMs = 30000): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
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
      throw new Error(formatApiErrorDetail(data, res.status));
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
  ) => {
    const params = new URLSearchParams({ level, limit: String(limit), offset: String(offset) });
    if (programId) params.set('program_id', programId);
    if (systemId) params.set('system_id', systemId);
    return requestJson<SubgraphResponse>(`/api/graph/overview?${params.toString()}`);
  },
  groups: (groupBy: 'system' | 'program', limit = 80, offset = 0) => {
    const params = new URLSearchParams({ group_by: groupBy, limit: String(limit), offset: String(offset) });
    return requestJson<GroupClustersResponse>(`/api/graph/groups?${params.toString()}`);
  },
  search: (q: string, nodeTypes?: string[], limit = 30, systemId?: string) => {
    const params = new URLSearchParams({ q, limit: String(limit) });
    nodeTypes?.forEach((t) => params.append('node_types', t));
    if (systemId) params.set('system_id', systemId);
    return requestJson<{ query: string; results: GraphNode[] }>(`/api/graph/search?${params.toString()}`);
  },
  expand: (nodeId: string, limit = 50, offset = 0) =>
    requestJson<SubgraphResponse>(`/api/graph/expand/${encodeURIComponent(nodeId)}?limit=${limit}&offset=${offset}`),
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
    files: FileList | File[],
    systemName?: string,
    ingestKey?: string,
    origin: 'upload' | 'folder' = 'upload',
  ) => {
    const form = new FormData();
    Array.from(files).forEach((f) => {
      form.append('files', f);
      const webkitRel = (f as File & { webkitRelativePath?: string }).webkitRelativePath;
      form.append('relative_paths', webkitRel && webkitRel.length > 0 ? webkitRel : f.name);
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
};
