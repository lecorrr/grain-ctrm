import { HttpErrorResponse } from '@angular/common/http';

import { errorMessage, fieldErrors } from './errors';

function response(status: number, error: unknown): HttpErrorResponse {
  return new HttpErrorResponse({ status, error });
}

describe('errorMessage', () => {
  it('uses the detail of a refused business rule', () => {
    const error = response(409, { detail: 'P-000012 accepts at most 0.000 t more.', code: 'x' });
    expect(errorMessage(error)).toBe('P-000012 accepts at most 0.000 t more.');
  });

  it('names the first invalid field', () => {
    expect(
      errorMessage(response(400, { delivery_to: ['Must not be before delivery_from.'] })),
    ).toBe('delivery to: Must not be before delivery_from.');
  });

  it('explains a network failure', () => {
    expect(errorMessage(response(0, null))).toContain('cannot be reached');
  });

  it('falls back to the status code', () => {
    expect(errorMessage(response(502, '<html>'))).toContain('502');
  });

  it('handles errors that are not HTTP errors', () => {
    expect(errorMessage(new Error('boom'))).toContain('Reload');
  });
});

describe('fieldErrors', () => {
  it('keeps only string lists of a 400 answer', () => {
    const error = response(400, { quantity: ['Too many digits.'], detail: 'x', other: [1] });
    expect(fieldErrors(error)).toEqual({ quantity: ['Too many digits.'] });
  });

  it('is empty for other statuses', () => {
    expect(fieldErrors(response(409, { quantity: ['x'] }))).toEqual({});
  });
});
