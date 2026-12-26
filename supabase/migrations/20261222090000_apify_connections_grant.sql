-- Signed-in users reach their own Apify connection through RLS (see the foundation
-- migration). Newer Supabase projects do not grant table access by default, so
-- grant it explicitly, as research_execution does for the other tables.
grant select, insert, update, delete on public.apify_connections to authenticated;
