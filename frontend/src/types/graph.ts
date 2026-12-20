export type AbstractionLevel =
  | 'enterprise'
  | 'system'
  | 'program'
  | 'section'
  | 'paragraph'
  | 'variable';

export type NodeType =
  | 'Enterprise'
  | 'System'
  | 'Program'
  | 'Section'
  | 'Paragraph'
  | 'Variable'
  | 'File'
  | 'BusinessRule';

export interface GraphNode {
  id: string;
  label: string;
  nodeType: NodeType | string;
  properties: Record<string, unknown>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: string;
  properties: Record<string, unknown>;
}

export interface SubgraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
  truncated?: boolean;
  hasMore?: boolean;
  offset?: number;
  limit?: number;
  nextOffset?: number | null;
  nextCursor?: string | null;
  level?: string;
  programFilter?: string | null;
  systemFilter?: string | null;
  nodeTypesFilter?: string[];
  relTypesFilter?: string[];
}

export interface GroupClusterItem {
  id: string;
  key: string;
  label: string;
  groupBy: 'system' | 'program';
  nodeCount: number;
  programCount: number;
  unitCount: number;
  systemName?: string | null;
  sampleTypes: string[];
}

export interface GroupClustersResponse {
  groupBy: 'system' | 'program';
  offset: number;
  limit: number;
  hasMore: boolean;
  nextOffset: number | null;
  groups: GroupClusterItem[];
  clusterSubgraph: SubgraphResponse;
}

export interface GraphStats {
  totalNodes: number;
  totalEdges: number;
  isEmpty: boolean;
  nodesByType: Record<string, number>;
  edgesByType: Record<string, number>;
}

export interface RelatedEntity {
  relType: string;
  relProps: Record<string, unknown>;
  node: GraphNode;
}

export interface SourceSnippetLine {
  line: number;
  text: string;
}

export interface NodeDetails {
  node: GraphNode;
  outgoing: RelatedEntity[];
  incoming: RelatedEntity[];
  sourceSnippet: {
    file: string;
    lines: SourceSnippetLine[];
  } | null;
}

export interface HealthResponse {
  status: string;
  service: string;
  ai_provider: string;
  demoViewerEnabled?: boolean;
  neo4j: {
    connected: boolean;
    database: string;
    uri_scheme?: string;
    error?: string;
  };
}

export interface Neo4jConnectionInfo {
  connected: boolean;
  database: string;
  uri_scheme?: string;
  edition?: string;
  readAccessMode: string;
  readUser?: string;
  separateReadUser?: boolean;
  privilegeModel?: string;
  constraintsCount: number;
  labels: Array<{ label: string; count: number }>;
  relationshipTypes: Array<{ type: string; count: number }>;
  error?: string;
}

export type UserRole = 'viewer' | 'operator' | 'admin' | 'superadmin';

export interface AuthUser {
  username: string;
  displayName: string;
  role: UserRole;
  allowedProjects: string[];
  permissions: string[];
  email?: string | null;
  phone?: string | null;
  emailVerified?: boolean;
  phoneVerified?: boolean;
}

export interface CaptchaChallenge {
  captchaId: string;
  svg: string;
  expiresIn: number;
}

export interface RegistrationConfig {
  emailConfigured?: boolean;
  brevoConfigured?: boolean;
  smtpConfigured: boolean;
  smsConfigured: boolean;
  adminInviteConfigured: boolean;
  otpTtlSec?: number;
  otpMaxAttempts?: number;
  resendCooldownSec?: number;
  roles: UserRole[];
}

export interface DeliveryStatus {
  status: 'sent' | 'not_configured' | 'failed' | 'skipped';
  detail: string;
}

export interface SendVerificationResponse {
  verificationId: string;
  expiresIn: number;
  resendCooldownSec?: number;
  maxAttempts?: number;
  email: string;
  phone: string;
  emailDelivery: DeliveryStatus;
  smsDelivery: DeliveryStatus;
  localSandboxCode?: string | null;
}

export interface LoginResponse {
  accessToken: string;
  tokenType: string;
  expiresIn: number;
  user: AuthUser;
  welcomeEmail?: DeliveryStatus;
}

export interface AdminUserRecord extends AuthUser {
  disabled: boolean;
  createdAt: number;
  updatedAt: number;
}

export interface RoleDefinition {
  role: UserRole;
  permissions: string[];
}

export interface IngestJobRecord {
  jobId: string;
  origin: string;
  projectName: string;
  createdBy: string;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  stage: string;
  discoveredFiles: number;
  processedFiles: number;
  succeededFiles: number;
  failedFiles: number;
  skippedFiles: number;
  percent: number;
  currentFile?: string | null;
  cancelRequested: boolean;
  error?: string | null;
  result?: IngestResponse | null;
}

export interface IngestFileResult {
  file: string;
  relativePath?: string;
  language?: string;
  programId?: string;
  system?: string;
  origin?: string;
  status: 'ok' | 'error' | 'skipped';
  validationStatus?: string;
  error?: string;
  counts?: Record<string, number>;
  unsupportedConstructs?: Array<Record<string, unknown>>;
}

export interface IngestResponse {
  processed: number;
  succeeded: number;
  failed: number;
  skippedUnsupportedCount?: number;
  discoveredFiles?: number;
  copybooksFound?: number;
  origin?: string;
  repoUrl?: string;
  branch?: string;
  commit?: string;
  results: IngestFileResult[];
}

export interface ImpactedItem {
  node: GraphNode;
  distance: number;
  impactKind: 'direct' | 'indirect';
  direction: 'upstream' | 'downstream';
  paths: Array<{
    nodes: string[];
    relTypes: string[];
    evidence: Array<{
      relType: string;
      sourceFile?: string;
      startLine?: number;
      evidence?: string;
    }>;
  }>;
}

export interface ImpactResponse {
  target: GraphNode;
  direction: 'upstream' | 'downstream' | 'both';
  maxDepth: number;
  cycleDetected: boolean;
  truncated: boolean;
  directCount: number;
  indirectCount: number;
  upstream: ImpactedItem[];
  downstream: ImpactedItem[];
  subgraph: SubgraphResponse;
  disclaimer: string;
}

export interface AIQueryResponse {
  question: string;
  status: 'ok' | 'ambiguous' | 'unsupported' | 'insufficient_evidence' | 'ai_unavailable';
  intent: string;
  approvedTemplate: string;
  resolvedEntities: GraphNode[];
  answer: string;
  evidencePaths: Array<Record<string, unknown>>;
  citations: Array<{
    entity: string;
    nodeType: string;
    sourceFile?: string;
    startLine?: number;
    endLine?: number;
  }>;
  subgraph: SubgraphResponse;
  providerUsed: string;
  warning?: string | null;
}
