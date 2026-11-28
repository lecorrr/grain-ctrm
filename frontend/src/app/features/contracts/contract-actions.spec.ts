import { ContractStatus } from '../../core/api';
import { contractActions } from './contract-actions';

function contract(status: ContractStatus, delivered: string) {
  return { status, delivered_quantity: delivered, min_quantity: '95.000' };
}

describe('contractActions', () => {
  it('lets a draft be confirmed or cancelled', () => {
    expect(contractActions(contract('draft', '0.000'))).toEqual({
      confirm: true,
      complete: false,
      cancel: true,
    });
  });

  it('lets a confirmed contract without deliveries be cancelled but not completed', () => {
    expect(contractActions(contract('confirmed', '0.000'))).toEqual({
      confirm: false,
      complete: false,
      cancel: true,
    });
  });

  it('offers nothing while deliveries are below the minimum', () => {
    expect(contractActions(contract('confirmed', '60.000'))).toEqual({
      confirm: false,
      complete: false,
      cancel: false,
    });
  });

  it('lets a contract complete once the minimum is delivered', () => {
    expect(contractActions(contract('confirmed', '95.000')).complete).toBe(true);
    expect(contractActions(contract('confirmed', '94.999')).complete).toBe(false);
  });

  it.each<ContractStatus>(['completed', 'cancelled'])(
    'offers nothing on a %s contract',
    (status) => {
      expect(contractActions(contract(status, '100.000'))).toEqual({
        confirm: false,
        complete: false,
        cancel: false,
      });
    },
  );
});
