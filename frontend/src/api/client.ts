import type {
  AIQueryResponse,
  AbstractionLevel,
  GraphNode,
  GraphStats,
  HealthResponse,
  ImpactResponse,
  IngestResponse,
  Neo4jConnectionInfo,
  NodeDetails,
  SubgraphResponse,
} from '../types/graph';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') || '';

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
      const msg =
        (data as { detail?: string; error?: string } | null)?.detail ||
        (data as { error?: string } | null)?.error ||
        `Request failed with status ${res.status}`;
      throw new Error(msg);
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
  stats: () => requestJson<GraphStats>('/api/graph/stats'),
  overview: (level: AbstractionLevel, limit = 140, programId?: string | null) => {
    const params = new URLSearchParams({ level, limit: String(limit) });
    if (programId) params.set('program_id', programId);
    return requestJson<SubgraphResponse>(`/api/graph/overview?${params.toString()}`);
  },
  search: (q: string, nodeTypes?: string[], limit = 30) => {
    const params = new URLSearchParams({ q, limit: String(limit) });
    nodeTypes?.forEach((t) => params.append('node_types', t));
    return requestJson<{ query: string; results: GraphNode[] }>(`/api/graph/search?${params.toString()}`);
  },
  expand: (nodeId: string, limit = 50) =>
    requestJson<SubgraphResponse>(`/api/graph/expand/${encodeURIComponent(nodeId)}?limit=${limit}`),
  nodeDetails: (nodeId: string) =>
    requestJson<NodeDetails>(`/api/graph/node/${encodeURIComponent(nodeId)}`),
  ingestSamples: (ingestKey?: string) =>
    requestJson<IngestResponse>(
      '/api/ingest/samples',
      {
        method: 'POST',
        headers: ingestKey ? { 'X-Ingest-Key': ingestKey } : undefined,
      },
      60000,
    ),
  ingestFiles: (files: FileList | File[], systemName?: string, ingestKey?: string) => {
    const form = new FormData();
    Array.from(files).forEach((f) => form.append('files', f));
    if (systemName) form.append('system_name', systemName);
    return requestJson<IngestResponse>(
      '/api/ingest/files',
      {
        method: 'POST',
        body: form,
        headers: ingestKey ? { 'X-Ingest-Key': ingestKey } : undefined,
      },
      90000,
    );
  },
  impact: (nodeId: string, direction: 'upstream' | 'downstream' | 'both' = 'both', maxDepth = 4) => {
    const params = new URLSearchParams({ direction, max_depth: String(maxDepth) });
    return requestJson<ImpactResponse>(
      `/api/impact/${encodeURIComponent(nodeId)}?${params.toString()}`,
    );
  },
  askAI: (question: string) =>
    requestJson<AIQueryResponse>(
      '/api/ai/query',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
      },
      60000,
    ),
};
