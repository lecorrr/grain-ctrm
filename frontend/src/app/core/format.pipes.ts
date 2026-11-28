import { Pipe, PipeTransform } from '@angular/core';

import { Decimal, IsoDate } from './api';
import {
  formatDay,
  formatMonth,
  formatNetTonnes,
  formatPrice,
  formatSignedUsd,
  formatTonnes,
} from './format';

@Pipe({ name: 'tonnes' })
export class TonnesPipe implements PipeTransform {
  transform(value: Decimal | number): string {
    return formatTonnes(value);
  }
}

@Pipe({ name: 'netTonnes' })
export class NetTonnesPipe implements PipeTransform {
  transform(value: Decimal | number): string {
    return formatNetTonnes(value);
  }
}

@Pipe({ name: 'signedUsd' })
export class SignedUsdPipe implements PipeTransform {
  transform(value: Decimal | number): string {
    return formatSignedUsd(value);
  }
}

@Pipe({ name: 'price' })
export class PricePipe implements PipeTransform {
  transform(value: Decimal | number): string {
    return formatPrice(value);
  }
}

@Pipe({ name: 'month' })
export class MonthPipe implements PipeTransform {
  transform(value: IsoDate): string {
    return formatMonth(value);
  }
}

@Pipe({ name: 'day' })
export class DayPipe implements PipeTransform {
  transform(value: IsoDate): string {
    return formatDay(value);
  }
}
