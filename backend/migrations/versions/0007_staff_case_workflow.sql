ALTER TABLE support_escalations
    ADD COLUMN assigned_staff_id UUID,
    ADD CONSTRAINT support_escalations_assigned_staff_fk
        FOREIGN KEY (merchant_id, assigned_staff_id)
        REFERENCES users (merchant_id, id);

GRANT UPDATE (assigned_staff_id) ON support_escalations TO m1_runtime;

ALTER TABLE support_messages
    ADD COLUMN actor_id UUID,
    ADD CONSTRAINT support_messages_actor_fk
        FOREIGN KEY (merchant_id, actor_id)
        REFERENCES users (merchant_id, id),
    DROP CONSTRAINT support_messages_role_check,
    ADD CONSTRAINT support_messages_role_check
        CHECK (role IN ('customer', 'assistant', 'staff', 'internal_note')),
    ADD CONSTRAINT support_messages_actor_check
        CHECK (
            (role IN ('customer', 'assistant') AND actor_id IS NULL)
            OR (role IN ('staff', 'internal_note') AND actor_id IS NOT NULL)
        );
