CREATE TABLE merchants (
	slug VARCHAR(30) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (slug)
);

CREATE TABLE source_records (
	id UUID NOT NULL, 
	table_name VARCHAR(80) NOT NULL, 
	source_hash VARCHAR(64) NOT NULL, 
	record JSONB NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE audit_events (
	merchant_id UUID NOT NULL, 
	actor_id UUID, 
	event VARCHAR(80) NOT NULL, 
	target_ref VARCHAR(100) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id) REFERENCES merchants (id)
);

CREATE INDEX ix_audit_events_merchant_id ON audit_events (merchant_id);

ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON audit_events USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE auth_limits (
	key_hash VARCHAR(64) NOT NULL, 
	merchant_id UUID NOT NULL, 
	bucket INTEGER NOT NULL, 
	attempts INTEGER NOT NULL, 
	PRIMARY KEY (key_hash), 
	FOREIGN KEY(merchant_id) REFERENCES merchants (id)
);

CREATE INDEX ix_auth_limits_merchant_id ON auth_limits (merchant_id);

ALTER TABLE auth_limits ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON auth_limits USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE products (
	merchant_id UUID NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	category VARCHAR(50) NOT NULL, 
	description TEXT NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, id), 
	FOREIGN KEY(merchant_id) REFERENCES merchants (id)
);

CREATE INDEX ix_products_merchant_id ON products (merchant_id);

ALTER TABLE products ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON products USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE users (
	merchant_id UUID NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	display_name VARCHAR(80) NOT NULL, 
	password_hash TEXT NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, id), 
	UNIQUE (merchant_id, email), 
	CHECK (kind IN ('customer', 'staff', 'demo')), 
	FOREIGN KEY(merchant_id) REFERENCES merchants (id)
);

CREATE INDEX ix_users_merchant_id ON users (merchant_id);

ALTER TABLE users ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON users USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE action_executions (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	idempotency_key VARCHAR(100) NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	result JSONB NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, customer_id, idempotency_key), 
	FOREIGN KEY(merchant_id, customer_id) REFERENCES users (merchant_id, id)
);

CREATE INDEX ix_action_executions_merchant_id ON action_executions (merchant_id);

ALTER TABLE action_executions ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON action_executions USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE carts (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	version INTEGER NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, id), 
	UNIQUE (merchant_id, customer_id), 
	FOREIGN KEY(merchant_id, customer_id) REFERENCES users (merchant_id, id), 
	CHECK (version >= 1)
);

CREATE INDEX ix_carts_merchant_id ON carts (merchant_id);

ALTER TABLE carts ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON carts USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE product_images (
	subject_id VARCHAR(80) NOT NULL, 
	merchant_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	filename VARCHAR(200) NOT NULL, 
	alt_text VARCHAR(200) NOT NULL, 
	visual_status VARCHAR(30) NOT NULL, 
	rights_status VARCHAR(30) NOT NULL, 
	sha256 VARCHAR(64), 
	eligible BOOLEAN NOT NULL, 
	PRIMARY KEY (subject_id), 
	UNIQUE (merchant_id, product_id, subject_id), 
	UNIQUE (product_id), 
	UNIQUE (filename), 
	FOREIGN KEY(merchant_id, product_id) REFERENCES products (merchant_id, id), 
	CHECK (NOT eligible OR (visual_status = 'approved' AND rights_status = 'verified' AND sha256 IS NOT NULL))
);

CREATE INDEX ix_product_images_merchant_id ON product_images (merchant_id);

ALTER TABLE product_images ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON product_images USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE sessions (
	merchant_id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	csrf_hash VARCHAR(64) NOT NULL, 
	audience VARCHAR(12) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id, user_id) REFERENCES users (merchant_id, id), 
	CHECK (audience IN ('customer', 'staff', 'demo')), 
	UNIQUE (token_hash)
);

CREATE INDEX ix_sessions_expires_at ON sessions (expires_at);

CREATE INDEX ix_sessions_merchant_id ON sessions (merchant_id);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);

ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON sessions USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE checkouts (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	cart_id UUID NOT NULL, 
	cart_version INTEGER NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, id), 
	UNIQUE (cart_id, cart_version), 
	FOREIGN KEY(merchant_id, cart_id) REFERENCES carts (merchant_id, id), 
	FOREIGN KEY(merchant_id, customer_id) REFERENCES users (merchant_id, id)
);

CREATE INDEX ix_checkouts_merchant_id ON checkouts (merchant_id);

ALTER TABLE checkouts ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON checkouts USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE product_variants (
	merchant_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	image_subject_id VARCHAR(80) NOT NULL, 
	sku VARCHAR(100) NOT NULL, 
	attributes JSONB NOT NULL, 
	price_minor INTEGER NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, id), 
	UNIQUE (merchant_id, sku), 
	FOREIGN KEY(merchant_id, product_id, image_subject_id) REFERENCES product_images (merchant_id, product_id, subject_id), 
	CHECK (price_minor >= 0), 
	CHECK (currency = 'USD')
);

CREATE INDEX ix_product_variants_merchant_id ON product_variants (merchant_id);

CREATE INDEX ix_product_variants_product_id ON product_variants (product_id);

ALTER TABLE product_variants ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON product_variants USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE cart_items (
	merchant_id UUID NOT NULL, 
	cart_id UUID NOT NULL, 
	variant_id UUID NOT NULL, 
	quantity INTEGER NOT NULL, 
	reviewed_price_minor INTEGER NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (cart_id, variant_id), 
	FOREIGN KEY(merchant_id, cart_id) REFERENCES carts (merchant_id, id), 
	FOREIGN KEY(merchant_id, variant_id) REFERENCES product_variants (merchant_id, id), 
	CHECK (quantity > 0 AND quantity <= 99), 
	CHECK (reviewed_price_minor >= 0)
);

