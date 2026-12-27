import React, { createContext, useContext, useEffect, useState } from 'react';
import type { User } from '@supabase/supabase-js';
import type { UserProfile } from '../types.ts';
import { supabase } from './supabase.ts';

interface AuthContextValue {
  user: User | null;
  profile: UserProfile | null;
  loading: boolean;
  isOwner: boolean;
  setIsOwner: (v: boolean) => void;
  signInWithGoogle: (redirectPath?: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  profile: null,
  loading: false,
  isOwner: false,
  setIsOwner: () => {},
  signInWithGoogle: async () => {},
  signOut: async () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(Boolean(supabase));
  const [isOwner, setIsOwner] = useState(false);

  const fetchProfile = async (u: User | null) => {
    if (!supabase || !u) {
      setProfile(null);
      return;
    }
    const { data } = await supabase
      .from('user_profiles')
      .select('id, email, display_name, avatar_url, default_fee_pct, default_wht_pct')
      .eq('id', u.id)
      .maybeSingle();
    if (data) {
      setProfile(data as UserProfile);
    } else {
      setProfile({
        id: u.id,
        email: u.email ?? null,
        display_name: (u.user_metadata?.full_name as string) || (u.user_metadata?.name as string) || u.email || null,
        avatar_url: (u.user_metadata?.avatar_url as string) || (u.user_metadata?.picture as string) || null,
        default_fee_pct: 1.12,
        default_wht_pct: 15.0,
      });
    }
  };

  useEffect(() => {
    if (!supabase) {
      setLoading(false);
      return;
    }
    supabase.auth.getSession().then(({ data }) => {
      const u = data.session?.user ?? null;
      setUser(u);
      void fetchProfile(u);
      setLoading(false);
    });
    const { data: listener } = supabase.auth.onAuthStateChange((_event, session) => {
      const u = session?.user ?? null;
      setUser(u);
      if (!u) setIsOwner(false);
      void fetchProfile(u);
      setLoading(false);
    });
    return () => {
      listener.subscription.unsubscribe();
    };
  }, []);

  const signInWithGoogle = async (redirectPath?: string) => {
    if (!supabase) return;
    const target = `${window.location.origin}${redirectPath || window.location.pathname + window.location.search}`;
    await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo: target },
    });
  };

  const signOut = async () => {
    if (!supabase) return;
    await supabase.auth.signOut();
    setUser(null);
    setProfile(null);
    setIsOwner(false);
  };

  return (
    <AuthContext.Provider value={{ user, profile, loading, isOwner, setIsOwner, signInWithGoogle, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
