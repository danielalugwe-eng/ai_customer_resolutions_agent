ALTER TABLE order_items ADD COLUMN returned_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE order_items ADD COLUMN return_reason VARCHAR(300);

ALTER TABLE order_items ADD CONSTRAINT order_items_return_states_check CHECK ((returned_at IS NULL OR cancelled_at IS NULL) AND ((returned_at IS NULL) = (return_reason IS NULL)));

GRANT UPDATE (returned_at, return_reason) ON order_items TO m1_runtime;

ALTER TABLE customer_messages DROP CONSTRAINT IF EXISTS customer_messages_kind_check;

ALTER TABLE customer_messages ADD CONSTRAINT customer_messages_kind_check CHECK (kind IN ('order_shipped','order_delivered','refund_approved','refund_refused','refund_paid','staff_reply','item_cancelled','return_approved'));
