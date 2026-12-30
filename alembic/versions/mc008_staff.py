"""Narrow account operations for the existing read-only users table."""

from alembic import op

revision = "mc008"
down_revision = "mc007"

MANAGE = """
CREATE FUNCTION public.meru_manage_staff(sid text, op text, target integer, address text, access_role text, invite text)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE result integer;
BEGIN
 IF NOT EXISTS (
   SELECT 1 FROM public.admin_sessions s JOIN public.users u ON u.id=s.user_id
   WHERE s.digest=sid AND u.role='admin' AND u.is_active
   AND s.expires>now() AND s.last_seen>now()-interval '15 minutes'
 ) THEN RETURN NULL; END IF;
 IF op='invite' AND access_role IN ('case_reader','case_editor') AND invite ~ '^[a-f0-9]{64}$' THEN
   INSERT INTO public.users(email,password_hash,role,is_active)
     VALUES(lower(address),'invite:'||invite,access_role,true) ON CONFLICT(email) DO NOTHING RETURNING id INTO result;
   IF result IS NOT NULL THEN
     INSERT INTO public.admin_factors(user_id,activation_hash) VALUES(result,invite);
   END IF;
   RETURN result;
 END IF;
 IF op='access' AND access_role IN ('case_reader','case_editor') THEN
   UPDATE public.users SET role=access_role WHERE id=target AND role IN ('case_reader','case_editor') RETURNING id INTO result;
 ELSIF op IN ('disable','enable') THEN
   UPDATE public.users SET is_active=(op='enable') WHERE id=target AND role IN ('case_reader','case_editor') RETURNING id INTO result;
 ELSIF op='renew' AND invite ~ '^[a-f0-9]{64}$' THEN
   UPDATE public.users SET password_hash='invite:'||invite,updated_at=now()
     WHERE id=target AND is_active AND role IN ('case_reader','case_editor') AND password_hash LIKE 'invite:%' RETURNING id INTO result;
   IF result IS NOT NULL THEN
     UPDATE public.admin_factors SET activation_hash=invite WHERE user_id=result;
   END IF;
 END IF;
 IF result IS NOT NULL THEN
   DELETE FROM public.admin_sessions WHERE user_id=result;
   UPDATE public.admin_factors SET challenge_hash=NULL,challenge_expires=NULL,pending_seed=NULL WHERE user_id=result;
 END IF;
 RETURN result;
END $$"""

ACCEPT = """
CREATE FUNCTION public.meru_accept_staff(target integer, invite text, pw text)
RETURNS integer LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 UPDATE public.users SET password_hash=pw,updated_at=now()
 WHERE id=target AND is_active AND role IN ('case_reader','case_editor')
 AND password_hash='invite:'||invite AND updated_at>now()-interval '24 hours'
 AND pw LIKE '$argon2id$%' RETURNING id
$$"""

STATEMENTS = [MANAGE, ACCEPT]
for signature in (
    "meru_manage_staff(text,text,integer,text,text,text)",
    "meru_accept_staff(integer,text,text)",
):
    STATEMENTS += [
        f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC",
        f"GRANT EXECUTE ON FUNCTION public.{signature} TO meru_app",
    ]


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        for stmt in STATEMENTS:
            op.execute(stmt)


def downgrade():
    raise RuntimeError("Retain enrolled staff and roll back application separately.")
