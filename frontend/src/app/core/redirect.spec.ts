import { safeRedirect } from './redirect';

describe('safeRedirect', () => {
  it.each([
    ['/contracts/12', '/contracts/12'],
    ['/contracts?status=draft', '/contracts?status=draft'],
    [undefined, '/positions'],
    ['', '/positions'],
    ['https://evil.example/', '/positions'],
    ['//evil.example/', '/positions'],
    ['/\\evil.example/', '/positions'],
  ])('%s goes to %s', (next, expected) => {
    expect(safeRedirect(next)).toBe(expected);
  });
});
