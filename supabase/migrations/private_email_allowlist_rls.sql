-- =============================================================================
-- CSE Deep Analyzer — Private Gmail Allowlist & Strict RLS Lockdown
-- =============================================================================
-- Run this script directly in the Supabase SQL Editor.
-- Idempotent: safe to re-run multiple times.
--
-- IMPORTANT:
--   1. Replace '[YOUR_PRIMARY_GMAIL@gmail.com]' below with your actual Google
--      account email BEFORE running this script.
--   2. Local-to-cloud sync (`server/services/cloud_sync.py`) uses
--      SUPABASE_SERVICE_ROLE_KEY, which bypasses RLS — local sync keeps working.
--   3. Because `public.allowed_emails` has RLS enabled with NO SELECT policies
--      for anon or authenticated, allowlisted users cannot enumerate other emails.
-- =============================================================================

-- 1. Allowlist table (lowercase enforced)
CREATE TABLE IF NOT EXISTS public.allowed_emails (
    email      TEXT PRIMARY KEY CHECK (email = lower(email)),
    label      TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.allowed_emails ENABLE ROW LEVEL SECURITY;

-- Drop any accidental open policies on allowed_emails (no SELECT for anon/authenticated)
DROP POLICY IF EXISTS public_read ON public.allowed_emails;
DROP POLICY IF EXISTS allowed_read ON public.allowed_emails;
REVOKE ALL ON TABLE public.allowed_emails FROM PUBLIC, anon, authenticated;

-- Seed owner account (REPLACE placeholder email before executing!)
INSERT INTO public.allowed_emails (email, label)
VALUES (lower('[YOUR_PRIMARY_GMAIL@gmail.com]'), 'Owner')
ON CONFLICT (email) DO NOTHING;

-- 2. Security-definer allowlist check helper (safe for RLS policies & RPC)
CREATE OR REPLACE FUNCTION public.is_allowed_user()
RETURNS BOOLEAN
LANGUAGE sql
SECURITY DEFINER
STABLE
SET search_path = public
AS $$
    SELECT (
        auth.role() = 'authenticated'
        AND EXISTS (
            SELECT 1
            FROM public.allowed_emails ae
            WHERE lower(ae.email) = lower(coalesce(auth.jwt() ->> 'email', ''))
        )
    );
$$;

REVOKE ALL ON FUNCTION public.is_allowed_user() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.is_allowed_user() TO authenticated;

-- 3. Revoke all direct table privileges from anon
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon;

-- 4. Lock down EVERY analytical table (SELECT only for allowlisted authenticated users)
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'sync_metadata',
        'companies',
        'reports',
        'computed_ratios',
        'merged_fundamentals',
        'scores',
        'sector_benchmarks',
        'macro_official_indicators',
        'macro_regime_snapshots',
        'macro_event_overlays',
        'calibration',
        'prices_daily',
        'price_monthly',
        'optimizer_inputs',
        'technical_signals_latest',
        'announcements',
        'report_qualitative_scans'
    ]
    LOOP
        IF to_regclass('public.' || tbl) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('DROP POLICY IF EXISTS public_read ON public.%I;', tbl);
            EXECUTE format('DROP POLICY IF EXISTS anon_read ON public.%I;', tbl);
            EXECUTE format('DROP POLICY IF EXISTS private_allowlist_read ON public.%I;', tbl);
            EXECUTE format(
                'CREATE POLICY private_allowlist_read ON public.%I FOR SELECT TO authenticated USING (public.is_allowed_user());',
                tbl
            );
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon;', tbl);
        END IF;
    END LOOP;
END $$;

-- 5. Tighten EVERY user-owned table (must be owner AND allowlisted)
DO $$
BEGIN
    IF to_regclass('public.user_profiles') IS NOT NULL THEN
        ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS owner_all ON public.user_profiles;
        CREATE POLICY owner_all ON public.user_profiles
            FOR ALL TO authenticated
            USING (auth.uid() = id AND public.is_allowed_user())
            WITH CHECK (auth.uid() = id AND public.is_allowed_user());
        REVOKE ALL ON TABLE public.user_profiles FROM anon;
    END IF;
END $$;

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'user_watchlist',
        'user_holdings',
        'user_transactions',
        'optimizer_scenarios',
        'comparison_history'
    ]
    LOOP
        IF to_regclass('public.' || tbl) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('DROP POLICY IF EXISTS owner_all ON public.%I;', tbl);
            EXECUTE format(
                'CREATE POLICY owner_all ON public.%I FOR ALL TO authenticated USING (auth.uid() = user_id AND public.is_allowed_user()) WITH CHECK (auth.uid() = user_id AND public.is_allowed_user());',
                tbl
            );
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon;', tbl);
        END IF;
    END LOOP;
END $$;

-- =============================================================================
-- Quick Management Snippets (run manually when inviting / removing users)
-- =============================================================================
-- Add a tester / recruiter:
--   INSERT INTO public.allowed_emails (email, label)
--   VALUES (lower('friend@gmail.com'), 'Tester')
--   ON CONFLICT (email) DO NOTHING;
--
-- Remove access immediately:
--   DELETE FROM public.allowed_emails WHERE lower(email) = lower('friend@gmail.com');
--
-- List invited users (admin SQL editor only):
--   SELECT email, label, created_at FROM public.allowed_emails ORDER BY created_at DESC;
