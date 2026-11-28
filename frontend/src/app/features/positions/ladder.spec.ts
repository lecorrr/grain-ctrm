import { PositionRow } from '../../core/api';
import { buildLadder } from './ladder';

function row(commodity: string, month: string, net: string, mtm: string | null): PositionRow {
  return {
    commodity,
    delivery_month: month,
    long_qty: net.startsWith('-') ? '0' : net,
    short_qty: net.startsWith('-') ? net.slice(1) : '0',
    net_qty: net,
    avg_buy_price: null,
    avg_sell_price: null,
    market_price: mtm === null ? null : '1',
    mtm,
  };
}

describe('buildLadder', () => {
  const ladder = buildLadder([
    row('WHEAT', '2027-01-01', '0.1', '0.10'),
    row('CORN', '2026-12-01', '-300.000', '-150.00'),
    row('WHEAT', '2026-12-01', '0.2', '0.20'),
    row('CORN', '2027-01-01', '500.000', null),
  ]);

  it('sorts commodities down and months across', () => {
    expect(ladder.commodities).toEqual(['CORN', 'WHEAT']);
    expect(ladder.months).toEqual(['2026-12-01', '2027-01-01']);
  });

  it('finds the bucket of a cell', () => {
    expect(ladder.cell('CORN', '2026-12-01')?.net_qty).toBe('-300.000');
    expect(ladder.cell('WHEAT', '2027-02-01')).toBeUndefined();
  });

  it('adds totals in kilograms and cents, without float drift', () => {
    expect(ladder.byCommodity.get('WHEAT')).toEqual({ netKg: 300, mtmCents: 30, unpriced: 0 });
    expect(ladder.total.netKg).toBe(200_300);
  });

  it('leaves buckets without a price out of the MTM and counts them', () => {
    expect(ladder.byMonth.get('2027-01-01')).toEqual({
      netKg: 500_100,
      mtmCents: 10,
      unpriced: 1,
    });
    expect(ladder.total.unpriced).toBe(1);
  });
});
