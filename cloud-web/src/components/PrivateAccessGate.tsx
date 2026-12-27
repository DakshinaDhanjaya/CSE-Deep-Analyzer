import React, { useEffect, useState } from 'react';
import { Lock, LogOut, ShieldAlert } from 'lucide-react';
import { useAuth } from '../lib/auth.tsx';
import { supabase } from '../lib/supabase.ts';

const env = (import.meta as { env?: Record<string, string | undefined> }).env ?? {};
// Enabled by default; set VITE_PRIVATE_ACCESS_GATE=false only to disable the UI gate.
// Note: Supabase RLS remains the authoritative security boundary regardless of this flag.
const GATE_ENABLED = String(env.VITE_PRIVATE_ACCESS_GATE ?? 'true').toLowerCase() !== 'false';

type AccessState = 'checking' | 'signed_out' | 'allowed' | 'denied';

export default function PrivateAccessGate({ children }: { children: React.ReactNode }) {
  const { user, loading: authLoading, setIsOwner, signInWithGoogle, signOut } = useAuth();
  const [accessState, setAccessState] = useState<AccessState>('checking');
  const [checkError, setCheckError] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);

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
      return;
    }

    let cancelled = false;
    setAccessState('checking');
    setIsOwner(false);
    setCheckError(null);

    Promise.resolve(supabase.rpc('is_allowed_user'))
      .then(async ({ data, error }) => {
        if (cancelled) return;
        if (error) {
          // Fail closed if the allowlist RPC errors or has not been migrated yet.
          setCheckError('Unable to verify account access right now.');
          setIsOwner(false);
          setAccessState('denied');
          return;
        }
        if (data !== true) {
          setIsOwner(false);
          setAccessState('denied');
          return;
        }
        // Only check owner role after authenticated AND allowlisted; fail closed on error.
        try {
          const ownerRes = await supabase!.rpc('is_owner_user');
          if (!cancelled) {
            setIsOwner(!ownerRes.error && ownerRes.data === true);
          }
        } catch {
          if (!cancelled) setIsOwner(false);
        }
        if (!cancelled) setAccessState('allowed');
      })
      .catch(() => {
        if (cancelled) return;
        setCheckError('Unable to verify account access right now.');
        setIsOwner(false);
        setAccessState('denied');
      });

    return () => {
      cancelled = true;
    };
  }, [user, authLoading, setIsOwner]);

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
          <div className="mx-auto w-12 h-12 rounded-xl border border-blue-500/30 bg-blue-500/10 flex items-center justify-center text-blue-400">
            <Lock size={22} />
          </div>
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
            Signed in as{' '}
            <span className="font-mono text-white font-medium break-all">
              {user?.email || 'unknown account'}
            </span>
            . This private instance is invite-only.
          </p>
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
