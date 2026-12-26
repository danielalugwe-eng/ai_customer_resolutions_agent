export interface Merchant {
  id: string;
  slug: string;
  name: string;
}

export interface User {
  id: string;
  merchant_id: string;
  email: string;
  display_name: string;
  kind: 'customer' | 'demo';
}

export interface Session {
  user: User | null;
  csrf_token: string;
}

export interface ProductImage {
  subject_id: string;
  url: string | null;
  alt_text: string;
  status: string;
}

export interface Variant {
  id: string;
  sku: string;
  attributes: Record<string, string | number>;
  price_minor: number;
  currency: string;
  available_quantity: number;
  sale_unit: string;
}

export interface Product {
  id: string;
  merchant_id: string;
  name: string;
  category: string;
  description: string;
  variants: Variant[];
  image: ProductImage;
  price_from_minor: number;
  currency: string;
}

/** What a product card tells the product page, to show while the rest loads. */
export type ProductPreview = Pick<Product, 'name' | 'category' | 'image'>;

export interface ProductPage {
  items: Product[];
  total: number;
  limit: number;
  offset: number;
}

export interface Category {
  id: string;
  slug: string;
  name: string;
}

export interface CartLine {
  variant_id: string;
  product_id: string;
  product_name: string;
  sku: string;
  attributes: Record<string, string | number>;
  quantity: number;
  unit_price_minor: number;
  line_total_minor: number;
  available_quantity: number;
  sale_unit: string;
  image: ProductImage;
}

export interface Cart {
  id: string;
  version: number;
  items: CartLine[];
  subtotal_minor: number;
  total_minor: number;
  currency: string;
}

export interface CheckoutRequest {
  cart_version: number;
  simulation_outcome: 'success' | 'failure';
}

export interface OrderPolicyContext {
  binding_state: 'UNBOUND_DEMO' | 'LEGACY_UNKNOWN';
  policy_bundle_id: null;
  policy_version: null;
  policy_content_sha256: null;
  human_review_required: true;
}

export interface CheckoutResult {
  operation_id: string;
  status: 'succeeded' | 'failed';
  order_id: string | null;
  order_ref: string | null;
  total_minor: number;
  currency: string;
  message: string;
  policy_context?: OrderPolicyContext | null;
}

export interface OrderLine {
  product_name: string;
  sku: string;
  attributes: Record<string, string | number>;
  quantity: number;
  unit_price_minor: number;
  line_total_minor: number;
  sale_unit: string;
  image: ProductImage | null;
  cancelled_at?: string | null;
  returned_at?: string | null;
}

export interface Order {
  id: string;
  reference: string;
  status: 'placed' | 'processing' | 'shipped' | 'delivered';
  payment_status: string;
  currency: string;
  total_minor: number;
  created_at: string;
  items: OrderLine[];
  fulfilment_events: {
    from_state: string | null;
    to_state: string;
    occurred_at: string;
  }[];
  shipping_minor: number;
  tax_minor: number;
  policy_context?: OrderPolicyContext | null;
}

export interface SupportEvidence {
  kind: 'order' | 'policy' | 'item_action';
  reference: string;
  order_id?: string;
  action?: 'cancel' | 'return';
  currency?: string;
  fields?: string[];
  source?: string;
  version?: string;
}

export interface SupportMessage {
  id: string;
  sequence: number;
  reference: string;
  role: 'customer' | 'assistant' | 'staff';
  verified_staff?: true;
  content: string;
  created_at: string;
  request_id: string;
  evidence: SupportEvidence[];
}

export interface SupportConversationSummary {
  id: string;
  reference: string;
  status: 'open' | 'escalated' | 'closed';
  created_at: string;
  updated_at: string;
}

export type SupportExecutionMode =
  | 'deterministic_simulation'
  | 'ollama_local'
  | 'openai_disabled'
  | 'openai_mock';

export type SupportHandling = 'assistant' | 'person' | 'waiting_for_customer';

export interface SupportConversation extends SupportConversationSummary {
  handling?: SupportHandling;
  messages: SupportMessage[];
  execution_mode: SupportExecutionMode | 'unrecorded';
  history_limit: number;
  has_older_messages: boolean;
  older_before_sequence: number | null;
}

export interface SupportConversationList {
  conversations: SupportConversationSummary[];
  limit: number;
  offset: number;
  has_more: boolean;
  execution_mode: SupportExecutionMode;
}
