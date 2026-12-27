import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { PauseCircle, PlayCircle, RefreshCw, Shield, Trash2, UserPlus } from 'lucide-react';
import { useThemeTokens } from '../theme.js';
import { SectionCard } from './ui/MetricHelp.js';
import { StatusBadge } from './ui/PagePrimitives.js';

interface AllowedEmailItem {
  email: string;
  label?: string | null;
  role: 'owner' | 'member' | string;
  status?: 'active' | 'on_hold' | string;
  created_at?: string | null;
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function formatShortDate(iso?: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString('en-CA', { timeZone: 'Asia/Colombo' });
}

export default function CloudAccessCard() {
  const t = useThemeTokens();
  const [items, setItems] = useState<AllowedEmailItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [emailInput, setEmailInput] = useState('');
  const [labelInput, setLabelInput] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState<string | null>(null);
  const [togglingEmail, setTogglingEmail] = useState<string | null>(null);
  const [revokingEmail, setRevokingEmail] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/cloud/allowed-emails');
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.error || `Failed to load allowlist (${res.status}).`);
        return;
      }
      setItems(Array.isArray(data.items) ? data.items : []);
    } catch {
      setError('Could not reach local backend for cloud access list.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const handleGrant = async (e: FormEvent) => {
    e.preventDefault();
    const normEmail = emailInput.trim().toLowerCase();
    const cleanLabel = labelInput.trim() || 'Invited';
    if (!EMAIL_RE.test(normEmail)) {
      setError('Please enter a valid email address.');
      setNotice(null);
      return;
    }
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/cloud/allowed-emails', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: normEmail, label: cleanLabel }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.error || `Failed to grant access (${res.status}).`);
        return;
      }
      setEmailInput('');
      setLabelInput('');
      setNotice(`Access granted for ${normEmail}.`);
      await loadList();
    } catch {
      setError('Network error while granting access.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSetStatus = async (email: string, nextStatus: 'active' | 'on_hold') => {
    setTogglingEmail(email);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/cloud/allowed-emails/${encodeURIComponent(email)}/status`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: nextStatus }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.error || `Failed to update status (${res.status}).`);
        return;
      }
      const updated = data?.item as AllowedEmailItem | undefined;
      if (!updated || String(updated.status ?? '').toLowerCase() !== nextStatus) {
        setError(`Status update did not persist (expected '${nextStatus}').`);
        return;
      }
      setItems((prev) =>
        prev.map((it) => (it.email.toLowerCase() === email.toLowerCase() ? { ...it, ...updated } : it)),
      );
      setNotice(
        nextStatus === 'on_hold'
          ? `Access placed on hold for ${email}.`
          : `Access resumed for ${email}.`,
      );
      await loadList();
    } catch {
      setError('Network error while updating member status.');
    } finally {
      setTogglingEmail(null);
    }
  };

  const handleRevoke = async (email: string) => {
    setRevokingEmail(email);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/cloud/allowed-emails/${encodeURIComponent(email)}`, {
        method: 'DELETE',
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.error || `Failed to revoke access (${res.status}).`);
        return;
      }
      setConfirmEmail(null);
      setNotice(`Access revoked for ${email}.`);
      await loadList();
    } catch {
      setError('Network error while revoking access.');
    } finally {
      setRevokingEmail(null);
    }
  };

  return (
    <SectionCard
      icon={<Shield size={14} className="text-blue-500" />}
      title="Cloud Web Access (Invite-Only)"
      subtitle="Manage Google accounts allowed to access your private deployed cloud-web app via Supabase public.allowed_emails"
      badge={<StatusBadge variant="blue">{items.length} Allowed</StatusBadge>}
      actions={
        <button
          type="button"
          onClick={() => void loadList()}
          disabled={loading}
          className={`px-3 py-1.5 text-[11px] uppercase inline-flex items-center gap-1.5 disabled:opacity-50 ${t.secondaryBtn}`}
        >
          <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
          Refresh
        </button>
      }
    >
      <div className="space-y-3">
        <form onSubmit={(e) => void handleGrant(e)} className={`${t.subCard} p-3 flex flex-col md:flex-row items-stretch md:items-center gap-2`}>
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase whitespace-nowrap shrink-0 md:pr-1">
            <UserPlus size={13} className="text-blue-500" />
            Invite
          </div>
          <input
            type="email"
            required
            value={emailInput}
            onChange={(e) => setEmailInput(e.target.value)}
            placeholder="friend@gmail.com"
            className={`flex-1 h-8 px-2.5 text-xs font-mono ${t.input}`}
          />
          <input
            type="text"
            value={labelInput}
            onChange={(e) => setLabelInput(e.target.value)}
            placeholder="Label (Friend, Recruiter...)"
            className={`md:w-48 h-8 px-2.5 text-xs ${t.input}`}
          />
          <button
            type="submit"
            disabled={submitting}
            className={`h-8 px-3.5 text-[11px] uppercase whitespace-nowrap disabled:opacity-50 ${t.primaryBtn}`}
          >
            {submitting ? 'Granting...' : 'Grant Access'}
          </button>
        </form>

        {error && (
          <div className="rounded-[10px] border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-xs text-rose-400">
            {error}
          </div>
        )}
        {notice && (
          <div className="rounded-[10px] border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-400">
            {notice}
          </div>
        )}

        <div className="space-y-1.5">
          {loading && items.length === 0 ? (
            <div className={`${t.subCard} p-4 text-center text-xs font-mono ${t.muted}`}>
              Loading live Supabase allowlist...
            </div>
          ) : items.length === 0 ? (
            <div className={`${t.subCard} p-4 text-center text-xs font-mono ${t.muted}`}>
              No entries loaded. Ensure Supabase credentials are configured and owner_access_manager_rpc.sql has been run.
            </div>
          ) : (
            items.map((item) => {
              const isOwnerRow = item.role === 'owner';
              const isOnHold = (item.status || 'active').toLowerCase() === 'on_hold';
              const confirming = confirmEmail === item.email;
              return (
                <div
                  key={item.email}
                  className={`${t.subCard} px-3 py-2 flex flex-wrap items-center justify-between gap-2`}
                >
                  <div className="min-w-0 flex flex-wrap items-center gap-2">
                    <span className={`text-xs font-mono font-semibold break-all ${t.heading}`}>
                      {item.email}
                    </span>
                    <StatusBadge variant={isOwnerRow ? 'blue' : 'slate'}>
                      {isOwnerRow ? 'Owner' : 'Member'}
                    </StatusBadge>
                    <StatusBadge variant={isOnHold ? 'amber' : 'emerald'}>
                      {isOnHold ? 'On Hold' : 'Active'}
                    </StatusBadge>
                    {item.label && (
                      <span className={`text-[11px] px-1.5 py-0.5 rounded border border-slate-700/60 ${t.muted}`}>
                        {item.label}
                      </span>
                    )}
                    <span className={`text-[10px] font-mono ${t.muted}`}>
                      {formatShortDate(item.created_at)}
                    </span>
                  </div>
                  <div className="shrink-0 flex items-center gap-1.5">
                    {isOwnerRow ? (
                      <span className={`text-[10px] font-mono px-2 py-0.5 rounded border border-slate-700/60 ${t.muted}`}>
                        Protected
                      </span>
                    ) : confirming ? (
                      <>
                        <button
                          type="button"
                          disabled={revokingEmail === item.email}
                          onClick={() => void handleRevoke(item.email)}
                          className="h-7 px-2.5 rounded-[10px] bg-rose-600 hover:bg-rose-500 text-white text-[10px] font-semibold uppercase disabled:opacity-50"
                        >
                          {revokingEmail === item.email ? '...' : 'Confirm'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmEmail(null)}
                          className={`h-7 px-2.5 text-[10px] uppercase ${t.secondaryBtn}`}
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          disabled={togglingEmail === item.email}
                          onClick={() => void handleSetStatus(item.email, isOnHold ? 'active' : 'on_hold')}
                          className={`h-7 px-2.5 rounded-[10px] border text-[10px] font-semibold uppercase inline-flex items-center gap-1 disabled:opacity-50 ${
                            isOnHold
                              ? 'border-emerald-500/35 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400'
                              : 'border-amber-500/35 bg-amber-500/10 hover:bg-amber-500/20 text-amber-400'
                          }`}
                        >
                          {isOnHold ? <PlayCircle size={11} /> : <PauseCircle size={11} />}
                          {togglingEmail === item.email ? '...' : isOnHold ? 'Resume' : 'Hold'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmEmail(item.email)}
                          className="h-7 px-2.5 rounded-[10px] border border-rose-500/35 bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 text-[10px] font-semibold uppercase inline-flex items-center gap-1"
                        >
                          <Trash2 size={11} />
                          Revoke
                        </button>
                      </>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </SectionCard>
  );
}
