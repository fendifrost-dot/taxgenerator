import React, {
  createContext, useCallback, useContext, useEffect, useMemo, useState, ReactNode,
} from 'react';
import { Client } from '@/types/client';
import { listClients } from '@/lib/clientStorage';
import { SELECTED_CLIENT_KEY } from '@/lib/clientScope';
import { loadFromStorage, saveToStorage } from '@/lib/persistence';

interface ClientContextType {
  clients: Client[];
  selectedClientId: string | null;
  selectedClient: Client | null;
  setSelectedClientId: (id: string | null) => void;
  refreshClients: () => Promise<void>;
  loading: boolean;
  error: string | null;
}

const ClientContext = createContext<ClientContextType | undefined>(undefined);

export function ClientProvider({ children }: { children: ReactNode }) {
  const persisted = loadFromStorage<{ selectedClientId: string | null }>(SELECTED_CLIENT_KEY);
  const [clients, setClients] = useState<Client[]>([]);
  const [selectedClientId, setSelectedClientIdState] = useState<string | null>(
    persisted?.selectedClientId ?? null,
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refreshClients = useCallback(async () => {
    setLoading(true);
    try {
      const rows = await listClients();
      setClients(rows);
      setError(null);
    } catch {
      setError('Failed to load clients.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshClients();
  }, [refreshClients]);

  const setSelectedClientId = useCallback((id: string | null) => {
    setSelectedClientIdState(id);
    saveToStorage(SELECTED_CLIENT_KEY, { selectedClientId: id });
  }, []);

  const selectedClient = useMemo(
    () => clients.find(c => c.id === selectedClientId) ?? null,
    [clients, selectedClientId],
  );

  useEffect(() => {
    if (!selectedClientId || loading) return;
    if (clients.length > 0 && !clients.some(c => c.id === selectedClientId)) {
      setSelectedClientId(null);
    }
  }, [clients, loading, selectedClientId, setSelectedClientId]);

  return (
    <ClientContext.Provider
      value={{
        clients,
        selectedClientId,
        selectedClient,
        setSelectedClientId,
        refreshClients,
        loading,
        error,
      }}
    >
      {children}
    </ClientContext.Provider>
  );
}

export function useClient() {
  const ctx = useContext(ClientContext);
  if (!ctx) throw new Error('useClient must be used within a ClientProvider');
  return ctx;
}
