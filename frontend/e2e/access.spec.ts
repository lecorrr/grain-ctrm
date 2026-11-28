import { expect, test } from '@playwright/test';

import { Book, Contract, CursorPage } from '../src/app/core/api';
import { PASSWORD, apiGet, signIn } from './support';

test("a trader cannot open a contract in someone else's book", async ({ browser }) => {
  const risk = await (await browser.newContext()).newPage();
  await signIn(risk, 'risk');
  const books = await apiGet<Book[]>(risk.request, '/api/v1/books/');
  const oilseeds = books.find((book) => book.name === 'Oilseeds');
  expect(oilseeds, 'the demo data has an Oilseeds book').toBeDefined();
  const page = await apiGet<CursorPage<Contract>>(
    risk.request,
    `/api/v1/contracts/?book=${oilseeds?.id ?? 0}&page_size=1`,
  );
  const hidden = page.results[0];
  expect(hidden, 'the Oilseeds book has contracts').toBeDefined();

  const trader = await (await browser.newContext()).newPage();
  await signIn(trader, 'trader');
  await trader.goto(`/contracts/${hidden?.id ?? 0}`);

  await expect(trader.getByRole('heading', { name: 'Contract not found' })).toBeVisible();
});

test('a wrong password is refused without saying which part was wrong', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Username').fill('trader');
  await page.getByLabel('Password').fill(`${PASSWORD}-wrong`);
  await page.getByRole('button', { name: 'Sign in' }).click();

  await expect(page.getByRole('alert')).toHaveText('Wrong username or password.');
});

test('signing out ends the session', async ({ page }) => {
  await signIn(page, 'trader');

  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in to grain-ctrm' })).toBeVisible();

  await page.goto('/positions');
  await expect(page).toHaveURL(/\/login\?next=%2Fpositions$/);
});
