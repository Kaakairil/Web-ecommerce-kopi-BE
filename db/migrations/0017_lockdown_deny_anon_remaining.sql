-- 0017: extend deny_anon_all to tables that had RLS enabled but no policy
-- (events, payments, refresh_tokens, schema_migrations). Defense-in-depth:
-- anon/authenticated stay at zero rows even if the Data API or a stray
-- grant ever reaches these tables. Mirrors the 0004 pattern exactly.
DROP POLICY IF EXISTS deny_anon_all ON events;
DROP POLICY IF EXISTS deny_anon_all ON payments;
DROP POLICY IF EXISTS deny_anon_all ON refresh_tokens;
DROP POLICY IF EXISTS deny_anon_all ON schema_migrations;

CREATE POLICY deny_anon_all ON events FOR SELECT TO anon USING (false);
CREATE POLICY deny_anon_all ON payments FOR SELECT TO anon USING (false);
CREATE POLICY deny_anon_all ON refresh_tokens FOR SELECT TO anon USING (false);
CREATE POLICY deny_anon_all ON schema_migrations FOR SELECT TO anon USING (false);
