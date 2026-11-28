import { httpResource } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  input,
  linkedSignal,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router, RouterLink } from '@angular/router';

import { Book, Commodity, Contract, CursorPage } from '../../core/api';
import { errorMessage } from '../../core/errors';
import { MonthPipe, PricePipe, TonnesPipe } from '../../core/format.pipes';
import { ContractsApi } from './contracts.api';

const STATUSES = ['draft', 'confirmed', 'completed', 'cancelled'] as const;

@Component({
  selector: 'app-contracts-page',
  imports: [RouterLink, MonthPipe, PricePipe, TonnesPipe],
  templateUrl: './contracts.page.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ContractsPage {
  // Filters come from the query string, so a filtered list can be bookmarked and shared.
  readonly status = input<string>();
  readonly side = input<string>();
  readonly commodity = input<string>();
  /** First day of a delivery month, as YYYY-MM-DD. */
  readonly month = input<string>();
  readonly book = input<string>();

  private readonly router = inject(Router);
  private readonly api = inject(ContractsApi);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly statuses = STATUSES;
  protected readonly books = httpResource<Book[]>(() => '/api/v1/books/');
  protected readonly commodities = httpResource<Commodity[]>(() => '/api/v1/commodities/');
  protected readonly canCreate = computed(() => this.books.value()?.some((b) => b.can_trade));

  private readonly filters = computed(() => {
    const params: Record<string, string> = {};
    for (const [name, value] of [
      ['status', this.status()],
      ['side', this.side()],
      ['commodity', this.commodity()],
      ['delivery_month', this.month()],
      ['book', this.book()],
    ] as const) {
      if (value) {
        params[name] = value;
      }
    }
    return params;
  });
  protected readonly firstPage = httpResource<CursorPage<Contract>>(() => ({
    url: '/api/v1/contracts/',
    params: this.filters(),
  }));
  /** Pages added with "Load more"; a new first page (new filters) starts over. */
  private readonly morePages = linkedSignal<
    CursorPage<Contract> | undefined,
    CursorPage<Contract>[]
  >({
    source: () => this.firstPage.value(),
    computation: () => [],
  });
  protected readonly contracts = computed(() => [
    ...(this.firstPage.value()?.results ?? []),
    ...this.morePages().flatMap((page) => page.results),
  ]);
  protected readonly next = computed(() => {
    const last = this.morePages().at(-1) ?? this.firstPage.value();
    return last?.next ?? null;
  });
  protected readonly loadingMore = signal(false);
  protected readonly loadMoreError = signal<string | null>(null);
  protected readonly errorMessage = errorMessage;

  protected filter(name: string, value: string): void {
    void this.router.navigate([], {
      queryParams: { [name]: value || null },
      queryParamsHandling: 'merge',
    });
  }

  protected filterMonth(value: string): void {
    this.filter('month', value ? `${value}-01` : '');
  }

  protected loadMore(): void {
    const next = this.next();
    if (!next) {
      return;
    }
    this.loadingMore.set(true);
    this.loadMoreError.set(null);
    this.api
      .page<Contract>(next)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (page) => {
          this.morePages.update((pages) => [...pages, page]);
          this.loadingMore.set(false);
        },
        error: (error: unknown) => {
          this.loadMoreError.set(errorMessage(error));
          this.loadingMore.set(false);
        },
      });
  }
}
