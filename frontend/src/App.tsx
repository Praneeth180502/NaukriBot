import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Briefcase,
  CheckCircle2,
  Cpu,
  Database,
  ExternalLink,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  api,
  type AppliedJobItem,
  type CacheStats,
  type HourlySummaryItem,
  type JobItem,
  type ModelAuditLog,
  type SkillGapItem,
} from './api/client';

type Tab = 'jobs' | 'applied' | 'audit' | 'skillgaps' | 'cache';

const VALID_TABS: Tab[] = ['jobs', 'applied', 'audit', 'skillgaps', 'cache'];

function getInitialTab(): Tab {
  const hash = window.location.hash.replace('#', '') as Tab;
  if (VALID_TABS.includes(hash)) return hash;
  const saved = localStorage.getItem('naukribot_active_tab') as Tab | null;
  if (saved && VALID_TABS.includes(saved)) return saved;
  return 'jobs';
}

const CHART_COLORS = ['#22d3ee', '#2dd4bf', '#fbbf24', '#34d399', '#38bdf8', '#fb923c', '#a78bfa', '#f472b6'];

export function App() {
  const [tab, setTab] = useState<Tab>(getInitialTab);
  const [loading, setLoading] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [connected, setConnected] = useState(true);
  const [lastUpdated, setLastUpdated] = useState<string>('');
  const [errorMsg, setErrorMsg] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState<string>('');

  const [stats, setStats] = useState<Record<string, any>>({});
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [applied, setApplied] = useState<AppliedJobItem[]>([]);
  const [skillGaps, setSkillGaps] = useState<SkillGapItem[]>([]);
  const [audit, setAudit] = useState<Record<string, any>>({});
  const [modelLogs, setModelLogs] = useState<ModelAuditLog[]>([]);
  const [cacheStats, setCacheStats] = useState<CacheStats | null>(null);
  const [hourlySummary, setHourlySummary] = useState<HourlySummaryItem | null>(null);
  const [generatingSummary, setGeneratingSummary] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [s, j, ap, sg, au, ml, cs, hs] = await Promise.all([
        api.getStats(),
        api.getJobs(100),
        api.getAppliedJobs(),
        api.getSkillGaps(24),
        api.getModelAudit(),
        api.getModelLogs(50),
        api.getCacheStats(),
        api.getHourlySummaries(1).catch(() => []),
      ]);
      setStats(s ?? {});
      setJobs(Array.isArray(j) ? j : []);
      setApplied(Array.isArray(ap) ? ap : ap?.jobs ?? []);
      setSkillGaps(Array.isArray(sg) ? sg : []);
      setAudit(au ?? {});
      setModelLogs(Array.isArray(ml) ? ml : []);
      setCacheStats(cs ?? null);
      if (Array.isArray(hs) && hs.length > 0) setHourlySummary(hs[0]);
      setConnected(true);
      setErrorMsg('');
      setLastUpdated(new Date().toLocaleTimeString());
    } catch (err) {
      setConnected(false);
      setErrorMsg(err instanceof Error ? err.message : 'Unable to reach backend API');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    localStorage.setItem('naukribot_active_tab', tab);
    if (window.location.hash !== `#${tab}`) {
      window.history.replaceState(null, '', `#${tab}`);
    }
  }, [tab]);

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = setInterval(() => {
      loadAll();
    }, 10000);
    return () => clearInterval(id);
  }, [autoRefresh]);

  const handleClearCache = async (ns?: string) => {
    await api.invalidateCache(ns);
    const cs = await api.getCacheStats().catch(() => null);
    setCacheStats(cs);
  };

  const handleGenerateSummary = async () => {
    setGeneratingSummary(true);
    try {
      const rec = await api.generateHourlySummary(1);
      setHourlySummary(rec);
    } finally {
      setGeneratingSummary(false);
    }
  };

  // Match score distribution chart data (applied jobs, fallback to scored jobs)
  const scoreDistribution = useMemo(() => {
    const buckets = [
      { range: '<50%', count: 0 },
      { range: '50-60%', count: 0 },
      { range: '60-70%', count: 0 },
      { range: '70-80%', count: 0 },
      { range: '80%+', count: 0 },
    ];
    const source = applied.length > 0 ? applied : jobs;
    for (const item of source as any[]) {
      const score = Number(item?.final_score ?? item?.scores?.final ?? -1);
      if (score < 0 || Number.isNaN(score)) continue;
      if (score < 50) buckets[0].count++;
      else if (score < 60) buckets[1].count++;
      else if (score < 70) buckets[2].count++;
      else if (score < 80) buckets[3].count++;
      else buckets[4].count++;
    }
    return buckets;
  }, [applied, jobs]);

  // Top organizations bar chart data
  const topCompanies = useMemo(() => {
    const counts: Record<string, number> = {};
    const source = applied.length > 0 ? applied : jobs;
    for (const item of source) {
      const c = (item.company || 'Unknown').trim();
      counts[c] = (counts[c] || 0) + 1;
    }
    return Object.entries(counts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 8)
      .map(([name, count]) => ({
        name: name.length > 18 ? `${name.slice(0, 17)}…` : name,
        count,
      }));
  }, [applied, jobs]);

  const filteredApplied = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return applied;
    return applied.filter(
      (a) =>
        (a.title ?? '').toLowerCase().includes(q) ||
        (a.company ?? '').toLowerCase().includes(q)
    );
  }, [applied, searchQuery]);

  const namespaceChartData = useMemo(
    () =>
      Object.entries(cacheStats?.namespaces ?? {}).map(([name, v]) => ({
        name,
        hits: v.hits,
        misses: v.misses,
      })),
    [cacheStats]
  );

  const today = audit?.today ?? {};
  const quotas = audit?.quota_status ?? {};
  const geminiUsed = quotas.gemini?.used_today ?? 0;
  const geminiLimit = quotas.gemini?.free_limit ?? 1500;
  const geminiPct = geminiLimit > 0 ? Math.min(100, (geminiUsed / geminiLimit) * 100) : 0;

  return (
    <div className="min-h-screen bg-[#09090f] text-zinc-100 selection:bg-cyan-500/30 selection:text-cyan-200">
      <header className="border-b border-zinc-800/80 bg-[#101018]/90 backdrop-blur sticky top-0 z-10">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold bg-gradient-to-r from-cyan-300 via-teal-200 to-amber-300 bg-clip-text text-transparent tracking-tight">
              NaukriBot Dashboard
            </h1>
            <p className="text-xs text-zinc-400">
              Autonomous Job Hunter, Resume Tailor &amp; Model Audit
            </p>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={() => setAutoRefresh((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border cursor-pointer transition ${
                connected
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                  : 'bg-rose-500/10 text-rose-300 border-rose-500/30'
              }`}
              title="Toggle 10s live auto-refresh"
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  connected
                    ? autoRefresh
                      ? 'bg-emerald-400 animate-pulse'
                      : 'bg-emerald-400'
                    : 'bg-rose-400'
                }`}
              />
              {connected ? (autoRefresh ? 'Live (10s)' : 'Paused') : 'Disconnected'}
            </button>
            {lastUpdated && (
              <span className="text-[11px] text-zinc-500 hidden sm:inline">
                Updated {lastUpdated}
              </span>
            )}
            <button
              onClick={loadAll}
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-cyan-500 to-teal-500 hover:from-cyan-400 hover:to-teal-400 text-xs font-semibold text-zinc-950 shadow-lg shadow-cyan-500/20 transition cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>

        <nav className="max-w-7xl mx-auto px-4 sm:px-6 flex gap-6 text-sm border-t border-zinc-800/60 overflow-x-auto">
          {[
            { id: 'jobs', label: 'Overview & Jobs', icon: Briefcase },
            { id: 'applied', label: `Applied (${stats.applications?.applied ?? applied.length})`, icon: CheckCircle2 },
            { id: 'audit', label: 'AI Model Audit', icon: Cpu },
            { id: 'skillgaps', label: 'Skill Gaps', icon: Sparkles },
            { id: 'cache', label: 'Cache & Performance', icon: Database },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id as Tab)}
              className={`py-3 border-b-2 flex items-center gap-2 font-medium whitespace-nowrap transition cursor-pointer ${
                tab === id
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
        {!connected && errorMsg && (
          <div className="bg-rose-500/10 border border-rose-500/30 text-rose-200 text-xs px-4 py-3 rounded-lg">
            Backend connection error: {errorMsg}. Make sure the FastAPI server is running on port 8000.
          </div>
        )}

        {tab === 'jobs' && (
          <>
            {/* Top Stat Cards */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <StatCard label="Total Discovered" value={stats.total_jobs_tracked ?? jobs.length} />
              <StatCard label="Applied Jobs" value={stats.applications?.applied ?? applied.length} />
              <StatCard
                label="Scored / Alerts"
                value={`${stats.scored_jobs ?? 0} / ${stats.alerts_sent ?? 0}`}
              />
              <div className="bg-[#12121b] border border-zinc-800/80 hover:border-cyan-500/40 rounded-xl p-4 transition">
                <div className="flex items-center justify-between text-xs text-zinc-400">
                  <span>Gemini Free Quota</span>
                  <span className="font-mono text-cyan-300">
                    {geminiUsed}/{geminiLimit}
                  </span>
                </div>
                <div className="text-2xl font-bold text-amber-300 mt-1 font-mono">
                  {geminiPct.toFixed(1)}%
                </div>
                <div className="w-full bg-zinc-800 h-1.5 rounded-full mt-2 overflow-hidden">
                  <div
                    className="bg-gradient-to-r from-cyan-400 to-teal-400 h-full rounded-full transition-all"
                    style={{ width: `${geminiPct}%` }}
                  />
                </div>
              </div>
            </div>

            {/* Charts Row */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-5">
                <h2 className="font-semibold text-cyan-200 text-sm mb-4">
                  Applied Jobs Match Score Quality
                </h2>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={scoreDistribution}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                      <XAxis dataKey="range" stroke="#a1a1aa" fontSize={12} />
                      <YAxis stroke="#a1a1aa" fontSize={12} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#18181b',
                          borderColor: '#3f3f46',
                          borderRadius: '8px',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                        {scoreDistribution.map((_, idx) => (
                          <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-5">
                <h2 className="font-semibold text-cyan-200 text-sm mb-4">
                  Top Organizations Application Volume
                </h2>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={topCompanies} layout="vertical" margin={{ left: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                      <XAxis type="number" stroke="#a1a1aa" fontSize={12} />
                      <YAxis
                        type="category"
                        dataKey="name"
                        stroke="#d4d4d8"
                        fontSize={11}
                        width={110}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#18181b',
                          borderColor: '#3f3f46',
                          borderRadius: '8px',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="count" fill="#2dd4bf" radius={[0, 6, 6, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            {/* Guardrails Status & Cache Quick Card */}
            <div className="bg-[#12121b] border border-cyan-500/30 rounded-xl p-5 space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-amber-300" />
                  <h2 className="font-semibold text-cyan-200 text-sm">Hourly AI Summary</h2>
                  {hourlySummary && (
                    <span className="text-[11px] font-mono text-zinc-400 bg-zinc-900 border border-zinc-800 px-2 py-0.5 rounded">
                      {hourlySummary.provider}/{hourlySummary.model} · {hourlySummary.tokens_used} tokens
                    </span>
                  )}
                </div>
                <button
                  onClick={handleGenerateSummary}
                  disabled={generatingSummary}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-400/15 hover:bg-amber-400/25 text-amber-300 border border-amber-400/30 text-xs font-medium cursor-pointer disabled:opacity-50"
                >
                  <Sparkles className={`w-3.5 h-3.5 ${generatingSummary ? 'animate-spin' : ''}`} />
                  {generatingSummary ? 'Summarizing…' : 'Generate Now'}
                </button>
              </div>
              {hourlySummary ? (
                <div className="text-xs text-zinc-200 whitespace-pre-line leading-relaxed bg-zinc-900/60 border border-zinc-800/70 rounded-lg p-3.5">
                  {hourlySummary.summary}
                </div>
              ) : (
                <p className="text-xs text-zinc-500">
                  No hourly summary generated yet. Click <strong>Generate Now</strong> or wait for the next hourly scheduler run.
                </p>
              )}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-4 flex items-start gap-3">
                <ShieldCheck className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
                <div>
                  <div className="text-sm font-semibold text-white">Input &amp; Output Guardrails</div>
                  <p className="text-xs text-zinc-400 mt-0.5">
                    Prompt sanitization, injection shield, PII redaction, scam-job filtering, and rate limiting active.
                  </p>
                </div>
              </div>
              <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-4 flex items-center justify-between">
                <div>
                  <div className="text-sm font-semibold text-white">Centralized Cache Hit Rate</div>
                  <p className="text-xs text-zinc-400 mt-0.5">
                    Hits: {cacheStats?.total_hits ?? 0} | Misses: {cacheStats?.total_misses ?? 0} | Saved:{' '}
                    {(cacheStats?.time_saved_ms ?? 0).toFixed(0)} ms
                  </p>
                </div>
                <span className="text-2xl font-bold text-amber-300 font-mono">
                  {cacheStats?.hit_rate_pct ?? 0}%
                </span>
              </div>
            </div>

            {/* Recent Jobs Table */}
            <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-zinc-800/80 flex items-center justify-between">
                <h2 className="font-semibold text-white">Recent Matched Jobs</h2>
                <span className="text-xs text-zinc-400">{jobs.length} shown</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-zinc-900/70 text-zinc-400 uppercase">
                    <tr>
                      <th className="py-3 px-4">Title</th>
                      <th className="py-3 px-4">Company</th>
                      <th className="py-3 px-4">Location</th>
                      <th className="py-3 px-4 text-right">Score</th>
                      <th className="py-3 px-4 text-right">Link</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-800/60">
                    {jobs.slice(0, 30).map((j) => (
                      <tr key={j.id} className="hover:bg-zinc-800/30">
                        <td className="py-3 px-4 font-medium text-zinc-200">{j.title}</td>
                        <td className="py-3 px-4 text-zinc-300">{j.company}</td>
                        <td className="py-3 px-4 text-zinc-400">{j.location}</td>
                        <td className="py-3 px-4 text-right font-mono text-emerald-400">
                          {(j.scores?.final ?? j.final_score) != null
                            ? `${Number(j.scores?.final ?? j.final_score).toFixed(1)}%`
                            : '—'}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <a
                            href={j.apply_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300"
                          >
                            Open <ExternalLink className="w-3 h-3" />
                          </a>
                        </td>
                      </tr>
                    ))}
                    {jobs.length === 0 && (
                      <tr>
                        <td colSpan={5} className="py-8 text-center text-zinc-500">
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
          <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl overflow-hidden">
            <div className="px-5 py-4 border-b border-zinc-800/80 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <h2 className="font-semibold text-white">
                Applied Jobs ({filteredApplied.length})
              </h2>
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter by title or company…"
                  className="bg-zinc-900 border border-zinc-700 rounded-lg pl-8 pr-3 py-1.5 text-xs text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-cyan-500"
                />
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-zinc-900/70 text-zinc-400 uppercase">
                  <tr>
                    <th className="py-3 px-4">Title</th>
                    <th className="py-3 px-4">Company</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4 text-right">Score</th>
                    <th className="py-3 px-4">Applied At</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/60">
                  {filteredApplied.map((a, idx) => (
                    <tr key={a.id ?? idx} className="hover:bg-zinc-800/30">
                      <td className="py-3 px-4 font-medium text-zinc-200">{a.title ?? '—'}</td>
                      <td className="py-3 px-4 text-zinc-300">{a.company ?? '—'}</td>
                      <td className="py-3 px-4">
                        <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          {a.status ?? 'applied'}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-amber-300">
                        {a.final_score != null ? `${Number(a.final_score).toFixed(1)}%` : '—'}
                      </td>
                      <td className="py-3 px-4 text-zinc-400 font-mono">{a.applied_at ?? '—'}</td>
                    </tr>
                  ))}
                  {filteredApplied.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-zinc-500">
                        No matching applications found.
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
                title="Google Gemini 3.8 Flash"
                used={quotas.gemini?.used_today ?? 0}
                limit={quotas.gemini?.free_limit ?? 1500}
                promptTokens={today.by_provider?.gemini?.prompt_tokens ?? 0}
                compTokens={today.by_provider?.gemini?.completion_tokens ?? 0}
                cost={today.by_provider?.gemini?.cost_usd ?? 0}
              />
              <ProviderCard
                title="Groq GPT-OSS 20B"
                used={quotas.groq?.used_today ?? 0}
                limit={quotas.groq?.free_limit ?? 14400}
                promptTokens={today.by_provider?.groq?.prompt_tokens ?? 0}
                compTokens={today.by_provider?.groq?.completion_tokens ?? 0}
                cost={today.by_provider?.groq?.cost_usd ?? 0}
              />
            </div>

            <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-zinc-800/80 flex items-center justify-between">
                <h2 className="font-semibold text-white">Live Model Call Audit Log</h2>
                <code className="text-[11px] text-zinc-400">data/logs/model_credit_audit.jsonl</code>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-zinc-900/70 text-zinc-400 uppercase">
                    <tr>
                      <th className="py-3 px-4">Timestamp</th>
                      <th className="py-3 px-4">Task</th>
                      <th className="py-3 px-4">Provider / Model</th>
                      <th className="py-3 px-4 text-right">Tokens (In / Out)</th>
                      <th className="py-3 px-4 text-right">Latency</th>
                      <th className="py-3 px-4 text-center">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-800/60 font-mono">
                    {modelLogs.map((l, i) => (
                      <tr key={i} className="hover:bg-zinc-800/30">
                        <td className="py-3 px-4 text-zinc-400">{l.timestamp}</td>
                        <td className="py-3 px-4 text-zinc-200">{l.task}</td>
                        <td className="py-3 px-4 text-cyan-400">
                          {l.provider}/{l.model}
                        </td>
                        <td className="py-3 px-4 text-right">
                          {l.prompt_tokens} / {l.completion_tokens}
                        </td>
                        <td className="py-3 px-4 text-right">{l.latency_ms}ms</td>
                        <td className="py-3 px-4 text-center">
                          <span
                            className={`px-2 py-0.5 rounded ${
                              l.success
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
                        <td colSpan={6} className="py-8 text-center text-zinc-500 font-sans">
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

        {tab === 'skillgaps' && (
          <div className="space-y-6">
            <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-5">
              <h2 className="font-semibold text-cyan-200 text-sm mb-4">Top Missing Skills Demand</h2>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={skillGaps.slice(0, 12)}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                    <XAxis dataKey="skill" stroke="#a1a1aa" fontSize={11} angle={-20} textAnchor="end" height={55} />
                    <YAxis stroke="#a1a1aa" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#18181b',
                        borderColor: '#3f3f46',
                        borderRadius: '8px',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="jobs_requiring" fill="#fbbf24" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
              {skillGaps.map((sg) => (
                <div
                  key={sg.skill}
                  className="bg-[#12121b] border border-zinc-800/80 rounded-lg p-3 flex items-center justify-between"
                >
                  <span className="text-xs font-medium text-zinc-200 truncate">{sg.skill}</span>
                  <span className="text-xs font-mono text-amber-300 bg-amber-500/10 px-2 py-0.5 rounded">
                    {sg.jobs_requiring}
                  </span>
                </div>
              ))}
              {skillGaps.length === 0 && (
                <div className="col-span-full text-center py-8 text-zinc-500 text-xs">
                  No skill gaps logged yet.
                </div>
              )}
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

            {namespaceChartData.length > 0 && (
              <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-5">
                <h2 className="font-semibold text-cyan-200 text-sm mb-4">
                  Cache Hits vs Misses by Namespace
                </h2>
                <div className="h-60">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={namespaceChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                      <XAxis dataKey="name" stroke="#a1a1aa" fontSize={12} />
                      <YAxis stroke="#a1a1aa" fontSize={12} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#18181b',
                          borderColor: '#3f3f46',
                          borderRadius: '8px',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="hits" fill="#34d399" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="misses" fill="#fb923c" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-5 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4 text-cyan-400" />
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
                  <div
                    key={ns}
                    className="bg-zinc-900/70 border border-zinc-800/70 rounded-lg p-3 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-white">{ns}</span>
                      <button
                        onClick={() => handleClearCache(ns)}
                        className="text-zinc-400 hover:text-rose-400 cursor-pointer"
                      >
                        Invalidate
                      </button>
                    </div>
                    <div className="text-zinc-400">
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
  used,
  limit,
  promptTokens,
  compTokens,
  cost,
}: {
  title: string;
  used: number;
  limit: number;
  promptTokens: number;
  compTokens: number;
  cost: number;
}) {
  const pct = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  return (
    <div className="bg-[#12121b] border border-zinc-800/80 rounded-xl p-5 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-cyan-200">{title}</h3>
        <span className="text-xs font-mono text-amber-300">
          {used} / {limit} RPD
        </span>
      </div>
      <div className="w-full bg-zinc-800 h-2 rounded-full overflow-hidden">
        <div
          className="bg-gradient-to-r from-cyan-400 to-teal-400 h-full rounded-full transition-all"
          style={{ width: `${pct}%` }}
        />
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
