ALTER TABLE support_escalations ADD COLUMN handling VARCHAR(24) DEFAULT 'assistant' NOT NULL;

ALTER TABLE support_escalations ADD CONSTRAINT support_escalations_handling_check CHECK (handling IN ('assistant','person','waiting_for_customer'));

ALTER TABLE policy_versions ADD COLUMN drafted_by UUID, ADD COLUMN approved_by UUID;

ALTER TABLE policy_versions ADD CONSTRAINT policy_versions_drafted_by_fkey FOREIGN KEY (merchant_id, drafted_by) REFERENCES users (merchant_id, id);

ALTER TABLE policy_versions ADD CONSTRAINT policy_versions_approved_by_fkey FOREIGN KEY (merchant_id, approved_by) REFERENCES users (merchant_id, id);

ALTER TABLE policy_versions ADD CONSTRAINT policy_versions_two_people_check CHECK (approved_by IS NULL OR (drafted_by IS NOT NULL AND approved_by <> drafted_by));

ALTER TABLE policy_versions ADD CONSTRAINT policy_versions_desk_approval_check CHECK (status <> 'approved' OR drafted_by IS NULL OR approved_by IS NOT NULL);

CREATE UNIQUE INDEX policy_versions_one_desk_draft ON policy_versions (merchant_id, policy_key) WHERE status = 'draft' AND drafted_by IS NOT NULL;

CREATE POLICY desk_adds_drafts_only ON policy_versions AS RESTRICTIVE FOR INSERT TO m1_runtime WITH CHECK (status = 'draft' AND drafted_by IS NOT NULL AND approved_by IS NULL);

CREATE POLICY desk_changes_known_rules ON policy_versions AS RESTRICTIVE FOR UPDATE TO m1_runtime USING (status = 'approved' OR drafted_by IS NOT NULL);

GRANT INSERT ON policy_versions TO m1_runtime;

GRANT UPDATE (status, approval_reference, approved_by, effective_from, effective_until) ON policy_versions TO m1_runtime;

GRANT UPDATE (handling) ON support_escalations TO m1_runtime;

UPDATE support_escalations SET handling = 'person' WHERE assigned_staff_id IS NOT NULL;
