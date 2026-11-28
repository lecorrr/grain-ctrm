import { HttpErrorResponse, httpResource } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { Book, Contract, CursorPage, Delivery } from '../../core/api';
import { FieldErrors, errorMessage, fieldErrors } from '../../core/errors';
import { today } from '../../core/format';
import { DayPipe, MonthPipe, PricePipe, TonnesPipe } from '../../core/format.pipes';
import { TICKET, TONNES } from '../../core/patterns';
import { contractActions } from './contract-actions';
import { ContractAction, ContractsApi } from './contracts.api';
import { DeliveryProgress } from './delivery-progress';

@Component({
  selector: 'app-contract-detail-page',
  imports: [
    ReactiveFormsModule,
    RouterLink,
    DeliveryProgress,
    DayPipe,
    MonthPipe,
    PricePipe,
    TonnesPipe,
  ],
  templateUrl: './contract-detail.page.html',
  styleUrl: './contract-detail.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ContractDetailPage {
  /** The contract id, from the route. */
  readonly id = input.required<string>();

  private readonly api = inject(ContractsApi);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly contract = httpResource<Contract>(() => `/api/v1/contracts/${this.id()}/`);
  protected readonly deliveries = httpResource<CursorPage<Delivery>>(
    () => `/api/v1/contracts/${this.id()}/deliveries/`,
  );
  protected readonly books = httpResource<Book[]>(() => '/api/v1/books/');
  protected readonly canTrade = computed(() => {
    const contract = this.contract.value();
    return (
      contract !== undefined &&
      (this.books.value() ?? []).some((book) => book.id === contract.book.id && book.can_trade)
    );
  });
  protected readonly actions = computed(() => {
    const contract = this.contract.value();
    return contract === undefined ? null : contractActions(contract);
  });
  protected readonly notFound = computed(() => {
    const error = this.contract.error();
    return error instanceof HttpErrorResponse && error.status === 404;
  });

  protected readonly busy = signal(false);
  protected readonly actionError = signal<string | null>(null);
  protected readonly confirmingCancel = signal(false);

  protected readonly deliveryForm = inject(NonNullableFormBuilder).group({
    ticket_number: ['', [Validators.required, Validators.pattern(TICKET)]],
    delivered_on: [today(), Validators.required],
    quantity: ['', [Validators.required, Validators.pattern(TONNES)]],
  });
  protected readonly deliveryErrors = signal<FieldErrors>({});
  protected readonly deliveryError = signal<string | null>(null);
  protected readonly errorMessage = errorMessage;

  protected act(contract: Contract, action: ContractAction): void {
    this.busy.set(true);
    this.actionError.set(null);
    this.confirmingCancel.set(false);
    this.api
      .act(contract.id, action)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (updated) => {
          this.contract.set(updated);
          this.busy.set(false);
        },
        error: (error: unknown) => {
          this.actionError.set(errorMessage(error));
          this.busy.set(false);
        },
      });
  }

  protected recordDelivery(contract: Contract): void {
    if (this.deliveryForm.invalid) {
      this.deliveryForm.markAllAsTouched();
      return;
    }
    this.busy.set(true);
    this.deliveryError.set(null);
    this.deliveryErrors.set({});
    this.api
      .recordDelivery(contract.id, this.deliveryForm.getRawValue())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          const deliveredOn = this.deliveryForm.controls.delivered_on.value;
          this.deliveryForm.reset({ delivered_on: deliveredOn });
          this.contract.reload();
          this.deliveries.reload();
          this.busy.set(false);
        },
        error: (error: unknown) => {
          this.deliveryErrors.set(fieldErrors(error));
          this.deliveryError.set(errorMessage(error));
          this.busy.set(false);
        },
      });
  }
}
