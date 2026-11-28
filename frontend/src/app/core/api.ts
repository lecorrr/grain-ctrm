/** Shapes of the backend's JSON. Decimals arrive as strings so no precision is lost. */

export type Decimal = string;
export type IsoDate = string;

export interface Me {
  id: number;
  username: string;
  full_name: string;
  roles: string[];
  can_trade: boolean;
  can_view_all_books: boolean;
  can_view_exposure: boolean;
}

export interface Book {
  id: number;
  name: string;
  can_trade: boolean;
}

export interface Commodity {
  id: number;
  code: string;
  name: string;
}

export interface Counterparty {
  id: number;
  name: string;
  country: string;
  credit_limit: Decimal;
  is_active: boolean;
}

export type Side = 'buy' | 'sell';
export type ContractStatus = 'draft' | 'confirmed' | 'completed' | 'cancelled';
export const INCOTERMS = ['EXW', 'FCA', 'CPT', 'DAP', 'FOB', 'CIF'] as const;
export type Incoterm = (typeof INCOTERMS)[number];

export interface Contract {
  id: number;
  reference: string;
  side: Side;
  status: ContractStatus;
  book: { id: number; name: string };
  counterparty: { id: number; name: string };
  commodity: { id: number; code: string };
  quantity: Decimal;
  tolerance_pct: Decimal;
  price: Decimal;
  incoterm: Incoterm;
  delivery_from: IsoDate;
  delivery_to: IsoDate;
  delivery_month: IsoDate;
  delivered_quantity: Decimal;
  open_quantity: Decimal;
  min_quantity: Decimal;
  max_quantity: Decimal;
  created_at: string;
  confirmed_at: string | null;
  closed_at: string | null;
}

export interface NewContract {
  side: Side;
  book: number;
  counterparty: number;
  commodity: string;
  quantity: string;
  tolerance_pct: string;
  price: string;
  incoterm: Incoterm;
  delivery_from: IsoDate;
  delivery_to: IsoDate;
}

export interface Delivery {
  id: number;
  ticket_number: string;
  delivered_on: IsoDate;
  quantity: Decimal;
  created_by: string;
  created_at: string;
}

export interface NewDelivery {
  ticket_number: string;
  delivered_on: IsoDate;
  quantity: string;
}

/** A page from the backend's cursor pagination. */
export interface CursorPage<T> {
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface PositionRow {
  commodity: string;
  delivery_month: IsoDate;
  long_qty: Decimal;
  short_qty: Decimal;
  net_qty: Decimal;
  avg_buy_price: Decimal | null;
  avg_sell_price: Decimal | null;
  market_price: Decimal | null;
  mtm: Decimal | null;
}

export interface PositionReport {
  as_of: IsoDate;
  rows: PositionRow[];
  totals: {
    long_qty: Decimal;
    short_qty: Decimal;
    net_qty: Decimal;
    mtm: Decimal;
    unpriced_buckets: number;
  };
}

/** Error body for refused business rules: `{"detail": ..., "code": ...}`. */
export interface ApiError {
  detail?: string;
  code?: string;
}
