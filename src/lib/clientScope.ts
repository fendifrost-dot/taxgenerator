/**
 * Client-scoped storage keys and the legacy owner used for records that
 * existed before bookkeeping tables carried a client identifier.
 */

export const LEGACY_CLIENT_ID = 'a0000000-0000-4000-8000-000000000001';

export const SELECTED_CLIENT_KEY = 'taxgen_selected_client_v1';

export function workflowStorageKey(clientId: string): string {
  return `taxgen_workflow_v1_${clientId}`;
}

export function taxYearStorageKey(clientId: string): string {
  return `taxgen_year_v1_${clientId}`;
}

export function belongsToClient(
  recordClientId: string | undefined,
  selectedClientId: string | null,
): boolean {
  if (!selectedClientId) return false;
  if (!recordClientId) return selectedClientId === LEGACY_CLIENT_ID;
  return recordClientId === selectedClientId;
}
