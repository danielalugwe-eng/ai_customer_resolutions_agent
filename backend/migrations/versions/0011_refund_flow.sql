CREATE TABLE refund_requests (
	merchant_id UUID NOT NULL,
	order_id UUID NOT NULL,
	amount_minor BIGINT NOT NULL,
	currency VARCHAR(3) NOT NULL,
	request_id UUID NOT NULL,
	cause VARCHAR(16) NOT NULL,
	reason VARCHAR(300) NOT NULL,
	state VARCHAR(12) NOT NULL,
	created_by UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	checked_by UUID,
	checked_at TIMESTAMP WITH TIME ZONE,
	check_note VARCHAR(300),
	paid_by UUID,
	paid_at TIMESTAMP WITH TIME ZONE,
	id UUID NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (merchant_id, id),
	UNIQUE (merchant_id, request_id),
	FOREIGN KEY(merchant_id, order_id) REFERENCES orders (merchant_id, id),
	FOREIGN KEY(merchant_id, created_by) REFERENCES users (merchant_id, id),
	FOREIGN KEY(merchant_id, checked_by) REFERENCES users (merchant_id, id),
	FOREIGN KEY(merchant_id, paid_by) REFERENCES users (merchant_id, id),
	CHECK (amount_minor > 0),
	CHECK (currency = 'USD'),
	CHECK (cause IN ('change_of_mind','shop_mistake')),
	CHECK (length(reason) BETWEEN 10 AND 300),
	CHECK (length(check_note) BETWEEN 10 AND 300),
	CHECK (state IN ('requested','checked_yes','paid','rejected')),
	CHECK ((checked_by IS NULL) = (state = 'requested')),
	CHECK ((checked_by IS NULL) = (checked_at IS NULL) AND (checked_by IS NULL) = (check_note IS NULL)),
	CHECK (created_by <> checked_by),
	CHECK (paid_by <> checked_by),
	CHECK (paid_by <> created_by),
	CHECK ((paid_by IS NOT NULL) = (state = 'paid') AND (paid_by IS NULL) = (paid_at IS NULL))
);

CREATE INDEX ix_refund_requests_merchant_id ON refund_requests (merchant_id);
CREATE INDEX ix_refund_requests_order_id ON refund_requests (order_id);

ALTER TABLE refund_requests ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON refund_requests USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT, INSERT ON refund_requests TO m1_runtime;

GRANT UPDATE (state, checked_by, checked_at, check_note, paid_by, paid_at) ON refund_requests TO m1_runtime;

CREATE FUNCTION refund_request_moves_forward_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
	IF TG_OP = 'INSERT' THEN
		IF NEW.state <> 'requested' THEN
			RAISE EXCEPTION 'a refund starts as a request';
		END IF;
		RETURN NEW;
	END IF;
	IF (OLD.state, NEW.state) NOT IN (
		('requested', 'checked_yes'), ('requested', 'rejected'), ('checked_yes', 'paid')
	) THEN
		RAISE EXCEPTION 'a refund only moves forward';
	END IF;
	IF OLD.state <> 'requested' AND (NEW.checked_by, NEW.checked_at, NEW.check_note)
		IS DISTINCT FROM (OLD.checked_by, OLD.checked_at, OLD.check_note) THEN
		RAISE EXCEPTION 'the check is kept as it was';
	END IF;
	RETURN NEW;
END
$$;

CREATE TRIGGER refund_requests_forward_only BEFORE INSERT OR UPDATE ON refund_requests FOR EACH ROW EXECUTE FUNCTION refund_request_moves_forward_only();

CREATE TABLE refund_payments (
	merchant_id UUID NOT NULL,
	refund_id UUID NOT NULL,
	paid_by UUID NOT NULL,
	idempotency_key VARCHAR(100) NOT NULL,
	provider VARCHAR(20) NOT NULL,
	status VARCHAR(20) NOT NULL,
	amount_minor BIGINT NOT NULL,
	currency VARCHAR(3) NOT NULL,
	paid_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id UUID NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (merchant_id, refund_id),
	UNIQUE (merchant_id, idempotency_key),
	FOREIGN KEY(merchant_id, refund_id) REFERENCES refund_requests (merchant_id, id),
	FOREIGN KEY(merchant_id, paid_by) REFERENCES users (merchant_id, id),
	CHECK (provider = 'simulation'),
	CHECK (status IN ('simulated')),
	CHECK (amount_minor > 0),
	CHECK (currency = 'USD'),
	CHECK (length(idempotency_key) BETWEEN 1 AND 100)
);

CREATE INDEX ix_refund_payments_merchant_id ON refund_payments (merchant_id);

ALTER TABLE refund_payments ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON refund_payments USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

GRANT SELECT, INSERT ON refund_payments TO m1_runtime;

REVOKE UPDATE, DELETE ON refund_payments FROM m1_runtime;

CREATE FUNCTION refund_payment_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
	RAISE EXCEPTION 'refund payments are append-only';
END
$$;

CREATE TRIGGER refund_payments_append_only BEFORE UPDATE OR DELETE ON refund_payments FOR EACH ROW EXECUTE FUNCTION refund_payment_is_append_only();

CREATE FUNCTION refund_payment_matches_its_refund() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
	IF NOT EXISTS (
		SELECT 1 FROM refund_requests r
		WHERE r.merchant_id = NEW.merchant_id AND r.id = NEW.refund_id AND r.state = 'paid'
			AND r.paid_by = NEW.paid_by AND r.amount_minor = NEW.amount_minor AND r.currency = NEW.currency
	) THEN
		RAISE EXCEPTION 'a payment must match a refund that was paid';
	END IF;
	RETURN NEW;
END
$$;

CREATE TRIGGER refund_payments_match BEFORE INSERT ON refund_payments FOR EACH ROW EXECUTE FUNCTION refund_payment_matches_its_refund();
