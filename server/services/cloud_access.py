"""Local backend service for managing Supabase `public.allowed_emails` via service_role."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx

from .cloud_sync import _get_supabase_creds

_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class CloudAccessError(Exception):
    """Base error for Cloud Access Manager operations."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def normalize_and_validate_email(email: str) -> str:
    norm = (email or '').strip().lower()
    if not norm or not _EMAIL_RE.match(norm):
        raise CloudAccessError('Please enter a valid email address.', status_code=400)
    return norm


def _creds_and_headers() -> tuple[str, Dict[str, str]]:
    url, service_key = _get_supabase_creds()
    if not url or not service_key:
        raise CloudAccessError(
            'SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured in .env to manage cloud access.',
            status_code=503,
        )
    headers = {
        'apikey': service_key,
        'Authorization': f'Bearer {service_key}',
        'Content-Type': 'application/json',
    }
    return url.rstrip('/'), headers


def list_allowed_emails(*, _client: Optional[httpx.Client] = None) -> List[Dict[str, Any]]:
    base_url, headers = _creds_and_headers()
    own_client = _client is None
    client = _client if _client is not None else httpx.Client(timeout=20.0)
    try:
        resp = client.get(
            f'{base_url}/rest/v1/allowed_emails?select=email,label,role,status,created_at&order=role.desc,created_at.desc',
            headers=headers,
        )
        if resp.status_code >= 400:
            raise CloudAccessError(
                f'Failed to load allowed emails from Supabase ({resp.status_code}): {resp.text[:300]}',
                status_code=502,
            )
        rows = resp.json()
        out: List[Dict[str, Any]] = []
        for row in rows if isinstance(rows, list) else []:
            out.append({
                'email': str(row.get('email') or '').lower(),
                'label': row.get('label') or '',
                'role': row.get('role') or 'member',
                'status': row.get('status') or 'active',
                'created_at': row.get('created_at'),
            })
        out.sort(key=lambda r: (0 if r['role'] == 'owner' else 1, str(r.get('created_at') or '')), reverse=False)
        # Keep owner first, then newest members first
        owners = [r for r in out if r['role'] == 'owner']
        members = sorted(
            [r for r in out if r['role'] != 'owner'],
            key=lambda r: str(r.get('created_at') or ''),
            reverse=True,
        )
        return owners + members
    except httpx.HTTPError as exc:
        raise CloudAccessError(f'Network error contacting Supabase: {exc}', status_code=502) from exc
    finally:
        if own_client:
            client.close()


