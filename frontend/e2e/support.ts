import { APIRequestContext, Page, expect } from '@playwright/test';

export const PASSWORD = process.env['E2E_PASSWORD'] ?? 'demo-password-2026';

export async function signIn(page: Page, username: string): Promise<void> {
  await page.goto('/login');
  await page.getByLabel('Username').fill(username);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Positions', level: 1 })).toBeVisible();
}

/** GET from the API with the page's session. */
export async function apiGet<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(path);
  expect(response.ok(), `GET ${path} answered ${response.status()}`).toBe(true);
  return (await response.json()) as T;
}

/** Today in the browser's terms, YYYY-MM-DD. */
export function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

/** First and last day of the month `ahead` months from now, YYYY-MM-DD. */
export function monthAhead(ahead: number): { first: string; last: string } {
  const now = new Date();
  const first = new Date(Date.UTC(now.getFullYear(), now.getMonth() + ahead, 1));
  const last = new Date(Date.UTC(now.getFullYear(), now.getMonth() + ahead + 1, 0));
  return { first: first.toISOString().slice(0, 10), last: last.toISOString().slice(0, 10) };
}
