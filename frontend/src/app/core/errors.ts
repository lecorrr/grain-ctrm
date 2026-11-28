import { HttpErrorResponse } from '@angular/common/http';

/** Field name to messages, as DRF answers a 400 for invalid input. */
export type FieldErrors = Record<string, string[]>;

/** One sentence the user can act on, from whatever the request failed with. */
export function errorMessage(error: unknown): string {
  if (!(error instanceof HttpErrorResponse)) {
    return 'Something went wrong in the page. Reload it and try again.';
  }
  if (error.status === 0) {
    return 'The server cannot be reached. Check the connection and try again.';
  }
  const body: unknown = error.error;
  if (isRecord(body) && typeof body['detail'] === 'string') {
    return body['detail'];
  }
  const fields = fieldErrors(error);
  const first = Object.entries(fields)[0];
  if (first) {
    return `${first[0].replaceAll('_', ' ')}: ${first[1].join(' ')}`;
  }
  return `The server answered ${error.status}. Try again, or report it if it keeps happening.`;
}

/** Per-field messages of a 400 answer, or an empty object. */
export function fieldErrors(error: unknown): FieldErrors {
  if (!(error instanceof HttpErrorResponse) || error.status !== 400 || !isRecord(error.error)) {
    return {};
  }
  const result: FieldErrors = {};
  for (const [field, messages] of Object.entries(error.error)) {
    if (Array.isArray(messages) && messages.every((m) => typeof m === 'string')) {
      result[field] = messages;
    }
  }
  return result;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
