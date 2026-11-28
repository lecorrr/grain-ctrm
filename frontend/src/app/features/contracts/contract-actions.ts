import { Contract } from '../../core/api';

export interface ContractActions {
  confirm: boolean;
  complete: boolean;
  cancel: boolean;
}

/** What a trader can still do with a contract: the rules the API enforces, so no button can only fail. */
export function contractActions(
  contract: Pick<Contract, 'status' | 'delivered_quantity' | 'min_quantity'>,
): ContractActions {
  const delivered = Number(contract.delivered_quantity);
  return {
    confirm: contract.status === 'draft',
    complete: contract.status === 'confirmed' && delivered >= Number(contract.min_quantity),
    cancel: (contract.status === 'draft' || contract.status === 'confirmed') && delivered === 0,
  };
}
