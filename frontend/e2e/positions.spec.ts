import { expect, test } from '@playwright/test';

import { signIn } from './support';

test('a trader sees the books they trade in, by commodity and month', async ({ page }) => {
  await signIn(page, 'trader');
  const ladder = page.getByRole('table', { name: /Net tonnes and mark-to-market/ });

  await expect(ladder.getByRole('rowheader', { name: 'WHEAT' })).toBeVisible();
  await expect(ladder.getByRole('rowheader', { name: 'SUNSEED' })).toHaveCount(0);

  await ladder
    .getByRole('button', { name: /^WHEAT / })
    .first()
    .click();
  await expect(page.getByRole('heading', { level: 2, name: /^WHEAT, / })).toBeVisible();
  await page.getByRole('link', { name: 'Show the open contracts' }).click();

  await expect(page).toHaveURL(/\/contracts\?.*commodity=WHEAT/);
  const rows = page.locator('table.data tbody tr');
  await expect(rows.first()).toBeVisible();
  for (const row of await rows.all()) {
    await expect(row).toContainText('WHEAT');
    await expect(row).toContainText('confirmed');
  }
});

test('a risk manager sees every book and cannot trade', async ({ page }) => {
  await signIn(page, 'risk');

  const ladder = page.getByRole('table', { name: /Net tonnes and mark-to-market/ });
  await expect(ladder.getByRole('rowheader', { name: 'SUNSEED' })).toBeVisible();
  await expect(ladder.getByRole('rowheader', { name: 'WHEAT' })).toBeVisible();

  await page.getByRole('link', { name: 'Contracts', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Contracts', level: 1 })).toBeVisible();
  await expect(page.getByRole('link', { name: 'New contract' })).toHaveCount(0);
});
