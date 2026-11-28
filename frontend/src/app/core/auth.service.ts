import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { Me } from './api';
import { errorMessage } from './errors';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly current = signal<Me | null>(null);

  private readonly unreachable = signal<string | null>(null);

  readonly user = this.current.asReadonly();
  readonly signedIn = computed(() => this.current() !== null);
  /** Why the session could not be checked at startup, shown on the sign-in page. */
  readonly startupError = this.unreachable.asReadonly();

  /** Get the CSRF cookie and find out whether a session already exists. */
  async restoreSession(): Promise<void> {
    try {
      await firstValueFrom(this.http.get('/api/v1/auth/csrf/'));
      this.current.set(await firstValueFrom(this.http.get<Me>('/api/v1/auth/me/')));
    } catch (error) {
      this.current.set(null);
      if (!(error instanceof HttpErrorResponse && error.status === 401)) {
        this.unreachable.set(errorMessage(error));
      }
    }
  }

  async signIn(username: string, password: string): Promise<Me> {
    const me = await firstValueFrom(
      this.http.post<Me>('/api/v1/auth/login/', { username, password }),
    );
    this.unreachable.set(null);
    this.current.set(me);
    return me;
  }

  async signOut(): Promise<void> {
    try {
      await firstValueFrom(this.http.post('/api/v1/auth/logout/', null));
    } finally {
      this.forget();
    }
  }

  /** The session ended on the server; drop what we know about the user. */
  forget(): void {
    this.current.set(null);
  }
}