def add_allowed_email(
    email: str,
    label: Optional[str] = 'Invited',
    *,
    _client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    norm_email = normalize_and_validate_email(email)
    clean_label = (label or '').strip()
    base_url, headers = _creds_and_headers()
    own_client = _client is None
    client = _client if _client is not None else httpx.Client(timeout=20.0)
    try:
        # Check existing row first so we never downgrade an existing 'owner' role
        check_resp = client.get(
            f'{base_url}/rest/v1/allowed_emails?email=eq.{quote(norm_email, safe="")}&select=email,label,role,status,created_at',
            headers=headers,
        )
        if check_resp.status_code >= 400:
            raise CloudAccessError(
                f'Failed to check existing email in Supabase ({check_resp.status_code}): {check_resp.text[:300]}',
                status_code=502,
            )
        existing_rows = check_resp.json()
        if isinstance(existing_rows, list) and existing_rows:
            existing = existing_rows[0]
            if not clean_label:
                return {
                    'email': str(existing.get('email') or norm_email).lower(),
                    'label': existing.get('label') or '',
                    'role': existing.get('role') or 'member',
                    'status': existing.get('status') or 'active',
                    'created_at': existing.get('created_at'),
                }
            # Update label only — never overwrite role
            patch_resp = client.patch(
                f'{base_url}/rest/v1/allowed_emails?email=eq.{quote(norm_email, safe="")}',
                headers={**headers, 'Prefer': 'return=representation'},
                json={'label': clean_label},
            )
            if patch_resp.status_code >= 400:
                raise CloudAccessError(
                    f'Failed to update allowed email ({patch_resp.status_code}): {patch_resp.text[:300]}',
                    status_code=502,
                )
            patched = patch_resp.json()
            row = patched[0] if isinstance(patched, list) and patched else {**existing, 'label': clean_label}
            return {
                'email': str(row.get('email') or norm_email).lower(),
                'label': row.get('label') or '',
                'role': row.get('role') or existing.get('role') or 'member',
                'status': row.get('status') or existing.get('status') or 'active',
                'created_at': row.get('created_at'),
            }

        eff_label = clean_label or 'Invited'
        ins_resp = client.post(
            f'{base_url}/rest/v1/allowed_emails?on_conflict=email',
            headers={**headers, 'Prefer': 'return=representation'},
            json={'email': norm_email, 'label': eff_label, 'role': 'member', 'status': 'active'},
        )
        if ins_resp.status_code >= 400:
            raise CloudAccessError(
                f'Failed to grant access in Supabase ({ins_resp.status_code}): {ins_resp.text[:300]}',
                status_code=502,
            )
        inserted = ins_resp.json()
        row = inserted[0] if isinstance(inserted, list) and inserted else {'email': norm_email, 'label': eff_label, 'role': 'member', 'status': 'active'}
        return {
            'email': str(row.get('email') or norm_email).lower(),
            'label': row.get('label') or eff_label,
            'role': row.get('role') or 'member',
            'status': row.get('status') or 'active',
            'created_at': row.get('created_at'),
        }
    except httpx.HTTPError as exc:
        raise CloudAccessError(f'Network error contacting Supabase: {exc}', status_code=502) from exc
    finally:
        if own_client:
            client.close()


def set_allowed_email_status(
    email: str,
    status: str,
    *,
    _client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    norm_email = normalize_and_validate_email(email)
    norm_status = (status or '').strip().lower()
    if norm_status not in ('active', 'on_hold'):
        raise CloudAccessError("Status must be 'active' or 'on_hold'.", status_code=400)
    base_url, headers = _creds_and_headers()
    own_client = _client is None
    client = _client if _client is not None else httpx.Client(timeout=20.0)
    try:
        check_resp = client.get(
            f'{base_url}/rest/v1/allowed_emails?email=eq.{quote(norm_email, safe="")}&select=email,label,role,status,created_at',
            headers=headers,
        )
        if check_resp.status_code >= 400:
            raise CloudAccessError(
                f'Failed to check email role in Supabase ({check_resp.status_code}): {check_resp.text[:300]}',
                status_code=502,
            )
        rows = check_resp.json()
        if not isinstance(rows, list) or not rows:
            raise CloudAccessError(f'Email {norm_email} is not on the allowlist.', status_code=404)
        existing = rows[0]
        if str(existing.get('role') or '').lower() == 'owner' and norm_status != 'active':
            raise CloudAccessError('Cannot place owner account on hold.', status_code=400)

        patch_resp = client.patch(
            f'{base_url}/rest/v1/allowed_emails?email=eq.{quote(norm_email, safe="")}',
            headers={**headers, 'Prefer': 'return=representation'},
            json={'status': norm_status},
        )
        if patch_resp.status_code >= 400:
            raise CloudAccessError(
                f'Failed to update member status in Supabase ({patch_resp.status_code}): {patch_resp.text[:300]}',
                status_code=502,
            )
        patched = patch_resp.json()
        if not isinstance(patched, list) or not patched:
            raise CloudAccessError(
                f'Status update did not affect any row for {norm_email}.',
                status_code=502,
            )
        row = patched[0]
        persisted_status = str(row.get('status') or '').strip().lower()
        if persisted_status != norm_status:
            raise CloudAccessError(
                f"Status update did not persist for {norm_email} (expected '{norm_status}', got '{persisted_status or 'empty'}').",
                status_code=502,
            )
        return {
            'email': str(row.get('email') or norm_email).lower(),
            'label': row.get('label') or '',
            'role': row.get('role') or existing.get('role') or 'member',
            'status': persisted_status,
            'created_at': row.get('created_at'),
        }
    except httpx.HTTPError as exc:
        raise CloudAccessError(f'Network error contacting Supabase: {exc}', status_code=502) from exc
    finally:
        if own_client:
            client.close()


def remove_allowed_email(
    email: str,
    *,
    _client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    norm_email = normalize_and_validate_email(email)
    base_url, headers = _creds_and_headers()
    own_client = _client is None
    client = _client if _client is not None else httpx.Client(timeout=20.0)
    try:
        check_resp = client.get(
            f'{base_url}/rest/v1/allowed_emails?email=eq.{quote(norm_email, safe="")}&select=email,role',
            headers=headers,
        )
        if check_resp.status_code >= 400:
            raise CloudAccessError(
                f'Failed to check email role in Supabase ({check_resp.status_code}): {check_resp.text[:300]}',
                status_code=502,
            )
        rows = check_resp.json()
        if not isinstance(rows, list) or not rows:
            raise CloudAccessError(f'Email {norm_email} is not on the allowlist.', status_code=404)
        if str(rows[0].get('role') or '').lower() == 'owner':
            raise CloudAccessError('Cannot remove owner account.', status_code=400)

        del_resp = client.delete(
            f'{base_url}/rest/v1/allowed_emails?email=eq.{quote(norm_email, safe="")}&role=neq.owner',
            headers={**headers, 'Prefer': 'return=representation'},
        )
        if del_resp.status_code >= 400:
            raise CloudAccessError(
                f'Failed to revoke access in Supabase ({del_resp.status_code}): {del_resp.text[:300]}',
                status_code=502,
            )
        deleted = del_resp.json()
        return {'deleted': bool(deleted), 'email': norm_email}
    except httpx.HTTPError as exc:
        raise CloudAccessError(f'Network error contacting Supabase: {exc}', status_code=502) from exc
    finally:
        if own_client:
            client.close()
