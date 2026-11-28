import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { Contract, CursorPage, Delivery, NewContract, NewDelivery } from '../../core/api';

export type ContractAction = 'confirm' | 'cancel' | 'complete';

@Injectable({ providedIn: 'root' })
export class ContractsApi {
  private readonly http = inject(HttpClient);

  create(contract: NewContract): Observable<Contract> {
    return this.http.post<Contract>('/api/v1/contracts/', contract);
  }

  act(id: number, action: ContractAction): Observable<Contract> {
    return this.http.post<Contract>(`/api/v1/contracts/${id}/${action}/`, null);
  }

  recordDelivery(contractId: number, delivery: NewDelivery): Observable<Delivery> {
    return this.http.post<Delivery>(`/api/v1/contracts/${contractId}/deliveries/`, delivery);
  }

  /** The next page of a list, from the `next` link of the previous one. */
  page<T>(next: string): Observable<CursorPage<T>> {
    // Keep only path and query: behind a proxy the absolute URL may name an inner host.
    const url = new URL(next, window.location.origin);
    return this.http.get<CursorPage<T>>(url.pathname + url.search);
  }
}
