CREATE TABLE support_conversations (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	reference VARCHAR(60) NOT NULL, 
	subject VARCHAR(120) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, customer_id, id), 
	FOREIGN KEY(merchant_id, customer_id) REFERENCES users (merchant_id, id), 
	CHECK (status IN ('open','escalated','closed')), 
	UNIQUE (reference)
);

CREATE INDEX ix_support_conversations_customer_id ON support_conversations (customer_id);

CREATE INDEX ix_support_conversations_merchant_id ON support_conversations (merchant_id);

CREATE INDEX ix_support_conversations_updated_at ON support_conversations (updated_at);

ALTER TABLE support_conversations ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON support_conversations USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT, INSERT, DELETE ON support_conversations TO m1_runtime;

CREATE TABLE support_messages (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	conversation_id UUID NOT NULL, 
	request_id UUID NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	intent VARCHAR(40) NOT NULL, 
	sequence INTEGER NOT NULL, 
	reference VARCHAR(70) NOT NULL, 
	role VARCHAR(12) NOT NULL, 
	content TEXT NOT NULL, 
	evidence JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id, customer_id, conversation_id) REFERENCES support_conversations (merchant_id, customer_id, id), 
	UNIQUE (conversation_id, sequence), 
	UNIQUE (conversation_id, request_id, role), 
	CHECK (role IN ('customer','assistant')), 
	CHECK (sequence > 0), 
	UNIQUE (reference)
);

CREATE INDEX ix_support_messages_conversation_id ON support_messages (conversation_id);

CREATE INDEX ix_support_messages_created_at ON support_messages (created_at);

CREATE INDEX ix_support_messages_merchant_id ON support_messages (merchant_id);

ALTER TABLE support_messages ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON support_messages USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT, INSERT, DELETE ON support_messages TO m1_runtime;

CREATE TABLE support_escalations (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	conversation_id UUID NOT NULL, 
	reference VARCHAR(60) NOT NULL, 
	reason VARCHAR(60) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id, customer_id, conversation_id) REFERENCES support_conversations (merchant_id, customer_id, id), 
	UNIQUE (conversation_id), 
	CHECK (status = 'recorded'), 
	UNIQUE (reference)
);

CREATE INDEX ix_support_escalations_created_at ON support_escalations (created_at);

CREATE INDEX ix_support_escalations_merchant_id ON support_escalations (merchant_id);

ALTER TABLE support_escalations ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON support_escalations USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT, INSERT, DELETE ON support_escalations TO m1_runtime;

CREATE TABLE agent_runs (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	conversation_id UUID NOT NULL, 
	request_id UUID NOT NULL, 
	trace JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id, customer_id, conversation_id) REFERENCES support_conversations (merchant_id, customer_id, id), 
	UNIQUE (conversation_id, request_id)
);

CREATE INDEX ix_agent_runs_conversation_id ON agent_runs (conversation_id);

CREATE INDEX ix_agent_runs_created_at ON agent_runs (created_at);

CREATE INDEX ix_agent_runs_merchant_id ON agent_runs (merchant_id);

ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON agent_runs USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT, INSERT, DELETE ON agent_runs TO m1_runtime;

CREATE TABLE policy_versions (
	merchant_id UUID NOT NULL, 
	policy_key VARCHAR(40) NOT NULL, 
	version VARCHAR(40) NOT NULL, 
	content TEXT NOT NULL, 
	content_sha256 VARCHAR(64) NOT NULL, 
	source TEXT NOT NULL, 
	approval_reference TEXT, 
	status VARCHAR(16) NOT NULL, 
	effective_from TIMESTAMP WITH TIME ZONE, 
	effective_until TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, policy_key, version), 
	CHECK (status IN ('draft','approved','deprecated')), 
	CHECK (status != 'approved' OR (approval_reference IS NOT NULL AND length(approval_reference) > 0 AND effective_from IS NOT NULL)), 
	CHECK (effective_until IS NULL OR effective_until > effective_from), 
	FOREIGN KEY(merchant_id) REFERENCES merchants (id)
);

CREATE INDEX ix_policy_versions_merchant_id ON policy_versions (merchant_id);

ALTER TABLE policy_versions ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON policy_versions USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT ON policy_versions TO m1_runtime;

GRANT UPDATE (status, subject, updated_at) ON support_conversations TO m1_runtime;
