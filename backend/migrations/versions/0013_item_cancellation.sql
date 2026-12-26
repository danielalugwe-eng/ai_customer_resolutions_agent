ALTER TABLE order_items ADD COLUMN cancelled_at TIMESTAMP WITH TIME ZONE;

GRANT UPDATE (cancelled_at) ON order_items TO m1_runtime;

ALTER TABLE customer_messages DROP CONSTRAINT IF EXISTS customer_messages_kind_check;

ALTER TABLE customer_messages ADD CONSTRAINT customer_messages_kind_check CHECK (kind IN ('order_shipped','order_delivered','refund_approved','refund_refused','refund_paid','staff_reply','item_cancelled'));
