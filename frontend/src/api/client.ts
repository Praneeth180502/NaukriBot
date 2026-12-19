export interface JobItem {
  id: number;
  title: string;
  company: string;
  location: string;
  experience?: string;
  required_skills?: string[];
  scores?: {
    final: number | null;
    resume_match?: number | null;
    skill_match?: number | null;
    location_match?: number | null;
    experience_match?: number | null;
    company_reputation?: number | null;
  };
  final_score?: number | null;
  apply_url: string;
  source?: string;
  discovered_at: string | null;
}

export interface AppliedJobItem {
  id?: number;
  job_id?: number;
  title?: string;
  company?: string;
  location?: string;
  status?: string;
  applied_at?: string;
  apply_url?: string;
  final_score?: number | null;
}

export interface SkillGapItem {
  skill: string;
  jobs_requiring: number;
}

export interface AppliedJobsResponse {
  summary?: Record<string, any>;
  jobs: AppliedJobItem[];
}

export interface ModelAuditLog {
  timestamp: string;
  task: string;
  provider: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  cost_usd: number;
  success: boolean;
  error?: string | null;
}

export interface HourlySummaryItem {
  timestamp: string;
  window_hours: number;
  summary: string;
  provider: string;
  model: string;
  tokens_used: number;
  latency_ms: number;
  discovered_count: number;
  applied_count: number;
}

export interface CacheStats {
  total_hits: number;
  total_misses: number;
  hit_rate_pct: number;
  miss_rate_pct: number;
  time_saved_ms: number;
  llm_calls_avoided: number;
  tokens_saved: number;
  embeddings_reused: number;
  duplicate_jobs_avoided: number;
  namespaces: Record<string, { hits: number; misses: number; hit_rate_pct: number; miss_rate_pct: number }>;
  stored_entries?: Record<string, number>;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export const api = {
  getHealth: () => fetchJson<{ status: string; app: string; version: string }>('/health'),
  getStats: () => fetchJson<Record<string, any>>('/stats'),
  getJobs: (limit = 50) => fetchJson<JobItem[]>(`/jobs?limit=${limit}`),
  getAppliedJobs: () => fetchJson<AppliedJobsResponse>('/applied-jobs?limit=300'),
  getSkillGaps: (limit = 24) => fetchJson<SkillGapItem[]>(`/skillgaps?limit=${limit}`),
  getModelAudit: () => fetchJson<Record<string, any>>('/audit/models'),
  getModelLogs: (limit = 50) => fetchJson<ModelAuditLog[]>(`/audit/models/logs?limit=${limit}`),
  getCacheStats: () => fetchJson<CacheStats>('/cache/stats'),
  invalidateCache: (namespace?: string) =>
    fetchJson<{ removed: number }>(`/cache/invalidate${namespace ? `?namespace=${encodeURIComponent(namespace)}` : ''}`, {
      method: 'POST',
    }),
  getHourlySummaries: (limit = 5) => fetchJson<HourlySummaryItem[]>(`/summaries/hourly?limit=${limit}`),
  generateHourlySummary: (hours = 1) =>
    fetchJson<HourlySummaryItem>(`/summaries/hourly/generate?hours=${hours}`, { method: 'POST' }),
};
