# CSE Deep Analyzer — Cloud Viewer (`cloud-web/`)

Zero-Python-backend React/Vite web app powered by **Supabase** (PostgreSQL + RLS + Google OAuth) and fed by one-way syncs from the local PC (`python scripts/push_to_cloud.py --apply`).

## Environment Variables
Only public browser-safe variables are used (never put `service_role` here):
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`

Copy `.env.example` to `.env.local` for local dev.

## Local Development
```bash
cd cloud-web
npm install
npm run dev
```

## Build & Tests
```bash
npm run typecheck
npm run test
npm run build
```

## Deploying on Vercel
- **Root Directory:** `cloud-web`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **Environment Variables:** `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`
- SPA deep-link rewrites are configured in `vercel.json`.

## Deploying on Cloudflare Pages
- **Root Directory:** `cloud-web`
- **Build Command:** `npm run build`
- **Build Output Directory:** `dist`
- **Environment Variables:** `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`
- SPA deep-link rewrites are configured in `public/_redirects`.

## Google OAuth Redirect URLs
In **Supabase Dashboard → Authentication → URL Configuration**, add:
- `http://localhost:5173/**`
- `https://<your-vercel-or-pages-domain>/**`

Then enable **Google** under **Authentication → Providers**.
