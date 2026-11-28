import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { ContractFormPage } from './contract-form.page';

describe('ContractFormPage', () => {
  let fixture: ComponentFixture<ContractFormPage>;
  let element: HTMLElement;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    fixture = TestBed.createComponent(ContractFormPage);
    element = fixture.nativeElement as HTMLElement;
    // The page loads its choices first; answer those requests so it can settle.
    TestBed.tick();
    for (const request of TestBed.inject(HttpTestingController).match(() => true)) {
      const page = request.request.url.endsWith('/counterparties/');
      request.flush(page ? { next: null, previous: null, results: [] } : []);
    }
    await fixture.whenStable();
  });

  function messageFor(label: string): string | undefined {
    const field = [...element.querySelectorAll('label.field')].find((node) =>
      node.textContent.trim().startsWith(label),
    );
    return field?.querySelector('.field-error')?.textContent.trim();
  }

  it('says what every missing field needs when saved empty', async () => {
    element.querySelector<HTMLButtonElement>('button[type=submit]')?.click();
    await fixture.whenStable();

    expect(messageFor('Book')).toBe('Choose one of your books.');
    expect(messageFor('Counterparty')).toBe('Choose a counterparty.');
    expect(messageFor('Commodity')).toBe('Choose a commodity.');
    expect(messageFor('Quantity')).toMatch(/^Tonnes/);
    expect(messageFor('Price')).toMatch(/^USD per tonne/);
    expect(messageFor('Delivery from')).toBe('Pick the first day of delivery.');
    expect(messageFor('Delivery to')).toBe('Pick the last day of delivery.');
    expect(messageFor('Tolerance')).toBeUndefined();
  });

  it('explains a decimal comma once the field is left', async () => {
    const quantity = element.querySelector<HTMLInputElement>('input[formControlName=quantity]');
    expect(quantity).not.toBeNull();
    if (quantity) {
      quantity.value = '100,5';
      quantity.dispatchEvent(new Event('input'));
      quantity.dispatchEvent(new Event('blur'));
    }
    await fixture.whenStable();

    expect(messageFor('Quantity')).toContain('after a dot');
    expect(messageFor('Price')).toBeUndefined();
  });
});
