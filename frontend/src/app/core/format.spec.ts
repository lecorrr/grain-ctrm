import {
  formatDay,
  formatMonth,
  formatNetTonnes,
  formatPrice,
  formatSignedUsd,
  formatTonnes,
  today,
} from './format';

describe('format', () => {
  it('signs net tonnes with a real minus sign', () => {
    expect(formatNetTonnes('1250.400')).toBe('+1,250 t');
    expect(formatNetTonnes('-600.000')).toBe('−600 t');
    expect(formatNetTonnes('0.000')).toBe('0 t');
  });

  it('keeps tonnes to the kilogram', () => {
    expect(formatTonnes('1000')).toBe('1,000.000 t');
    expect(formatTonnes('24.5')).toBe('24.500 t');
  });

  it('rounds USD to whole dollars with a sign', () => {
    expect(formatSignedUsd('11000.49')).toBe('+11,000');
    expect(formatSignedUsd(-3100.5)).toBe('−3,100');
  });

  it('shows prices with two decimals', () => {
    expect(formatPrice('231.5')).toBe('231.50');
  });

  it('formats API dates without shifting them across time zones', () => {
    expect(formatMonth('2027-01-01')).toBe('Jan 2027');
    expect(formatDay('2026-12-31')).toBe('31 Dec 2026');
  });

  it('gives today as the local calendar date', () => {
    expect(today(new Date(2026, 10, 27, 23, 59))).toBe('2026-11-27');
    expect(today(new Date(2026, 10, 28, 0, 1))).toBe('2026-11-28');
  });
});
