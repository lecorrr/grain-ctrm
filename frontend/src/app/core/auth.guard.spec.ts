import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Router, provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';

import { Me } from './api';
import { authGuard } from './auth.guard';
import { AuthService } from './auth.service';

@Component({ template: '' })
class Blank {}

const TRADER: Me = {
  id: 1,
  username: 'trader',
  full_name: '',
  roles: ['Traders'],
  can_trade: true,
  can_view_all_books: false,
  can_view_exposure: false,
};

describe('authGuard', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'login', component: Blank },
          { path: 'contracts/:id', component: Blank, canActivate: [authGuard] },
        ]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
  });

  it('sends visitors to sign in, remembering where they were going', async () => {
    const harness = await RouterTestingHarness.create();

    await harness.navigateByUrl('/contracts/7');

    expect(TestBed.inject(Router).url).toBe('/login?next=%2Fcontracts%2F7');
  });

  it('lets a signed-in user through', async () => {
    const signingIn = TestBed.inject(AuthService).signIn('trader', 'secret');
    TestBed.inject(HttpTestingController).expectOne('/api/v1/auth/login/').flush(TRADER);
    await signingIn;
    const harness = await RouterTestingHarness.create();

    await harness.navigateByUrl('/contracts/7');

    expect(TestBed.inject(Router).url).toBe('/contracts/7');
  });
});
