/** Input rules that mirror the backend serializers, so most mistakes show before saving. */
export const TONNES = /^\d{1,9}(\.\d{1,3})?$/;
export const USD = /^\d{1,17}(\.\d{1,2})?$/;
export const PERCENT = /^\d{1,2}(\.\d{1,2})?$/;
export const TICKET = /^[A-Za-z0-9][A-Za-z0-9/-]{0,31}$/;
