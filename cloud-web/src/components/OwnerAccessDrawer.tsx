import React, { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, Copy, PauseCircle, PlayCircle, RefreshCw, Shield, Trash2, UserPlus, X } from 'lucide-react';
import { useAuth } from '../lib/auth.tsx';
import { fmtColomboDate } from '../lib/format.ts';
import { supabase } from '../lib/supabase.ts';

interface AllowedEmailRow {
  email: string;
  label: string | null;
  role: 'owner' | 'member' | string;
  status?: 'active' | 'on_hold' | string;
  created_at: string;
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface OwnerAccessDrawerProps {
  open: boolean;
  onClose: () => void;
}

export default function OwnerAccessDrawer({ open, onClose }: OwnerAccessDrawerProps) {
  const { isOwner } = useAuth();
  const [rows, setRows] = useState<AllowedEmailRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [emailInput, setEmailInput] = useState('');
  const [labelInput, setLabelInput] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState<string | null>(null);
  const [togglingEmail, setTogglingEmail] = useState<string | null>(null);
  const [revokingEmail, setRevokingEmail] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const loadRows = useCallback(async () => {
    if (!supabase || !isOwner) return;
    setLoading(true);
    setError(null);
    try {
      const { data, error: rpcErr } = await supabase.rpc('admin_list_allowed_emails');
      if (rpcErr) {
        setError(rpcErr.message || 'Unable to load access list.');
        return;
      }
      setRows(Array.isArray(data) ? (data as AllowedEmailRow[]) : []);
    } catch {
      setError('Unable to load access list.');
    } finally {
      setLoading(false);
    }
  }, [isOwner]);

  useEffect(() => {
    if (!open || !isOwner) return;
    void loadRows();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, isOwner, loadRows, onClose]);

  if (!open || !isOwner) return null;

  const handleGrant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supabase) return;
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
      const { error: rpcErr } = await supabase.rpc('admin_add_allowed_email', {
        p_email: normEmail,
        p_label: cleanLabel,
      });
      if (rpcErr) {
        setError(rpcErr.message || 'Failed to grant access.');
        return;
      }
      setEmailInput('');
      setLabelInput('');
      setNotice(`Access granted for ${normEmail}.`);
      await loadRows();
    } catch {
      setError('Failed to grant access.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSetStatus = async (email: string, nextStatus: 'active' | 'on_hold') => {
    if (!supabase) return;
    setTogglingEmail(email);
    setError(null);
    setNotice(null);
    try {
      const { data: rpcData, error: rpcErr } = await supabase.rpc('admin_set_allowed_email_status', {
        p_email: email,
        p_status: nextStatus,
      });
      if (rpcErr) {
        const detail = rpcErr.details ? ` (${rpcErr.details})` : '';
        setError(`${rpcErr.message || 'Failed to update member status.'}${detail}`);
        return;
      }
      const returnedRow = Array.isArray(rpcData) ? rpcData[0] : rpcData;
      const returnedStatus = String((returnedRow as AllowedEmailRow | undefined)?.status ?? '').toLowerCase();
      if (returnedStatus !== nextStatus) {
        const devPayload =
          import.meta.env.DEV && returnedRow !== undefined ? ` · row=${JSON.stringify(returnedRow)}` : '';
        setError(
          `Status update did not persist (expected '${nextStatus}', got '${returnedStatus || 'missing'}').${devPayload}`,
        );
        return;
      }
      // Re-fetch authoritative list from Supabase to confirm persistence before showing success
      const { data: refreshed, error: listErr } = await supabase.rpc('admin_list_allowed_emails');
      if (listErr) {
        const detail = listErr.details ? ` (${listErr.details})` : '';
        setError(`Status updated, but failed to verify list: ${listErr.message || 'unknown error'}${detail}`);
        return;
      }
      const nextRows = Array.isArray(refreshed) ? (refreshed as AllowedEmailRow[]) : [];
      setRows(nextRows);
      const verifiedRow = nextRows.find((r) => r.email.toLowerCase() === email.toLowerCase());
      if (!verifiedRow) {
        setError(`Status verification failed for ${email}: row missing from admin_list_allowed_emails().`);
        return;
      }
      const verifiedStatus = String(verifiedRow.status ?? '').toLowerCase();
      if (verifiedStatus !== nextStatus) {
        const devPayload = import.meta.env.DEV ? ` · row=${JSON.stringify(verifiedRow)}` : '';
        setError(
          `Status verification failed for ${email}: expected '${nextStatus}', got '${verifiedStatus || 'missing'}'.` +
            (verifiedStatus === ''
              ? ' Re-run owner_access_status_realtime.sql and NOTIFY pgrst, \'reload schema\' in Supabase SQL Editor.'
              : '') +
            devPayload,
        );
        return;
      }
      setNotice(
        nextStatus === 'on_hold'
          ? `Access placed on hold for ${email}.`
          : `Access resumed for ${email}.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update member status.');
    } finally {
      setTogglingEmail(null);
    }
  };

  const handleRevoke = async (email: string) => {
    if (!supabase) return;
    setRevokingEmail(email);
    setError(null);
    setNotice(null);
    try {
      const { error: rpcErr } = await supabase.rpc('admin_remove_allowed_email', {
        p_email: email,
      });
      if (rpcErr) {
        setError(rpcErr.message || 'Failed to revoke access.');
        return;
      }
      setConfirmEmail(null);
      setNotice(`Access revoked for ${email}.`);
      await loadRows();
    } catch {
      setError('Failed to revoke access.');
    } finally {
      setRevokingEmail(null);
    }
  };

  const handleCopyLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.origin);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setError('Could not copy link to clipboard.');
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60"
      role="dialog"
      aria-modal="true"
      aria-label="Owner Access Manager"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md h-full bg-[#0B0E14] text-slate-100 border-l border-slate-800 shadow-2xl flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-4 py-3.5 border-b border-slate-800 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-8 h-8 rounded-[10px] border border-blue-500/30 bg-blue-500/10 flex items-center justify-center text-blue-400 shrink-0">
              <Shield size={16} />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-white truncate">Access &amp; Invites</h2>
              <p className="text-[11px] text-slate-400 truncate">Owner-only Google allowlist</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => void handleCopyLink()}
              className="h-8 px-2.5 rounded-[10px] border border-slate-700 bg-slate-900 hover:bg-slate-800 text-[11px] font-medium text-slate-200 inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              {copied ? <Check size={12} className="text-emerald-400" /> : <Copy size={12} />}
              {copied ? 'Copied!' : 'Copy App Link'}
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close Access Manager"
              className="w-8 h-8 rounded-[10px] border border-slate-800 hover:bg-slate-800 text-slate-400 hover:text-white inline-flex items-center justify-center"
            >
              <X size={15} />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* Grant Access Form */}
          <form onSubmit={(e) => void handleGrant(e)} className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5 space-y-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
              <UserPlus size={14} className="text-blue-400" />
              Grant Invite-Only Access
            </div>
            <div className="space-y-2">
              <input
                type="email"
                required
                value={emailInput}
                onChange={(e) => setEmailInput(e.target.value)}
                placeholder="friend@gmail.com"
                className="w-full h-9 px-3 rounded-[10px] border border-slate-700 bg-[#06070A] text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
              />
              <div className="flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  value={labelInput}
                  onChange={(e) => setLabelInput(e.target.value)}
                  placeholder="Label (e.g., Friend, Recruiter)"
                  className="flex-1 h-9 px-3 rounded-[10px] border border-slate-700 bg-[#06070A] text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
                />
                <button
                  type="submit"
                  disabled={submitting}
                  className="h-9 px-4 rounded-[10px] bg-[#2563EB] hover:bg-[#1D4ED8] disabled:opacity-60 text-xs font-medium text-white whitespace-nowrap inline-flex items-center justify-center gap-1.5"
                >
                  {submitting ? 'Granting…' : 'Grant Access'}
                </button>
              </div>
            </div>
          </form>

          {error && (
            <div className="rounded-[10px] border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}
          {notice && (
            <div className="rounded-[10px] border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
              {notice}
            </div>
          )}

          {/* Active Access List */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Active Access ({rows.length})
              </div>
              <button
                type="button"
                onClick={() => void loadRows()}
                disabled={loading}
                className="h-7 px-2 rounded-[8px] border border-slate-800 hover:bg-slate-800 text-[11px] text-slate-300 inline-flex items-center gap-1 disabled:opacity-50"
              >
                <RefreshCw size={11} className={loading ? 'animate-spin' : ''} />
                Refresh
              </button>
            </div>

            {loading && rows.length === 0 ? (
              <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-5 text-center text-xs text-slate-400">
                Loading allowlist…
              </div>
            ) : rows.length === 0 ? (
              <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-5 text-center text-xs text-slate-400">
                No accounts found.
              </div>
            ) : (
              <div className="space-y-2">
                {rows.map((r) => {
                  const isOwnerRow = r.role === 'owner';
                  const isOnHold = (r.status || 'active').toLowerCase() === 'on_hold';
                  const confirming = confirmEmail === r.email;
                  return (
                    <div
                      key={r.email}
                      className="rounded-xl border border-slate-800/90 bg-slate-950/50 px-3 py-2.5 flex items-start justify-between gap-2"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="text-xs font-mono text-white break-all">{r.email}</div>
                        <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                          <span
                            className={`px-1.5 py-0.5 rounded border font-semibold uppercase ${
                              isOwnerRow
                                ? 'border-blue-500/40 bg-blue-500/15 text-blue-300'
                                : 'border-slate-700 bg-slate-800/80 text-slate-300'
                            }`}
                          >
                            {isOwnerRow ? 'Owner' : 'Member'}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded border font-semibold uppercase ${
                              isOnHold
                                ? 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                                : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                            }`}
                          >
                            {isOnHold ? 'On Hold' : 'Active'}
                          </span>
                          {r.label && (
                            <span className="px-1.5 py-0.5 rounded border border-slate-800 bg-slate-900 text-slate-300">
                              {r.label}
                            </span>
                          )}
                          <span className="text-slate-500 font-mono">
                            {r.created_at ? fmtColomboDate(r.created_at) : '—'}
                          </span>
                        </div>
                      </div>
                      <div className="shrink-0 flex items-center gap-1 flex-wrap justify-end">
                        {isOwnerRow ? (
                          <span className="px-2 py-1 rounded-[8px] border border-slate-800 text-[10px] font-medium text-slate-400">
                            Protected
                          </span>
                        ) : confirming ? (
                          <>
                            <button
                              type="button"
                              disabled={revokingEmail === r.email}
                              onClick={() => void handleRevoke(r.email)}
                              className="h-7 px-2 rounded-[8px] bg-rose-600 hover:bg-rose-500 text-[10px] font-medium text-white disabled:opacity-60"
                            >
                              {revokingEmail === r.email ? '…' : 'Confirm'}
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmEmail(null)}
                              className="h-7 px-2 rounded-[8px] border border-slate-700 hover:bg-slate-800 text-[10px] text-slate-300"
                            >
                              Cancel
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              disabled={togglingEmail === r.email}
                              onClick={() => void handleSetStatus(r.email, isOnHold ? 'active' : 'on_hold')}
                              className={`h-7 px-2 rounded-[8px] border text-[10px] font-medium inline-flex items-center gap-1 disabled:opacity-60 ${
                                isOnHold
                                  ? 'border-emerald-500/35 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-300'
                                  : 'border-amber-500/35 bg-amber-500/10 hover:bg-amber-500/20 text-amber-300'
                              }`}
                            >
                              {isOnHold ? <PlayCircle size={11} /> : <PauseCircle size={11} />}
                              {togglingEmail === r.email ? '…' : isOnHold ? 'Resume' : 'Hold'}
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmEmail(r.email)}
                              className="h-7 px-2 rounded-[8px] border border-rose-500/35 bg-rose-500/10 hover:bg-rose-500/20 text-[10px] font-medium text-rose-300 inline-flex items-center gap-1"
                            >
                              <Trash2 size={11} />
                              Revoke
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
