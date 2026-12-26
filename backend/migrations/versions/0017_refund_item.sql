ALTER TABLE order_items ADD CONSTRAINT order_items_merchant_id_order_id_id_key UNIQUE (merchant_id, order_id, id);

ALTER TABLE refund_requests ADD COLUMN order_item_id UUID;

ALTER TABLE refund_requests ADD CONSTRAINT refund_requests_order_item_fkey FOREIGN KEY (merchant_id, order_id, order_item_id) REFERENCES order_items (merchant_id, order_id, id);

CREATE UNIQUE INDEX refund_requests_one_per_item ON refund_requests (merchant_id, order_item_id) WHERE state <> 'rejected';
