import { describe, expect, it } from 'vitest';
import { belongsToClient, LEGACY_CLIENT_ID, workflowStorageKey } from './clientScope';

describe('clientScope', () => {
  it('keeps unscoped legacy records on the legacy client only', () => {
    expect(belongsToClient(undefined, LEGACY_CLIENT_ID)).toBe(true);
    expect(belongsToClient(undefined, 'other-client')).toBe(false);
  });

  it('does not mix two taxpayers', () => {
    expect(belongsToClient('client-a', 'client-a')).toBe(true);
    expect(belongsToClient('client-a', 'client-b')).toBe(false);
    expect(belongsToClient('client-a', null)).toBe(false);
  });

  it('stores workflow under a per-client key', () => {
    expect(workflowStorageKey('client-a')).not.toBe(workflowStorageKey('client-b'));
  });
});
