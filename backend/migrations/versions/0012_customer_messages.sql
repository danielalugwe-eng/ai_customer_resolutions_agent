CREATE TABLE customer_messages (
	merchant_id UUID NOT NULL,
	customer_id UUID NOT NULL,
	kind VARCHAR(20) NOT NULL,
	source_id UUID NOT NULL,
	order_id UUID,
	subject VARCHAR(120) NOT NULL,
	body VARCHAR(300) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	read_at TIMESTAMP WITH TIME ZONE,
	id UUID NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (merchant_id, kind, source_id),
	FOREIGN KEY(merchant_id, customer_id) REFERENCES users (merchant_id, id),
	FOREIGN KEY(merchant_id, order_id) REFERENCES orders (merchant_id, id),
	CHECK (kind IN ('order_shipped','order_delivered','refund_approved','refund_refused','refund_paid','staff_reply')),
	CONSTRAINT order_is_named CHECK ((order_id IS NULL) = (kind = 'staff_reply'))
);

CREATE INDEX ix_customer_messages_merchant_id ON customer_messages (merchant_id);
CREATE INDEX ix_customer_messages_customer_id ON customer_messages (customer_id);
CREATE INDEX ix_customer_messages_created_at ON customer_messages (created_at);

ALTER TABLE customer_messages ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON customer_messages USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT, INSERT, DELETE ON customer_messages TO m1_runtime;

GRANT UPDATE (read_at) ON customer_messages TO m1_runtime;
