-- Scope CC Tax bookkeeping by taxpayer so two clients can share a tax year
-- without mixing records. Existing year-only rows are assigned to a dedicated
-- legacy client. That client has no SSN, filing status, or address.

CREATE TABLE IF NOT EXISTS public.clients (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  preparer_id uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  first_name text NOT NULL,
  last_name text NOT NULL,
  email text,
  phone text,
  ssn_last4 text,
  date_of_birth date,
  filing_status text,
  num_dependents integer,
  occupation text,
  street_address text,
  city text,
  state text,
  zip text,
  spouse_first_name text,
  spouse_last_name text,
  spouse_ssn_last4 text,
  spouse_date_of_birth date,
  spouse_occupation text,
  engagement_notes text,
  referral_source text,
  control_center_client_id text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.tax_returns (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid REFERENCES public.clients(id) ON DELETE CASCADE NOT NULL,
  tax_year integer NOT NULL,
  status text NOT NULL DEFAULT 'draft'
    CHECK (status IN (
      'draft','documents_requested','questionnaire_sent',
      'in_progress','under_review','complete'
    )),
  workflow_state jsonb NOT NULL DEFAULT '{}'::jsonb,
  optimization_questions jsonb NOT NULL DEFAULT '[]'::jsonb,
  optimization_responses jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (client_id, tax_year)
);

CREATE TABLE IF NOT EXISTS public.portal_tokens (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  return_id uuid REFERENCES public.tax_returns(id) ON DELETE CASCADE NOT NULL,
  token text UNIQUE NOT NULL,
  token_type text NOT NULL CHECK (token_type IN ('upload', 'questionnaire')),
  expires_at timestamptz NOT NULL DEFAULT (now() + interval '7 days'),
  used_at timestamptz,
  revoked_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.portal_uploads (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  return_id uuid REFERENCES public.tax_returns(id) ON DELETE CASCADE NOT NULL,
  token_id uuid REFERENCES public.portal_tokens(id) ON DELETE SET NULL,
  storage_path text NOT NULL,
  original_name text NOT NULL,
  file_size bigint,
  uploaded_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tax_returns ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.portal_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.portal_uploads ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'clients' AND policyname = 'Allow all access to clients'
  ) THEN
    CREATE POLICY "Allow all access to clients" ON public.clients FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'tax_returns' AND policyname = 'Allow all access to tax_returns'
  ) THEN
    CREATE POLICY "Allow all access to tax_returns" ON public.tax_returns FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'portal_tokens' AND policyname = 'Allow all access to portal_tokens'
  ) THEN
    CREATE POLICY "Allow all access to portal_tokens" ON public.portal_tokens FOR ALL USING (true) WITH CHECK (true);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'portal_uploads' AND policyname = 'Allow all access to portal_uploads'
  ) THEN
    CREATE POLICY "Allow all access to portal_uploads" ON public.portal_uploads FOR ALL USING (true) WITH CHECK (true);
  END IF;
END $$;

INSERT INTO public.clients (id, first_name, last_name, engagement_notes)
VALUES (
  'a0000000-0000-4000-8000-000000000001',
  'Existing',
  'CC Tax records',
  'Owner of bookkeeping rows that existed before client scoping. Identity fields were not recorded and were not invented.'
)
ON CONFLICT (id) DO NOTHING;

-- documents
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.documents SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.documents ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.documents ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'documents_client_id_fkey'
  ) THEN
    ALTER TABLE public.documents
      ADD CONSTRAINT documents_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_documents_client_year ON public.documents (client_id, tax_year);

-- transactions
ALTER TABLE public.transactions ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.transactions SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.transactions ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.transactions ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'transactions_client_id_fkey'
  ) THEN
    ALTER TABLE public.transactions
      ADD CONSTRAINT transactions_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_transactions_client_year ON public.transactions (client_id, tax_year);

-- evidence
ALTER TABLE public.evidence ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.evidence SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.evidence ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.evidence ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'evidence_client_id_fkey'
  ) THEN
    ALTER TABLE public.evidence
      ADD CONSTRAINT evidence_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_evidence_client_year ON public.evidence (client_id, tax_year);

