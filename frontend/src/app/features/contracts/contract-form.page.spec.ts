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
    const choices: Record<string, object> = {
      '/api/v1/books/': [{ id: 1, name: 'Export wheat', can_trade: true }],
      '/api/v1/commodities/': [{ id: 1, code: 'WHEAT', name: 'Milling wheat' }],
      '/api/v1/counterparties/': {
        next: null,
        previous: null,
        results: [{ id: 1, name: 'Steppe Harvest Farm' }],
      },
    };
    for (const request of TestBed.inject(HttpTestingController).match(() => true)) {
      const body = choices[request.request.url];
      if (!body) {
        throw new Error(`unexpected request to ${request.request.url}`);
      }
      request.flush(body);
    }
    await fixture.whenStable();
  });

  function enter(name: string, value: string): void {
    const input = element.querySelector<HTMLInputElement>(`input[formControlName=${name}]`);
    if (!input) {
      throw new Error(`no input ${name}`);
    }
    input.value = value;
    input.dispatchEvent(new Event('input'));
  }

  function chooseFirst(name: string): void {
    const select = element.querySelector<HTMLSelectElement>(`select[formControlName=${name}]`);
    const first = select?.options[1];
    if (!select || !first) {
      throw new Error(`no choices in ${name}`);
    }
    select.value = first.value;
    select.dispatchEvent(new Event('change'));
  }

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

  it('sends the reader to the field messages when the server refuses a field', async () => {
    for (const name of ['book', 'counterparty', 'commodity']) {
      chooseFirst(name);
    }
    enter('quantity', '20000000');
    enter('price', '231.50');
    enter('delivery_from', '2027-03-01');
    enter('delivery_to', '2027-03-31');
    element.querySelector<HTMLButtonElement>('button[type=submit]')?.click();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/v1/contracts/')
      .flush(
        { quantity: ['At most 10,000,000 t in one contract.'] },
        { status: 400, statusText: 'Bad Request' },
      );
    await fixture.whenStable();

    expect(messageFor('Quantity')).toBe('At most 10,000,000 t in one contract.');
    expect(element.querySelector('[role=alert]')?.textContent.trim()).toBe(
      'Not saved. Check the messages under the fields.',
    );
  });

  it('puts both sides in one radio group', () => {
    const radios = element.querySelectorAll<HTMLInputElement>('input[type=radio]');

    expect([...radios].map((radio) => radio.name)).toEqual(['side', 'side']);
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