CREATE INDEX ix_cart_items_cart_id ON cart_items (cart_id);

CREATE INDEX ix_cart_items_merchant_id ON cart_items (merchant_id);

ALTER TABLE cart_items ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON cart_items USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE inventory (
	merchant_id UUID NOT NULL, 
	variant_id UUID NOT NULL, 
	on_hand INTEGER NOT NULL, 
	reserved INTEGER NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, variant_id), 
	FOREIGN KEY(merchant_id, variant_id) REFERENCES product_variants (merchant_id, id), 
	CHECK (on_hand >= 0 AND reserved >= 0 AND reserved <= on_hand)
);

CREATE INDEX ix_inventory_merchant_id ON inventory (merchant_id);

ALTER TABLE inventory ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON inventory USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE orders (
	merchant_id UUID NOT NULL, 
	customer_id UUID NOT NULL, 
	checkout_id UUID NOT NULL, 
	reference VARCHAR(40) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	total_minor INTEGER NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	next_transition_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, id), 
	UNIQUE (reference), 
	UNIQUE (checkout_id), 
	FOREIGN KEY(merchant_id, customer_id) REFERENCES users (merchant_id, id), 
	FOREIGN KEY(merchant_id, checkout_id) REFERENCES checkouts (merchant_id, id), 
	CHECK (status IN ('processing','shipped','delivered')), 
	CHECK (total_minor >= 0)
);

CREATE INDEX ix_orders_customer_id ON orders (customer_id);

CREATE INDEX ix_orders_merchant_id ON orders (merchant_id);

ALTER TABLE orders ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON orders USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE fulfilment_events (
	merchant_id UUID NOT NULL, 
	order_id UUID NOT NULL, 
	from_state VARCHAR(20), 
	to_state VARCHAR(20) NOT NULL, 
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id, order_id) REFERENCES orders (merchant_id, id), 
	UNIQUE (order_id, to_state), 
	CHECK ((from_state IS NULL AND to_state = 'placed') OR (from_state = 'placed' AND to_state = 'processing') OR (from_state = 'processing' AND to_state = 'shipped') OR (from_state = 'shipped' AND to_state = 'delivered'))
);

CREATE INDEX ix_fulfilment_events_merchant_id ON fulfilment_events (merchant_id);

CREATE INDEX ix_fulfilment_events_order_id ON fulfilment_events (order_id);

ALTER TABLE fulfilment_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON fulfilment_events USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE order_items (
	merchant_id UUID NOT NULL, 
	order_id UUID NOT NULL, 
	variant_id UUID NOT NULL, 
	product_name VARCHAR(160) NOT NULL, 
	sku VARCHAR(100) NOT NULL, 
	attributes JSONB NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price_minor INTEGER NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id, order_id) REFERENCES orders (merchant_id, id), 
	FOREIGN KEY(merchant_id, variant_id) REFERENCES product_variants (merchant_id, id), 
	CHECK (quantity > 0 AND unit_price_minor >= 0)
);

CREATE INDEX ix_order_items_merchant_id ON order_items (merchant_id);

CREATE INDEX ix_order_items_order_id ON order_items (order_id);

ALTER TABLE order_items ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON order_items USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE payments (
	merchant_id UUID NOT NULL, 
	checkout_id UUID NOT NULL, 
	order_id UUID, 
	provider VARCHAR(20) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	amount_minor INTEGER NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(merchant_id, checkout_id) REFERENCES checkouts (merchant_id, id), 
	FOREIGN KEY(merchant_id, order_id) REFERENCES orders (merchant_id, id), 
	CHECK (status IN ('captured','failed')), 
	CHECK (provider = 'simulation'), 
	CHECK (amount_minor >= 0), 
	CHECK ((status = 'captured' AND order_id IS NOT NULL) OR (status = 'failed' AND order_id IS NULL)), 
	UNIQUE (order_id)
);

CREATE INDEX ix_payments_merchant_id ON payments (merchant_id);

ALTER TABLE payments ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON payments USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

CREATE TABLE simulation_events (
	merchant_id UUID NOT NULL, 
	order_id UUID NOT NULL, 
	stable_key VARCHAR(100) NOT NULL, 
	to_state VARCHAR(20) NOT NULL, 
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id UUID NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (merchant_id, stable_key), 
	FOREIGN KEY(merchant_id, order_id) REFERENCES orders (merchant_id, id)
);

CREATE INDEX ix_simulation_events_merchant_id ON simulation_events (merchant_id);

ALTER TABLE simulation_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY merchant_scope ON simulation_events USING (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid) WITH CHECK (merchant_id = NULLIF(current_setting('retail.merchant_id', true), '')::uuid);

DO $$ BEGIN EXECUTE format('GRANT USAGE ON SCHEMA %I TO m1_runtime', current_schema()); END $$;

GRANT SELECT ON merchants, products, product_variants, product_images TO m1_runtime;

GRANT SELECT, UPDATE (on_hand) ON inventory TO m1_runtime;

GRANT SELECT, INSERT, UPDATE ON users, sessions, carts, cart_items, orders, auth_limits TO m1_runtime;

GRANT DELETE ON cart_items TO m1_runtime;

GRANT SELECT, INSERT ON checkouts, order_items, payments, action_executions, fulfilment_events, simulation_events TO m1_runtime;

GRANT INSERT ON audit_events TO m1_runtime;

REVOKE ALL ON source_records FROM m1_runtime;
