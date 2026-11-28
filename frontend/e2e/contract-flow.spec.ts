import { Page } from '@playwright/test';

import { PositionReport } from '../src/app/core/api';
import { formatMonth, formatNetTonnes } from '../src/app/core/format';
import { apiGet, expect, monthAhead, signIn, test, today } from './support';

test('a trader books a purchase, confirms it and records deliveries', async ({ page }) => {
  await signIn(page, 'trader');
  // A month the demo data leaves empty, so the position change is ours alone.
  const month = monthAhead(11);
  const before = await openWheatTonnes(page, month.first);

  await page.getByRole('link', { name: 'Contracts', exact: true }).click();
  await page.getByRole('link', { name: 'New contract' }).click();
  // Until the form replaces the list, the list's side filter matches "Purchase" too.
  await expect(page.getByRole('heading', { name: 'New contract', level: 1 })).toBeVisible();
  await page.getByRole('radio', { name: 'Purchase' }).check();
  await page.getByLabel('Book').selectOption({ label: 'Export wheat' });
  await page.getByLabel('Counterparty').selectOption({ label: 'Harbour Grain Export' });
  await page.getByLabel('Commodity').selectOption('WHEAT');
  await page.getByLabel('Quantity, t').fill('100');
  await page.getByLabel('Price, USD/t').fill('231.50');
  await page.getByLabel('Delivery from').fill(month.first);
  await page.getByLabel('Delivery to').fill(month.last);
  await page.getByRole('button', { name: 'Save draft' }).click();

  const heading = page.getByRole('heading', { level: 1 });
  await expect(heading).toContainText('draft');
  await page.getByRole('button', { name: 'Confirm contract' }).click();
  await expect(heading).toContainText('confirmed');

  const ticket = `E2E-${Date.now()}`;
  await page.getByLabel('Weighbridge ticket').fill(ticket);
  await page.getByLabel('Net weight, t').fill('60');
  await page.getByRole('button', { name: 'Record delivery' }).click();
  await expect(page.getByRole('cell', { name: ticket })).toBeVisible();
  await expect(page.getByText('Delivered 60.000 t of 100.000 t.')).toBeVisible();
  // Below the 95 t minimum and partly delivered: neither completing nor cancelling can succeed.
  await expect(page.getByRole('button', { name: 'Complete contract' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Cancel contract' })).toHaveCount(0);

  await page.getByLabel('Weighbridge ticket').fill(`${ticket}-2`);
  await page.getByLabel('Net weight, t').fill('50');
  await page.getByRole('button', { name: 'Record delivery' }).click();
  await expect(page.getByRole('alert')).toContainText('accepts at most 45.000 t more');

  await page.getByRole('link', { name: 'Positions' }).click();
  const label = `WHEAT ${formatMonth(month.first)}, net ${formatNetTonnes(before + 40)}`;
  await expect(page.getByRole('button', { name: label })).toBeVisible();
});

test('a draft can be cancelled after a second click', async ({ page }) => {
  await signIn(page, 'trader');
  const month = monthAhead(10);
  await page.goto('/contracts/new');
  await page.getByRole('radio', { name: 'Sale' }).check();
  await page.getByLabel('Book').selectOption({ label: 'Feed grains' });
  await page.getByLabel('Counterparty').selectOption({ label: 'Baltic Feed Partners' });
  await page.getByLabel('Commodity').selectOption('CORN');
  await page.getByLabel('Quantity, t').fill('500');
  await page.getByLabel('Price, USD/t').fill('208');
  await page.getByLabel('Delivery from').fill(month.first);
  await page.getByLabel('Delivery to').fill(month.first);
  await page.getByRole('button', { name: 'Save draft' }).click();

  await page.getByRole('button', { name: 'Cancel contract' }).click();
  await page.getByRole('button', { name: 'Yes, cancel it' }).click();

  await expect(page.getByRole('heading', { level: 1 })).toContainText('cancelled');
  await expect(page.getByRole('button', { name: 'Confirm contract' })).toHaveCount(0);
});

async function openWheatTonnes(page: Page, month: string): Promise<number> {
  const report = await apiGet<PositionReport>(
    page.request,
    `/api/v1/positions/?as_of=${today()}&commodity=WHEAT`,
  );
  const row = report.rows.find((r) => r.delivery_month === month);
  return row ? Number(row.net_qty) : 0;
}
