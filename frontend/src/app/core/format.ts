import { Decimal, IsoDate } from './api';

const tonnes = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
const tonnesExact = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 3,
  maximumFractionDigits: 3,
});
const usd = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
const price = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const monthLabel = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});
const dayLabel = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});

/** Whole tonnes with a sign: "+1,250 t", "−600 t". */
export function formatNetTonnes(value: Decimal | number): string {
  const amount = Number(value);
  return `${sign(amount)}${tonnes.format(Math.abs(amount))} t`;
}

/** Tonnes to the kilogram: "1,000.000 t". */
export function formatTonnes(value: Decimal | number): string {
  return `${tonnesExact.format(Number(value))} t`;
}

/** Whole US dollars with a sign: "+12,400", "−3,100". */
export function formatSignedUsd(value: Decimal | number): string {
  const amount = Math.round(Number(value));
  return `${sign(amount)}${usd.format(Math.abs(amount))}`;
}

/** A price per tonne: "231.50". */
export function formatPrice(value: Decimal | number): string {
  return price.format(Number(value));
}

export function formatMonth(value: IsoDate): string {
  return monthLabel.format(parseDate(value));
}

export function formatDay(value: IsoDate): string {
  return dayLabel.format(parseDate(value));
}

/** Today's date in the browser's time zone, as the API expects it. */
export function today(now: Date = new Date()): IsoDate {
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 10);
}

function parseDate(value: IsoDate): Date {
  const [year, month, day] = value.split('-').map(Number);
  return new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1));
}

function sign(amount: number): string {
  if (amount > 0) {
    return '+';
  }
  return amount < 0 ? '−' : '';
}
