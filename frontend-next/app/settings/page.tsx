'use client';

import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import {
  Server, Cloud, Plug, Check, X, Trash2, Plus, RefreshCw, Loader2, Save, Power,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PageTransition } from '@/components/studio/page-transition';
import { loadSettings, saveSettings, activateProfile, testConnection } from '@/lib/api';
import type { ComfyProfile, ConnectionTestResult } from '@/lib/types';

const emptyDraft = (): ComfyProfile => ({
  id: `profile_${Date.now()}`, name: 'New Connection', mode: 'local',
  host: '127.0.0.1', port: 8188, input_dir: '', url: '', api_key: '',
});

export default function SettingsPage() {
  const [profiles, setProfiles] = useState<ComfyProfile[]>([]);
  const [activeId, setActiveId] = useState('');
  const [draft, setDraft] = useState<ComfyProfile | null>(null);
  const [results, setResults] = useState<Record<string, ConnectionTestResult>>({});
  const [testingId, setTestingId] = useState('');
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);

  async function refresh() {
    setLoading(true);
    const s = await loadSettings();
    if (s) { setProfiles(s.profiles); setActiveId(s.active_id); }
    setLoading(false);
  }
  useEffect(() => { refresh(); }, []);

  function setDraftField<K extends keyof ComfyProfile>(key: K, value: ComfyProfile[K]) {
    setDraft((d) => (d ? { ...d, [key]: value } : d));
  }

  async function persist(nextProfiles: ComfyProfile[], nextActive?: string) {
    setSaving(true);
    const ok = await saveSettings({ profiles: nextProfiles, active_id: nextActive ?? activeId });
    setSaving(false);
    if (ok) { setProfiles(nextProfiles); if (nextActive) setActiveId(nextActive); }
    return ok;
  }

  async function saveDraft() {
    if (!draft) return;
    if (!draft.name.trim()) { alert('Please enter a connection name'); return; }
    if (draft.mode === 'runpod' && !draft.url?.trim()) { alert('Please enter RunPod URL'); return; }
    const exists = profiles.some((p) => p.id === draft.id);
    const next = exists ? profiles.map((p) => (p.id === draft.id ? draft : p)) : [...profiles, draft];
    const ok = await persist(next);
    if (ok) setDraft(null);
  }

  async function removeProfile(id: string) {
    if (profiles.length <= 1) { alert('Must keep at least one connection'); return; }
    if (!confirm('Delete this connection?')) return;
    const next = profiles.filter((p) => p.id !== id);
    const nextActive = activeId === id ? next[0].id : activeId;
    await persist(next, nextActive);
    if (draft?.id === id) setDraft(null);
  }

  async function activate(id: string) {
    const ok = await activateProfile(id);
    if (ok) setActiveId(id);
  }

  async function runTest(p: ComfyProfile) {
    setTestingId(p.id);
    const r = await testConnection(p);
    setResults((m) => ({ ...m, [p.id]: r }));
    setTestingId('');
  }

  return (
    <PageTransition>
      <div className="mx-auto max-w-4xl space-y-6">
        <div className="text-center space-y-2">
          <h1 className="text-3xl font-bold gradient-text-premium md:text-4xl">Connection Settings</h1>
          <p className="text-slate-500 dark:text-slate-400">เชื่อมต่อ ComfyUI แบบ Local หรือ RunPod</p>
        </div>

        {/* Active banner */}
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-600 dark:text-emerald-400 flex items-center gap-3">
          <Power className="h-5 w-5 shrink-0" />
          <span>
            Active: <strong>{profiles.find((p) => p.id === activeId)?.name || '-'}</strong>
            {' '}({profiles.find((p) => p.id === activeId)?.mode || '-'})
          </span>
          <Button variant="ghost" size="sm" className="ml-auto h-7 px-2" onClick={refresh}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>

        {/* Profile list */}
        <div className="space-y-3">
          {loading ? (
            <div className="flex justify-center py-8"><Loader2 className="h-6 w-6 animate-spin text-slate-400" /></div>
          ) : profiles.map((p) => {
            const r = results[p.id];
            const isActive = p.id === activeId;
            const Icon = p.mode === 'runpod' ? Cloud : Server;
            return (
              <motion.div key={p.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                className={`rounded-xl border p-4 shadow-sm ${isActive ? 'border-emerald-500/50 bg-emerald-500/5' : 'border-slate-200 bg-white/80 dark:border-slate-800 dark:bg-slate-900/40'}`}>
                <div className="flex flex-wrap items-center gap-3">
                  <div className={`flex h-10 w-10 items-center justify-center rounded-lg bg-gradient-to-br ${p.mode === 'runpod' ? 'from-sky-500 to-blue-600' : 'from-emerald-500 to-teal-600'} text-white`}>
                    <Icon className="h-5 w-5" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-900 dark:text-white truncate">{p.name}</span>
                      {isActive && <span className="rounded-full bg-emerald-500 px-2 py-0.5 text-[10px] font-semibold text-white">ACTIVE</span>}
                    </div>
                    <div className="truncate text-xs text-slate-500 dark:text-slate-400">
                      {p.mode === 'runpod' ? p.url : `${p.host}:${p.port}`}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button variant="outline" size="sm" className="h-8 px-2 text-xs" disabled={testingId === p.id} onClick={() => runTest(p)}>
                      {testingId === p.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plug className="h-3.5 w-3.5" />}
                      <span className="ml-1 hidden sm:inline">Test</span>
                    </Button>
                    {!isActive && (
                      <Button size="sm" className="h-8 px-2 text-xs bg-emerald-600 hover:bg-emerald-500" onClick={() => activate(p.id)}>
                        <Power className="h-3.5 w-3.5" /><span className="ml-1 hidden sm:inline">Use</span>
                      </Button>
                    )}
                    <Button variant="outline" size="sm" className="h-8 px-2 text-xs" onClick={() => setDraft({ ...p })}>Edit</Button>
                    <Button variant="ghost" size="sm" className="h-8 px-2 text-red-500 hover:bg-red-500/10" onClick={() => removeProfile(p.id)}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
                {r && (
                  <div className={`mt-3 flex items-center gap-2 rounded-lg px-3 py-2 text-xs ${r.ok ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400' : 'bg-red-500/10 text-red-600 dark:text-red-400'}`}>
                    {r.ok ? <Check className="h-4 w-4" /> : <X className="h-4 w-4" />}
                    <span className="truncate">{r.ok ? `Connected${r.device ? ` • ${r.device}` : ''}` : r.message}</span>
                  </div>
                )}
              </motion.div>
            );
          })}
        </div>

        <Button variant="outline" className="w-full" onClick={() => setDraft(emptyDraft())}>
          <Plus className="mr-2 h-4 w-4" /> Add Connection
        </Button>

        {/* Editor */}
        {draft && (
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
            className="rounded-2xl border border-slate-200 bg-white/80 p-6 shadow-xl dark:border-slate-800 dark:bg-slate-900/40 space-y-4">
            <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
              {profiles.some((p) => p.id === draft.id) ? 'Edit Connection' : 'New Connection'}
            </h2>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label>Name</Label>
                <Input value={draft.name} onChange={(e) => setDraftField('name', e.target.value)} />
              </div>
              <div className="space-y-2">
                <Label>Mode</Label>
                <select value={draft.mode}
                  onChange={(e) => setDraftField('mode', e.target.value as 'local' | 'runpod')}
                  className="w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white">
                  <option value="local">Local</option>
                  <option value="runpod">RunPod (Remote)</option>
                </select>
              </div>
            </div>

            {draft.mode === 'local' ? (
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label>Host</Label>
                  <Input value={draft.host || ''} onChange={(e) => setDraftField('host', e.target.value)} placeholder="127.0.0.1" />
                </div>
                <div className="space-y-2">
                  <Label>Port</Label>
                  <Input type="number" value={draft.port ?? 8188} onChange={(e) => setDraftField('port', Number(e.target.value))} />
                </div>
                <div className="space-y-2 sm:col-span-2">
                  <Label>ComfyUI Input Folder</Label>
                  <Input value={draft.input_dir || ''} onChange={(e) => setDraftField('input_dir', e.target.value)} placeholder="D:/ComfyUI.../input" />
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="space-y-2">
                  <Label>RunPod Proxy URL</Label>
                  <Input value={draft.url || ''} onChange={(e) => setDraftField('url', e.target.value)} placeholder="https://xxxx-8188.proxy.runpod.net" />
                </div>
                <div className="space-y-2">
                  <Label>API Key / Bearer Token (optional)</Label>
                  <Input type="password" value={draft.api_key || ''} onChange={(e) => setDraftField('api_key', e.target.value)} placeholder="leave empty if open proxy" />
                </div>
              </div>
            )}

            <div className="flex flex-wrap gap-2">
              <Button className="bg-emerald-600 hover:bg-emerald-500" disabled={saving} onClick={saveDraft}>
                {saving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />} Save
              </Button>
              <Button variant="outline" disabled={testingId === draft.id} onClick={() => runTest(draft)}>
                {testingId === draft.id ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Plug className="mr-2 h-4 w-4" />} Test
              </Button>
              <Button variant="ghost" onClick={() => setDraft(null)}>Cancel</Button>
            </div>
            {results[draft.id] && (
              <div className={`flex items-center gap-2 rounded-lg px-3 py-2 text-xs ${results[draft.id].ok ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400' : 'bg-red-500/10 text-red-600 dark:text-red-400'}`}>
                {results[draft.id].ok ? <Check className="h-4 w-4" /> : <X className="h-4 w-4" />}
                <span>{results[draft.id].ok ? `Connected${results[draft.id].device ? ` • ${results[draft.id].device}` : ''}` : results[draft.id].message}</span>
              </div>
            )}
          </motion.div>
        )}
      </div>
    </PageTransition>
  );
}