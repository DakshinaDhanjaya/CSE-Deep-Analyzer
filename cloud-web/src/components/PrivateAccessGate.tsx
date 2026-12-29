import React, { useCallback, useEffect, useRef, useState } from 'react';
import { LogOut, ShieldAlert } from 'lucide-react';
import { useAuth } from '../lib/auth.tsx';
import { supabase } from '../lib/supabase.ts';

const env = (import.meta as { env?: Record<string, string | undefined> }).env ?? {};
// Enabled by default; set VITE_PRIVATE_ACCESS_GATE=false only to disable the UI gate.
// Note: Supabase RLS remains the authoritative security boundary regardless of this flag.
const GATE_ENABLED = String(env.VITE_PRIVATE_ACCESS_GATE ?? 'true').toLowerCase() !== 'false';
const POLL_INTERVAL_MS = 20_000;

type AccessState = 'checking' | 'signed_out' | 'allowed' | 'denied';

export default function PrivateAccessGate({ children }: { children: React.ReactNode }) {
  const { user, loading: authLoading, setIsOwner, signInWithGoogle, signOut } = useAuth();
  const [accessState, setAccessState] = useState<AccessState>('checking');
  const [checkError, setCheckError] = useState<string | null>(null);
  const [deniedMessage, setDeniedMessage] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const accessStateRef = useRef<AccessState>('checking');

  useEffect(() => {
    accessStateRef.current = accessState;
  }, [accessState]);

  const verifyAccess = useCallback(
    async (opts?: { silent?: boolean; reason?: 'hold_or_revoke' }) => {
      if (!GATE_ENABLED) {
        setAccessState('allowed');
        setIsOwner(false);
        return;
      }
      if (!supabase || !user) {
        setAccessState('signed_out');
        setIsOwner(false);
        setCheckError(null);
        setDeniedMessage(null);
        return;
      }

      if (!opts?.silent) {
        setAccessState('checking');
      }
      setCheckError(null);

      try {
        const { data, error } = await supabase.rpc('is_allowed_user');
        if (error) {
          setCheckError('Unable to verify account access right now.');
          setDeniedMessage(null);
          setIsOwner(false);
          setAccessState('denied');
          return;
        }
        if (data !== true) {
          const wasAllowed = accessStateRef.current === 'allowed';
          setIsOwner(false);
          setDeniedMessage(
            wasAllowed || opts?.reason === 'hold_or_revoke'
              ? 'Your access has been placed on hold or revoked by the owner.'
              : null,
          );
          setAccessState('denied');
          return;
        }
        try {
          const ownerRes = await supabase.rpc('is_owner_user');
          setIsOwner(!ownerRes.error && ownerRes.data === true);
        } catch {
          setIsOwner(false);
        }
        setDeniedMessage(null);
        setAccessState('allowed');
      } catch {
        setCheckError('Unable to verify account access right now.');
        setDeniedMessage(null);
        setIsOwner(false);
        setAccessState('denied');
      }
    },
    [user, setIsOwner],
  );

  useEffect(() => {
    if (!GATE_ENABLED) {
      setAccessState('allowed');
      setIsOwner(false);
      return;
    }
    if (authLoading) {
      setAccessState('checking');
      return;
    }
    if (!supabase || !user) {
      setAccessState('signed_out');
      setIsOwner(false);
      setCheckError(null);
      setDeniedMessage(null);
      return;
    }

    let cancelled = false;
    void verifyAccess();

    // 1. Supabase Realtime listener for immediate lockout on hold / revoke
    const myEmail = (user.email || '').trim().toLowerCase();
    const channel = supabase
      .channel(`allowed-emails-gate-${user.id}`)
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'allowed_emails' },
        (payload) => {
          if (cancelled) return;
          const rowNew = (payload.new || {}) as Record<string, unknown>;
          const rowOld = (payload.old || {}) as Record<string, unknown>;
          const changedEmail = String(rowNew.email ?? rowOld.email ?? '').trim().toLowerCase();
          if (changedEmail && myEmail && changedEmail === myEmail) {
            if (payload.eventType === 'DELETE') {
              setIsOwner(false);
              setDeniedMessage('Your access has been revoked by the owner.');
              setAccessState('denied');
              return;
            }
            if (String(rowNew.status ?? '').toLowerCase() === 'on_hold') {
              setIsOwner(false);
              setDeniedMessage('Your access has been placed on hold by the owner.');
              setAccessState('denied');
              return;
            }
          }
          void verifyAccess({ silent: true, reason: 'hold_or_revoke' });
        },
      )
      .subscribe();

    // 2. Re-verify immediately when tab regains visibility or window focus
    const onVisibility = () => {
      if (!cancelled && document.visibilityState === 'visible') {
        void verifyAccess({ silent: true, reason: 'hold_or_revoke' });
      }
    };
    const onFocus = () => {
      if (!cancelled) {
        void verifyAccess({ silent: true, reason: 'hold_or_revoke' });
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('focus', onFocus);

    // 3. Lightweight polling fallback (every 20s) in case Realtime WebSocket is delayed/blocked
    const pollId = window.setInterval(() => {
      if (!cancelled) {
        void verifyAccess({ silent: true, reason: 'hold_or_revoke' });
      }
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(pollId);
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('focus', onFocus);
      void supabase?.removeChannel(channel);
    };
  }, [user, authLoading, verifyAccess, setIsOwner]);

  if (!GATE_ENABLED || accessState === 'allowed') {
    return <>{children}</>;
  }

  const handleGoogleSignIn = async () => {
    setSigningIn(true);
    try {
      await signInWithGoogle();
    } finally {
      setSigningIn(false);
    }
  };

  if (accessState === 'checking') {
    return (
      <div className="min-h-screen w-full bg-[#06070A] text-slate-200 flex items-center justify-center p-6">
        <div className="flex flex-col items-center gap-3 text-center">
          <div className="w-7 h-7 rounded-full border-2 border-slate-700 border-t-blue-500 animate-spin" />
          <p className="text-xs font-mono uppercase tracking-widest text-slate-400">
            Checking session &amp; access…
          </p>
        </div>
      </div>
    );
  }

  if (accessState === 'signed_out') {
    return (
      <div className="min-h-screen w-full bg-[#06070A] text-slate-100 flex items-center justify-center p-6">
        <div className="w-full max-w-md rounded-2xl border border-slate-800/90 bg-[#0B0E14] p-8 shadow-2xl text-center space-y-6">
          <img
            src="/logo.svg"
            alt="CSE Deep Analyzer"
            width={48}
            height={48}
            className="mx-auto w-12 h-12 rounded-xl object-contain"
          />
          <div className="space-y-2">
            <p className="text-[10px] font-mono uppercase tracking-[0.2em] text-slate-500">
              CSE Deep Analyzer
            </p>
            <h1 className="text-xl font-semibold tracking-tight text-white">
              Private Research Instance
            </h1>
            <p className="text-sm text-slate-400 leading-relaxed">
              This environment is invite-only. Sign in with an authorized Google account to continue.
            </p>
          </div>
          <button
            type="button"
            disabled={signingIn}
            onClick={() => void handleGoogleSignIn()}
            className="w-full h-11 rounded-[10px] bg-[#2563EB] hover:bg-[#1D4ED8] disabled:opacity-60 text-white text-sm font-medium transition-colors flex items-center justify-center gap-2.5 cursor-pointer"
          >
            {signingIn ? 'Redirecting to Google…' : 'Continue with Google'}
          </button>
          {!supabase && (
            <p className="text-xs text-amber-400/90 font-mono">
              Supabase environment is not configured.
            </p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen w-full bg-[#06070A] text-slate-100 flex items-center justify-center p-6">
      <div className="w-full max-w-md rounded-2xl border border-rose-500/25 bg-[#0B0E14] p-8 shadow-2xl text-center space-y-6">
        <div className="mx-auto w-12 h-12 rounded-xl border border-rose-500/30 bg-rose-500/10 flex items-center justify-center text-rose-400">
          <ShieldAlert size={22} />
        </div>
        <div className="space-y-2">
          <h1 className="text-xl font-semibold tracking-tight text-white">
            Access Restricted
          </h1>
          <p className="text-sm text-slate-300 leading-relaxed">
            {deniedMessage || (
              <>
                Signed in as{' '}
                <span className="font-mono text-white font-medium break-all">
                  {user?.email || 'unknown account'}
                </span>
                . This private instance is invite-only.
              </>
            )}
          </p>
          {deniedMessage && (
            <p className="text-xs font-mono text-slate-400 break-all">
              {user?.email || ''}
            </p>
          )}
          {checkError && (
            <p className="text-xs font-mono text-amber-400/90 pt-1">
              {checkError}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={() => void signOut()}
          className="w-full h-11 rounded-[10px] border border-slate-700 bg-slate-900/70 hover:bg-slate-800 text-slate-100 text-sm font-medium transition-colors flex items-center justify-center gap-2 cursor-pointer"
        >
          <LogOut size={16} />
          Sign Out / Switch Google Account
        </button>
      </div>
    </div>
  );
}
