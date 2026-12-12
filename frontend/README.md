# VeriStack frontend

Next.js app for the VeriStack feature store. See the [root README](../README.md) for setup.

```bash
cp .env.example .env.local
npm install
npm run dev
```

Set `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` to require sign-in;
leave them empty for local dev (with `AUTH_DISABLED=true` on the API).
