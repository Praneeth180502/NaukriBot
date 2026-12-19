import { useEffect, useState } from 'react';
import {
  Activity,
  Briefcase,
  CheckCircle2,
  Cpu,
  Database,
  ExternalLink,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import { api, type AppliedJobItem, type CacheStats, type JobItem, type ModelAuditLog } from './api/client';

type Tab = 'jobs' | 'applied' | 'audit' | 'cache';

export function App() {
  const [tab, setTab] = useState<Tab>('jobs');
  const [loading, setLoading] = useState(true);
  const [stats, setStats] = useState<Record<string, any>>({});
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [applied, setApplied] = useState<AppliedJobItem[]>([]);
  const [audit, setAudit] = useState<Record<string, any>>({});
  const [modelLogs, setModelLogs] = useState<ModelAuditLog[]>([]);
  const [cacheStats, setCacheStats] = useState<CacheStats | null>(null);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [s, j, ap, au, ml, cs] = await Promise.all([
        api.getStats().catch(() => ({})),
        api.getJobs(50).catch(() => []),
        api.getAppliedJobs().catch(() => []),
        api.getModelAudit().catch(() => ({})),
        api.getModelLogs(50).catch(() => []),
        api.getCacheStats().catch(() => null),
      ]);
      setStats(s);
      setJobs(Array.isArray(j) ? j : []);
      const appliedList = Array.isArray(ap) ? ap : (ap as any)?.jobs ?? (ap as any)?.applications ?? [];
      setApplied(appliedList);
      setAudit(au);
      setModelLogs(Array.isArray(ml) ? ml : []);
      setCacheStats(cs);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleClearCache = async (ns?: string) => {
    await api.invalidateCache(ns);
    const cs = await api.getCacheStats().catch(() => null);
    setCacheStats(cs);
  };

  const today = audit?.today ?? {};
  const quotas = audit?.quota_status ?? {};

  return (
    <div className="min-h-screen bg-[#09090f] text-zinc-100 selection:bg-cyan-500/30 selection:text-cyan-200">
      <header className="border-b border-zinc-800/80 bg-[#101018]/90 backdrop-blur sticky top-0 z-10">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex items-center justify-between">
          <div>
            <h1 className="text-xl font-bold bg-gradient-to-r from-cyan-300 via-teal-200 to-amber-300 bg-clip-text text-transparent tracking-tight">
              NaukriBot Dashboard
            </h1>
            <p className="text-xs text-zinc-400">Autonomous Job Hunter, Resume Tailor &amp; Model Audit</p>
          </div>
          <button
            onClick={loadAll}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-cyan-500 to-teal-500 hover:from-cyan-400 hover:to-teal-400 text-xs font-semibold text-zinc-950 shadow-lg shadow-cyan-500/20 transition cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        <nav className="max-w-7xl mx-auto px-4 sm:px-6 flex gap-6 text-sm border-t border-zinc-800/60">
          {[
            { id: 'jobs', label: 'Jobs & Overview', icon: Briefcase },
            { id: 'applied', label: `Applied (${applied.length})`, icon: CheckCircle2 },
            { id: 'audit', label: 'AI Model Audit', icon: Cpu },
            { id: 'cache', label: 'Cache & Performance', icon: Database },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id as Tab)}
              className={`py-3 border-b-2 flex items-center gap-2 font-medium transition cursor-pointer ${tab === id
                ? 'border-cyan-400 text-cyan-300'
                : 'border-transparent text-zinc-400 hover:text-zinc-200'
                }`}
            >
              <Icon className="w-4 h-4" />
              {label}
            </button>
          ))}
        </nav>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
        {tab === 'jobs' && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <StatCard label="Total Discovered" value={stats.total_jobs_tracked ?? jobs.length} />
              <StatCard label="Applied Jobs" value={stats.applications?.applied ?? applied.length} />
              <StatCard label="Scored / Alerts" value={`${stats.scored_jobs ?? 0} / ${stats.alerts_sent ?? 0}`} />
              <StatCard
                label="Cache Hit Rate"
                value={`${cacheStats?.hit_rate_pct ?? 0}%`}
              />
            </div>

            <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
                <h2 className="font-semibold text-white">Recent Matched Jobs</h2>
                <span className="text-xs text-slate-400">{jobs.length} shown</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-800/60 text-slate-400 uppercase">
                    <tr>
                      <th className="py-3 px-4">Title</th>
                      <th className="py-3 px-4">Company</th>
                      <th className="py-3 px-4">Location</th>
                      <th className="py-3 px-4 text-right">Score</th>
                      <th className="py-3 px-4 text-right">Link</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {jobs.map((j) => (
                      <tr key={j.id} className="hover:bg-slate-800/30">
                        <td className="py-3 px-4 font-medium text-slate-200">{j.title}</td>
                        <td className="py-3 px-4 text-slate-300">{j.company}</td>
                        <td className="py-3 px-4 text-slate-400">{j.location}</td>
                        <td className="py-3 px-4 text-right font-mono text-emerald-400">
                          {j.final_score != null ? `${j.final_score.toFixed(1)}%` : '—'}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <a
                            href={j.apply_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-indigo-400 hover:text-indigo-300"
                          >
                            Open <ExternalLink className="w-3 h-3" />
                          </a>
                        </td>
                      </tr>
                    ))}
                    {jobs.length === 0 && (
                      <tr>
                        <td colSpan={5} className="py-8 text-center text-slate-500">
                          No jobs recorded yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}

        {tab === 'applied' && (
          <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-800">
              <h2 className="font-semibold text-white">Applied Jobs</h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-800/60 text-slate-400 uppercase">
                  <tr>
                    <th className="py-3 px-4">Title</th>
                    <th className="py-3 px-4">Company</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Applied At</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {applied.map((a, idx) => (
                    <tr key={a.id ?? idx} className="hover:bg-slate-800/30">
                      <td className="py-3 px-4 font-medium text-slate-200">{a.title ?? '—'}</td>
                      <td className="py-3 px-4 text-slate-300">{a.company ?? '—'}</td>
                      <td className="py-3 px-4">
                        <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          {a.status ?? 'applied'}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-slate-400 font-mono">{a.applied_at ?? '—'}</td>
                    </tr>
                  ))}
                  {applied.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-8 text-center text-slate-500">
                        No applications recorded yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'audit' && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <ProviderCard
                title="Google Gemini 2.0 Flash"
                title="Google Gemini 3.8 Flash"
                rpd={`${quotas.gemini?.requests_today ?? 0} / ${quotas.gemini?.daily_limit ?? 1500}`}
                promptTokens={today.by_provider?.gemini?.prompt_tokens ?? 0}
                compTokens={today.by_provider?.gemini?.completion_tokens ?? 0}
                cost={today.by_provider?.gemini?.cost_usd ?? 0}
              />
              <ProviderCard
                title="Groq Llama 3.1 8B Instant"
                title="Groq GPT-OSS 20B"
                rpd={`${quotas.groq?.requests_today ?? 0} / ${quotas.groq?.daily_limit ?? 14400}`}
                promptTokens={today.by_provider?.groq?.prompt_tokens ?? 0}
                compTokens={today.by_provider?.groq?.completion_tokens ?? 0}
                cost={today.by_provider?.groq?.cost_usd ?? 0}
              />
            </div>

            <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
                <h2 className="font-semibold text-white">Live Model Call Audit Log</h2>
                <code className="text-[11px] text-slate-400">data/logs/model_credit_audit.jsonl</code>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-800/60 text-slate-400 uppercase">
                    <tr>
                      <th className="py-3 px-4">Timestamp</th>
                      <th className="py-3 px-4">Task</th>
                      <th className="py-3 px-4">Provider / Model</th>
                      <th className="py-3 px-4 text-right">Tokens (In / Out)</th>
                      <th className="py-3 px-4 text-right">Latency</th>
                      <th className="py-3 px-4 text-center">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60 font-mono">
                    {modelLogs.map((l, i) => (
                      <tr key={i} className="hover:bg-slate-800/30">
                        <td className="py-3 px-4 text-slate-400">{l.timestamp}</td>
                        <td className="py-3 px-4 text-slate-200">{l.task}</td>
                        <td className="py-3 px-4 text-sky-400">
                          {l.provider}/{l.model}
                        </td>
                        <td className="py-3 px-4 text-right">
                          {l.prompt_tokens} / {l.completion_tokens}
                        </td>
                        <td className="py-3 px-4 text-right">{l.latency_ms}ms</td>
                        <td className="py-3 px-4 text-center">
                          <span
                            className={`px-2 py-0.5 rounded ${l.success
                              ? 'bg-emerald-500/10 text-emerald-400'
                              : 'bg-rose-500/10 text-rose-400'
                              }`}
                          >
                            {l.success ? 'OK' : 'ERR'}
                          </span>
                        </td>
                      </tr>
                    ))}
                    {modelLogs.length === 0 && (
                      <tr>
                        <td colSpan={6} className="py-8 text-center text-slate-500 font-sans">
                          No model calls recorded yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {tab === 'cache' && (
          <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <StatCard label="Hit Rate" value={`${cacheStats?.hit_rate_pct ?? 0}%`} />
              <StatCard label="Time Saved" value={`${(cacheStats?.time_saved_ms ?? 0).toFixed(0)} ms`} />
              <StatCard label="LLM Calls Avoided" value={cacheStats?.llm_calls_avoided ?? 0} />
              <StatCard label="Tokens Saved" value={cacheStats?.tokens_saved ?? 0} />
              <StatCard label="Embeddings Reused" value={cacheStats?.embeddings_reused ?? 0} />
              <StatCard label="Duplicate Jobs Avoided" value={cacheStats?.duplicate_jobs_avoided ?? 0} />
              <StatCard label="Total Hits" value={cacheStats?.total_hits ?? 0} />
              <StatCard label="Total Misses" value={cacheStats?.total_misses ?? 0} />
            </div>

            <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4 text-indigo-400" />
                  <h2 className="font-semibold text-white">Cache Namespaces</h2>
                </div>
                <button
                  onClick={() => handleClearCache()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 text-xs font-medium cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  Clear All Cache
                </button>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                {Object.entries(cacheStats?.namespaces ?? {}).map(([ns, data]) => (
                  <div key={ns} className="bg-slate-800/50 border border-slate-700/60 rounded-lg p-3 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-white">{ns}</span>
                      <button
                        onClick={() => handleClearCache(ns)}
                        className="text-slate-400 hover:text-rose-400 cursor-pointer"
                      >
                        Invalidate
                      </button>
                    </div>
                    <div className="text-slate-400">
                      Hits: <span className="text-emerald-400 font-mono">{data.hits}</span> | Misses:{' '}
                      <span className="text-amber-400 font-mono">{data.misses}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="bg-[#12121b] border border-zinc-800/80 hover:border-cyan-500/40 rounded-xl p-4 transition">
      <div className="text-xs text-zinc-400">{label}</div>
      <div className="text-2xl font-bold text-amber-300 mt-1 font-mono">{value}</div>
    </div>
  );
}

function ProviderCard({
  title,
  rpd,
  promptTokens,
  compTokens,
  cost,
}: {
  title: string;
  rpd: string;
  promptTokens: number;
  compTokens: number;
  cost: number;
}) {
  return (
    <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-5 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-cyan-200">{title}</h3>
        <span className="text-xs font-mono text-amber-300">{rpd} RPD</span>
      </div>
      <div className="grid grid-cols-3 gap-2 text-center text-xs">
        <div className="bg-zinc-900/80 border border-zinc-800/60 p-2 rounded">
          <div className="text-zinc-400">Prompt</div>
          <div className="font-bold text-white mt-0.5">{promptTokens}</div>
        </div>
        <div className="bg-zinc-900/80 border border-zinc-800/60 p-2 rounded">
          <div className="text-zinc-400">Completion</div>
          <div className="font-bold text-white mt-0.5">{compTokens}</div>
        </div>
        <div className="bg-zinc-900/80 border border-zinc-800/60 p-2 rounded">
          <div className="text-zinc-400">Est. USD</div>
          <div className="font-bold text-teal-400 mt-0.5">${Number(cost).toFixed(4)}</div>
        </div>
      </div>
    </div>
  );
}

export default App;
