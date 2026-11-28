import { httpResource } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { Book, PositionReport, PositionRow } from '../../core/api';
import { AuthService } from '../../core/auth.service';
import { errorMessage } from '../../core/errors';
import { formatMonth, formatNetTonnes, formatSignedUsd, today } from '../../core/format';
import {
  MonthPipe,
  NetTonnesPipe,
  PricePipe,
  SignedUsdPipe,
  TonnesPipe,
} from '../../core/format.pipes';
import { buildLadder } from './ladder';

@Component({
  selector: 'app-positions-page',
  imports: [RouterLink, MonthPipe, NetTonnesPipe, PricePipe, SignedUsdPipe, TonnesPipe],
  templateUrl: './positions.page.html',
  styleUrl: './positions.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PositionsPage {
  protected readonly auth = inject(AuthService);
  protected readonly asOf = signal(today());
  protected readonly bookId = signal<number | null>(null);
  protected readonly selected = signal<PositionRow | null>(null);

  protected readonly books = httpResource<Book[]>(() => '/api/v1/books/');
  protected readonly report = httpResource<PositionReport>(() => {
    const bookId = this.bookId();
    const params: Record<string, string | number> = { as_of: this.asOf() };
    if (bookId !== null) {
      params['book'] = bookId;
    }
    return { url: '/api/v1/positions/', params };
  });
  protected readonly ladder = computed(() =>
    this.report.hasValue() ? buildLadder(this.report.value().rows) : null,
  );
  protected readonly errorMessage = errorMessage;

  protected setBook(value: string): void {
    this.bookId.set(value ? Number(value) : null);
    this.selected.set(null);
  }

  protected setAsOf(value: string): void {
    if (value) {
      this.asOf.set(value);
      this.selected.set(null);
    }
  }

  /** What a screen reader announces for a ladder cell; the tests find cells by it too. */
  protected cellLabel(row: PositionRow): string {
    const mtm = row.mtm === null ? 'no price' : `${formatSignedUsd(row.mtm)} USD`;
    return `${row.commodity} ${formatMonth(row.delivery_month)}, net ${formatNetTonnes(row.net_qty)}, MTM ${mtm}`;
  }

  protected isSelected(row: PositionRow): boolean {
    const current = this.selected();
    return (
      current !== null &&
      current.commodity === row.commodity &&
      current.delivery_month === row.delivery_month
    );
  }
}
