\getenv app_user POSTGRES_APP_USER

CREATE TABLE IF NOT EXISTS public.beta_invites (
  id text PRIMARY KEY CHECK (id ~ '^[a-f0-9]{16}$'),
  digest text NOT NULL CHECK (digest ~ '^[a-f0-9]{64}$'),
  remaining integer NOT NULL CHECK (remaining BETWEEN 0 AND 100),
  created_at timestamptz,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz
);
CREATE TABLE IF NOT EXISTS public.beta_redemptions (
  invite_id text NOT NULL REFERENCES public.beta_invites(id),
  session_id text NOT NULL CHECK (session_id ~ '^[a-f0-9]{64}$'),
  redeemed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (invite_id, session_id)
);
GRANT SELECT, INSERT, UPDATE ON public.beta_invites TO :"app_user";
GRANT SELECT, INSERT ON public.beta_redemptions TO :"app_user";
