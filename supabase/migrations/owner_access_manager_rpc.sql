-- =============================================================================
-- CSE Deep Analyzer — Owner-Only Invite & Access Manager RPC Migration
-- =============================================================================
-- Run this script directly in the Supabase SQL Editor AFTER running
-- `supabase/migrations/private_email_allowlist_rls.sql`.
-- Idempotent: safe to re-run multiple times.
--
-- IMPORTANT:
--   Replace '[YOUR_PRIMARY_GMAIL@gmail.com]' below with your actual primary
--   Google account email BEFORE executing this script.
--
-- Security Model:
--   - `public.allowed_emails` keeps RLS enabled with ZERO direct table policies
--     for `anon` or `authenticated`.
--   - All Cloud Web access goes exclusively through SECURITY DEFINER RPCs
--     locked to `public.is_owner_user()` (`role = 'owner'`).
--   - Local desktop workbench calls Supabase REST using SUPABASE_SERVICE_ROLE_KEY
--     which bypasses RLS.
-- =============================================================================

-- 1. Add `role` column ('owner' | 'member') to public.allowed_emails
ALTER TABLE public.allowed_emails
    ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'member';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'allowed_emails_role_check'
          AND conrelid = 'public.allowed_emails'::regclass
    ) THEN
        ALTER TABLE public.allowed_emails
            ADD CONSTRAINT allowed_emails_role_check
            CHECK (role IN ('owner', 'member'));
    END IF;
END $$;

-- Re-enforce strict table lockdown (no direct SELECT/INSERT/UPDATE/DELETE)
ALTER TABLE public.allowed_emails ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS public_read ON public.allowed_emails;
DROP POLICY IF EXISTS allowed_read ON public.allowed_emails;
DROP POLICY IF EXISTS owner_read ON public.allowed_emails;
DROP POLICY IF EXISTS owner_write ON public.allowed_emails;
REVOKE ALL ON TABLE public.allowed_emails FROM PUBLIC, anon, authenticated;

-- 2. Promote primary owner account (REPLACE placeholder email before running!)
UPDATE public.allowed_emails
   SET role = 'owner',
       label = COALESCE(NULLIF(label, ''), 'Owner')
 WHERE lower(email) = lower('[YOUR_PRIMARY_GMAIL@gmail.com]');

-- 3. Owner verification helper (SECURITY DEFINER, fails closed)
CREATE OR REPLACE FUNCTION public.is_owner_user()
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
              AND ae.role = 'owner'
        )
    );
$$;

REVOKE ALL ON FUNCTION public.is_owner_user() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.is_owner_user() TO authenticated;

-- 4. Owner-only RPC: List all allowed emails (owner first, newest first)
CREATE OR REPLACE FUNCTION public.admin_list_allowed_emails()
RETURNS TABLE (
    email      TEXT,
    label      TEXT,
    role       TEXT,
    created_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public
AS $$
BEGIN
    IF NOT public.is_owner_user() THEN
        RAISE EXCEPTION 'Forbidden: owner access required';
    END IF;

    RETURN QUERY
    SELECT ae.email, ae.label, ae.role, ae.created_at
      FROM public.allowed_emails ae
     ORDER BY CASE WHEN ae.role = 'owner' THEN 1 ELSE 0 END DESC,
              ae.created_at DESC;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_list_allowed_emails() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_list_allowed_emails() TO authenticated;

-- 5. Owner-only RPC: Add or relabel an invited member (never overwrites 'owner')
CREATE OR REPLACE FUNCTION public.admin_add_allowed_email(
    p_email TEXT,
    p_label TEXT DEFAULT 'Invited'
)
RETURNS TABLE (
    email      TEXT,
    label      TEXT,
    role       TEXT,
    created_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_email TEXT := lower(btrim(coalesce(p_email, '')));
    v_label TEXT := nullif(btrim(coalesce(p_label, '')), '');
BEGIN
    IF NOT public.is_owner_user() THEN
        RAISE EXCEPTION 'Forbidden: owner access required';
    END IF;

    IF v_email = '' OR v_email !~* '^[^@\s]+@[^@\s]+\.[^@\s]+$' THEN
        RAISE EXCEPTION 'Invalid email address';
    END IF;

    IF v_label IS NULL THEN
        v_label := 'Invited';
    END IF;

    INSERT INTO public.allowed_emails (email, label, role)
    VALUES (v_email, v_label, 'member')
    ON CONFLICT (email) DO UPDATE
        SET label = CASE
            WHEN nullif(btrim(coalesce(p_label, '')), '') IS NOT NULL THEN btrim(p_label)
            ELSE public.allowed_emails.label
        END;

    RETURN QUERY
    SELECT ae.email, ae.label, ae.role, ae.created_at
      FROM public.allowed_emails ae
     WHERE lower(ae.email) = v_email;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_add_allowed_email(TEXT, TEXT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_add_allowed_email(TEXT, TEXT) TO authenticated;

-- 6. Owner-only RPC: Remove a member (strictly blocks removing owner / self)
CREATE OR REPLACE FUNCTION public.admin_remove_allowed_email(
    p_email TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_email   TEXT := lower(btrim(coalesce(p_email, '')));
    v_caller  TEXT := lower(coalesce(auth.jwt() ->> 'email', ''));
    v_role    TEXT;
    v_deleted INT := 0;
BEGIN
    IF NOT public.is_owner_user() THEN
        RAISE EXCEPTION 'Forbidden: owner access required';
    END IF;

    IF v_email = '' THEN
        RAISE EXCEPTION 'Invalid email address';
    END IF;

    SELECT ae.role
      INTO v_role
      FROM public.allowed_emails ae
     WHERE lower(ae.email) = v_email;

    IF v_role = 'owner' OR v_email = v_caller THEN
        RAISE EXCEPTION 'Cannot remove owner account';
    END IF;

    DELETE FROM public.allowed_emails ae
     WHERE lower(ae.email) = v_email
       AND ae.role <> 'owner';

    GET DIAGNOSTICS v_deleted = ROW_COUNT;
    RETURN v_deleted > 0;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_remove_allowed_email(TEXT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_remove_allowed_email(TEXT) TO authenticated;
