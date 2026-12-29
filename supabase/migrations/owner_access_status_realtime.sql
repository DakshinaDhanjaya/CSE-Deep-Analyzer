-- =============================================================================
-- CSE Deep Analyzer — Member Hold/Resume Status & Instant Realtime Revocation
-- =============================================================================
-- Run this script directly in the Supabase SQL Editor AFTER running:
--   1. `supabase/migrations/private_email_allowlist_rls.sql`
--   2. `supabase/migrations/owner_access_manager_rpc.sql`
-- Idempotent: safe to re-run multiple times.
--
-- IMPORTANT:
--   No personal emails are hardcoded in this migration. Your existing
--   owner row (`role = 'owner'`) automatically defaults to `status = 'active'`.
--   If you have not promoted your owner account yet, replace the placeholder
--   in `owner_access_manager_rpc.sql` (line 51) first.
-- =============================================================================

-- 1. Add `status` column ('active' | 'on_hold') to public.allowed_emails
ALTER TABLE public.allowed_emails
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'allowed_emails_status_check'
          AND conrelid = 'public.allowed_emails'::regclass
    ) THEN
        ALTER TABLE public.allowed_emails
            ADD CONSTRAINT allowed_emails_status_check
            CHECK (status IN ('active', 'on_hold'));
    END IF;
END $$;

-- Re-enforce strict table lockdown (zero direct policies for anon/authenticated)
ALTER TABLE public.allowed_emails ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS public_read ON public.allowed_emails;
DROP POLICY IF EXISTS allowed_read ON public.allowed_emails;
DROP POLICY IF EXISTS owner_read ON public.allowed_emails;
DROP POLICY IF EXISTS owner_write ON public.allowed_emails;
REVOKE ALL ON TABLE public.allowed_emails FROM PUBLIC, anon, authenticated;

-- 2. Update allowlist check helper: strictly requires status = 'active'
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
              AND ae.status = 'active'
        )
    );
$$;

REVOKE ALL ON FUNCTION public.is_allowed_user() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.is_allowed_user() TO authenticated;

-- 3. Update owner check helper: strictly requires role = 'owner' AND status = 'active'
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
              AND ae.status = 'active'
        )
    );
$$;

REVOKE ALL ON FUNCTION public.is_owner_user() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.is_owner_user() TO authenticated;

-- 4. Drop & recreate admin_list_allowed_emails() with `status` column
DROP FUNCTION IF EXISTS public.admin_list_allowed_emails();

CREATE FUNCTION public.admin_list_allowed_emails()
RETURNS TABLE (
    email      TEXT,
    label      TEXT,
    role       TEXT,
    status     TEXT,
    created_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public
AS $$
#variable_conflict use_column
BEGIN
    IF NOT public.is_owner_user() THEN
        RAISE EXCEPTION 'Forbidden: owner access required';
    END IF;

    RETURN QUERY
    SELECT ae.email, ae.label, ae.role, ae.status, ae.created_at
      FROM public.allowed_emails ae
     ORDER BY CASE WHEN ae.role = 'owner' THEN 1 ELSE 0 END DESC,
              ae.created_at DESC;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_list_allowed_emails() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_list_allowed_emails() TO authenticated;

-- 5. Drop & recreate admin_add_allowed_email() with `status` column (zero ambiguity)
DROP FUNCTION IF EXISTS public.admin_add_allowed_email(TEXT, TEXT);

CREATE FUNCTION public.admin_add_allowed_email(
    p_email TEXT,
    p_label TEXT DEFAULT 'Invited'
)
RETURNS TABLE (
    email      TEXT,
    label      TEXT,
    role       TEXT,
    status     TEXT,
    created_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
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

    INSERT INTO public.allowed_emails (email, label, role, status)
    VALUES (v_email, v_label, 'member', 'active')
    ON CONFLICT ON CONSTRAINT allowed_emails_pkey DO UPDATE
        SET label = CASE
            WHEN nullif(btrim(coalesce(p_label, '')), '') IS NOT NULL THEN btrim(p_label)
            ELSE public.allowed_emails.label
        END;

    RETURN QUERY
    SELECT ae.email, ae.label, ae.role, ae.status, ae.created_at
      FROM public.allowed_emails ae
     WHERE lower(ae.email) = v_email;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_add_allowed_email(TEXT, TEXT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_add_allowed_email(TEXT, TEXT) TO authenticated;

-- 6. New owner-only RPC: Hold or Resume member access ('active' | 'on_hold')
DROP FUNCTION IF EXISTS public.admin_set_allowed_email_status(TEXT, TEXT);

CREATE FUNCTION public.admin_set_allowed_email_status(
    p_email  TEXT,
    p_status TEXT
)
RETURNS TABLE (
    email      TEXT,
    label      TEXT,
    role       TEXT,
    status     TEXT,
    created_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
DECLARE
    v_email  TEXT := lower(btrim(coalesce(p_email, '')));
    v_status TEXT := lower(btrim(coalesce(p_status, '')));
    v_role   TEXT;
BEGIN
    IF NOT public.is_owner_user() THEN
        RAISE EXCEPTION 'Forbidden: owner access required';
    END IF;

    IF v_email = '' THEN
        RAISE EXCEPTION 'Invalid email address';
    END IF;

    IF v_status NOT IN ('active', 'on_hold') THEN
        RAISE EXCEPTION 'Invalid status: must be active or on_hold';
    END IF;

    SELECT ae.role
      INTO v_role
      FROM public.allowed_emails ae
     WHERE lower(ae.email) = v_email;

    IF v_role IS NULL THEN
        RAISE EXCEPTION 'Email not found on allowlist';
    END IF;

    IF v_role = 'owner' AND v_status <> 'active' THEN
        RAISE EXCEPTION 'Cannot place owner account on hold';
    END IF;

    UPDATE public.allowed_emails ae
       SET status = v_status
     WHERE lower(ae.email) = v_email;

    RETURN QUERY
    SELECT ae.email, ae.label, ae.role, ae.status, ae.created_at
      FROM public.allowed_emails ae
     WHERE lower(ae.email) = v_email;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_set_allowed_email_status(TEXT, TEXT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_set_allowed_email_status(TEXT, TEXT) TO authenticated;

-- 7. Re-assert admin_remove_allowed_email() (blocks removing owner or self)
CREATE OR REPLACE FUNCTION public.admin_remove_allowed_email(
    p_email TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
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

-- 8. Enable Supabase Realtime publication for public.allowed_emails (safe/idempotent)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'supabase_realtime') THEN
        ALTER PUBLICATION supabase_realtime ADD TABLE public.allowed_emails;
    END IF;
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- 9. Refresh PostgREST schema cache so RPC return columns stay in sync immediately
NOTIFY pgrst, 'reload schema';
