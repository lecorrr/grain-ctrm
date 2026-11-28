import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { Decimal } from '../../core/api';
import { formatTonnes } from '../../core/format';

/** Delivered tonnes against the contract quantity and its tolerance band. */
@Component({
  selector: 'app-delivery-progress',
  template: `
    <div class="track" role="img" [attr.aria-label]="summary()">
      <div class="band" [style.left.%]="minPct()" [style.width.%]="100 - minPct()"></div>
      <div class="fill" [style.width.%]="deliveredPct()"></div>
      <div class="mark" [style.left.%]="quantityPct()"></div>
    </div>
    <p>{{ summary() }}</p>
  `,
  styles: `
    :host {
      display: block;
    }
    .track {
      position: relative;
      height: 0.9rem;
      background: var(--ground);
      border: 1px solid var(--rule-strong);
      border-radius: var(--radius);
      overflow: hidden;
    }
    .band {
      position: absolute;
      inset-block: 0;
      background: var(--wheat-wash);
    }
    .fill {
      position: absolute;
      inset-block: 0;
      left: 0;
      background: var(--ink);
      opacity: 0.75;
    }
    .mark {
      position: absolute;
      inset-block: -1px;
      width: 2px;
      background: var(--wheat);
    }
    p {
      margin: var(--space-2) 0 0;
      font-size: var(--step--1);
      color: var(--ink-muted);
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DeliveryProgress {
  readonly quantity = input.required<Decimal>();
  readonly delivered = input.required<Decimal>();
  readonly minQuantity = input.required<Decimal>();
  readonly maxQuantity = input.required<Decimal>();

  /** The bar runs from zero to the most that may be delivered. */
  private readonly scale = computed(() => Number(this.maxQuantity()) || 1);

  protected readonly deliveredPct = computed(() =>
    Math.min(100, (Number(this.delivered()) / this.scale()) * 100),
  );
  protected readonly quantityPct = computed(() => (Number(this.quantity()) / this.scale()) * 100);
  protected readonly minPct = computed(() => (Number(this.minQuantity()) / this.scale()) * 100);
  protected readonly summary = computed(
    () =>
      `Delivered ${formatTonnes(this.delivered())} of ${formatTonnes(this.quantity())}. ` +
      `Completes from ${formatTonnes(this.minQuantity())}, ` +
      `accepts up to ${formatTonnes(this.maxQuantity())}.`,
  );
}
