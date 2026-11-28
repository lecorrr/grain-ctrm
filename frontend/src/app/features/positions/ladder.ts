import { IsoDate, PositionRow } from '../../core/api';

/** Net tonnes and MTM added up in whole kilograms and cents, so totals do not drift. */
export interface Totals {
  netKg: number;
  mtmCents: number;
  unpriced: number;
}

/** Positions laid out as traders read them: commodities down, delivery months across. */
export interface Ladder {
  commodities: string[];
  months: IsoDate[];
  cell: (commodity: string, month: IsoDate) => PositionRow | undefined;
  byCommodity: Map<string, Totals>;
  byMonth: Map<IsoDate, Totals>;
  total: Totals;
}

export function buildLadder(rows: readonly PositionRow[]): Ladder {
  const cells = new Map<string, PositionRow>();
  const byCommodity = new Map<string, Totals>();
  const byMonth = new Map<IsoDate, Totals>();
  const total = emptyTotals();
  for (const row of rows) {
    cells.set(key(row.commodity, row.delivery_month), row);
    for (const totals of [
      getOrAdd(byCommodity, row.commodity),
      getOrAdd(byMonth, row.delivery_month),
      total,
    ]) {
      add(totals, row);
    }
  }
  return {
    commodities: [...byCommodity.keys()].sort(),
    months: [...byMonth.keys()].sort(),
    cell: (commodity, month) => cells.get(key(commodity, month)),
    byCommodity,
    byMonth,
    total,
  };
}

function add(totals: Totals, row: PositionRow): void {
  totals.netKg += Math.round(Number(row.net_qty) * 1000);
  if (row.mtm === null) {
    totals.unpriced += 1;
  } else {
    totals.mtmCents += Math.round(Number(row.mtm) * 100);
  }
}

function getOrAdd<K>(map: Map<K, Totals>, id: K): Totals {
  let totals = map.get(id);
  if (!totals) {
    totals = emptyTotals();
    map.set(id, totals);
  }
  return totals;
}

function emptyTotals(): Totals {
  return { netKg: 0, mtmCents: 0, unpriced: 0 };
}

function key(commodity: string, month: IsoDate): string {
  return `${commodity}|${month}`;
}