-- income_reconciliations
ALTER TABLE public.income_reconciliations ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.income_reconciliations SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.income_reconciliations ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.income_reconciliations ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'income_reconciliations_client_id_fkey'
  ) THEN
    ALTER TABLE public.income_reconciliations
      ADD CONSTRAINT income_reconciliations_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_income_reconciliations_client_year ON public.income_reconciliations (client_id, tax_year);

-- pl_reports
ALTER TABLE public.pl_reports ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.pl_reports SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.pl_reports ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.pl_reports ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'pl_reports_client_id_fkey'
  ) THEN
    ALTER TABLE public.pl_reports
      ADD CONSTRAINT pl_reports_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_pl_reports_client_year ON public.pl_reports (client_id, tax_year);

-- invoices, discrepancies: same year-only defect
ALTER TABLE public.invoices ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.invoices SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.invoices ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.invoices ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'invoices_client_id_fkey'
  ) THEN
    ALTER TABLE public.invoices
      ADD CONSTRAINT invoices_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_invoices_client_year ON public.invoices (client_id, tax_year);

ALTER TABLE public.discrepancies ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.discrepancies SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.discrepancies ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.discrepancies ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'discrepancies_client_id_fkey'
  ) THEN
    ALTER TABLE public.discrepancies
      ADD CONSTRAINT discrepancies_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_discrepancies_client_year ON public.discrepancies (client_id, tax_year);

-- year configs and workflow were unique on year alone.
-- The original year-config trigger called update_updated_at_column(), which
-- writes NEW.updated_at, but tax_year_configs stores last_modified instead.
CREATE OR REPLACE FUNCTION public.update_tax_year_configs_last_modified()
RETURNS TRIGGER AS $$
BEGIN
  NEW.last_modified = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql SET search_path = public;

DROP TRIGGER IF EXISTS update_tax_year_configs_last_modified ON public.tax_year_configs;
CREATE TRIGGER update_tax_year_configs_last_modified
  BEFORE UPDATE ON public.tax_year_configs
  FOR EACH ROW EXECUTE FUNCTION public.update_tax_year_configs_last_modified();

ALTER TABLE public.tax_year_configs ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.tax_year_configs SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.tax_year_configs ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.tax_year_configs ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
ALTER TABLE public.tax_year_configs DROP CONSTRAINT IF EXISTS tax_year_configs_year_key;
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'tax_year_configs_client_id_fkey'
  ) THEN
    ALTER TABLE public.tax_year_configs
      ADD CONSTRAINT tax_year_configs_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'tax_year_configs_client_year_key'
  ) THEN
    ALTER TABLE public.tax_year_configs
      ADD CONSTRAINT tax_year_configs_client_year_key UNIQUE (client_id, year);
  END IF;
END $$;

ALTER TABLE public.workflow_states ADD COLUMN IF NOT EXISTS client_id uuid;
UPDATE public.workflow_states SET client_id = 'a0000000-0000-4000-8000-000000000001' WHERE client_id IS NULL;
ALTER TABLE public.workflow_states ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE public.workflow_states ALTER COLUMN client_id SET DEFAULT 'a0000000-0000-4000-8000-000000000001';
ALTER TABLE public.workflow_states DROP CONSTRAINT IF EXISTS workflow_states_tax_year_key;
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'workflow_states_client_id_fkey'
  ) THEN
    ALTER TABLE public.workflow_states
      ADD CONSTRAINT workflow_states_client_id_fkey
      FOREIGN KEY (client_id) REFERENCES public.clients(id) ON DELETE RESTRICT;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'workflow_states_client_year_key'
  ) THEN
    ALTER TABLE public.workflow_states
      ADD CONSTRAINT workflow_states_client_year_key UNIQUE (client_id, tax_year);
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_clients_preparer ON public.clients (preparer_id);
CREATE INDEX IF NOT EXISTS idx_tax_returns_client ON public.tax_returns (client_id);
CREATE INDEX IF NOT EXISTS idx_portal_tokens_return ON public.portal_tokens (return_id);
CREATE INDEX IF NOT EXISTS idx_portal_tokens_token ON public.portal_tokens (token);
