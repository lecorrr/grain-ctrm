/** Where to go after signing in. Only paths inside this app, so a crafted link cannot send
 * the user to another site. */
export function safeRedirect(next: string | null | undefined): string {
  if (next?.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\')) {
    return next;
  }
  return '/positions';
}
