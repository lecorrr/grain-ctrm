import { httpResource } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import {
  Book,
  Commodity,
  Counterparty,
  CursorPage,
  INCOTERMS,
  Incoterm,
  Side,
} from '../../core/api';
import { FieldErrors, errorMessage, fieldErrors } from '../../core/errors';
import { PERCENT, TONNES, USD } from '../../core/patterns';
import { ContractsApi } from './contracts.api';

type FieldName = keyof ContractFormPage['form']['controls'];

/**
 * What each field needs, shown under it once it was touched and is still invalid. The fields
 * listed here also show the server's messages under them.
 */
const FIELD_HINTS: Partial<Record<FieldName, string>> = {
  book: 'Choose one of your books.',
  counterparty: 'Choose a counterparty.',
  commodity: 'Choose a commodity.',
  quantity: 'Tonnes, with up to 3 decimals after a dot, such as 1250.5.',
  tolerance_pct: 'A percentage below 100, with up to 2 decimals, such as 5.',
  price: 'USD per tonne, with up to 2 decimals after a dot, such as 231.50.',
  delivery_from: 'Pick the first day of delivery.',
  delivery_to: 'Pick the last day of delivery.',
};

const REFUSED_FIELDS = 'Not saved. Check the messages under the fields.';

/** Whether every field the server refused shows its messages under it. */
function shownUnderFields(fields: FieldErrors): boolean {
  const names = Object.keys(fields);
  return names.length > 0 && names.every((name) => name in FIELD_HINTS);
}

@Component({
  selector: 'app-contract-form-page',
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './contract-form.page.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ContractFormPage {
  private readonly api = inject(ContractsApi);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly incoterms = INCOTERMS;
  protected readonly books = httpResource<Book[]>(() => '/api/v1/books/');
  protected readonly tradableBooks = computed(() =>
    (this.books.value() ?? []).filter((book) => book.can_trade),
  );
  protected readonly commodities = httpResource<Commodity[]>(() => '/api/v1/commodities/');
  protected readonly counterparties = httpResource<CursorPage<Counterparty>>(() => ({
    url: '/api/v1/counterparties/',
    params: { is_active: true, page_size: 200 },
  }));

  private readonly fb = inject(NonNullableFormBuilder);
  protected readonly form = this.fb.group({
    side: this.fb.control<Side>('buy'),
    book: [0, Validators.min(1)],
    counterparty: [0, Validators.min(1)],
    commodity: ['', Validators.required],
    quantity: ['', [Validators.required, Validators.pattern(TONNES)]],
    tolerance_pct: ['5.00', [Validators.required, Validators.pattern(PERCENT)]],
    price: ['', [Validators.required, Validators.pattern(USD)]],
    incoterm: this.fb.control<Incoterm>('CPT'),
    delivery_from: ['', Validators.required],
    delivery_to: ['', Validators.required],
  });
  protected readonly serverErrors = signal<FieldErrors>({});
  protected readonly error = signal<string | null>(null);
  protected readonly saving = signal(false);

  protected invalid(name: FieldName): boolean {
    const control = this.form.controls[name];
    return (control.invalid && control.touched) || name in this.serverErrors();
  }

  /** The server's messages for a field, or what the field needs if it fails its own checks. */
  protected messages(name: FieldName): string[] {
    const fromServer = this.serverErrors()[name];
    if (fromServer) {
      return fromServer;
    }
    const control = this.form.controls[name];
    const hint = FIELD_HINTS[name];
    return control.invalid && control.touched && hint ? [hint] : [];
  }

  protected submit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.saving.set(true);
    this.error.set(null);
    this.serverErrors.set({});
    this.api
      .create(this.form.getRawValue())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (contract) => void this.router.navigate(['/contracts', contract.id]),
        error: (error: unknown) => {
          const fields = fieldErrors(error);
          this.serverErrors.set(fields);
          this.error.set(shownUnderFields(fields) ? REFUSED_FIELDS : errorMessage(error));
          this.saving.set(false);
        },
      });
  }
}
