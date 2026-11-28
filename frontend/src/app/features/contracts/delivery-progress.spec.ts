import { TestBed } from '@angular/core/testing';

import { DeliveryProgress } from './delivery-progress';

describe('DeliveryProgress', () => {
  async function render(delivered: string): Promise<HTMLElement> {
    const fixture = TestBed.createComponent(DeliveryProgress);
    fixture.componentRef.setInput('quantity', '1000.000');
    fixture.componentRef.setInput('delivered', delivered);
    fixture.componentRef.setInput('minQuantity', '950.000');
    fixture.componentRef.setInput('maxQuantity', '1050.000');
    await fixture.whenStable();
    return fixture.nativeElement as HTMLElement;
  }

  it('scales the bar to the most that may be delivered', async () => {
    const element = await render('525.000');

    expect(element.querySelector<HTMLElement>('.fill')?.style.width).toBe('50%');
    expect(element.querySelector<HTMLElement>('.band')?.style.left).toMatch(/^90\.47/);
  });

  it('describes the delivery in words, for screen readers too', async () => {
    const element = await render('952.500');

    const summary =
      'Delivered 952.500 t of 1,000.000 t. Completes from 950.000 t, accepts up to 1,050.000 t.';
    expect(element.querySelector('p')?.textContent.trim()).toBe(summary);
    expect(element.querySelector('.track')?.getAttribute('aria-label')).toBe(summary);
  });

  it('never draws past the end of the bar', async () => {
    const element = await render('2000.000');

    expect(element.querySelector<HTMLElement>('.fill')?.style.width).toBe('100%');
  });
});
