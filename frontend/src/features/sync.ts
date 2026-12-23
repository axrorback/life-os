import { useQuery } from '@tanstack/react-query'
import { api, call } from '@/api/client'
import { useAction } from '@/lib/actions'

/** All providers with their accounts. Polls while a sync runs, so its result shows by itself. */
export const useProviders = () =>
  useQuery({
    queryKey: ['providers'],
    queryFn: () => call(api.GET('/api/v1/integrations/providers/')),
    refetchInterval: (query) => (query.state.data?.some((p) => p.connections.some((c) => c.is_syncing)) ? 3000 : false),
  })

/** Sync all connected accounts of one provider, or only the given one. */
export function useSync(provider: string, account = '') {
  const providers = useProviders()
  const connections = (providers.data?.find((p) => p.key === provider)?.connections ?? []).filter((c) => c.status !== 'disconnected' && (!account || c.id === account))
  const sync = useAction(
    async () => {
      if (account) await call(api.POST('/api/v1/integrations/connections/{id}/sync/', { params: { path: { id: account } } }))
      else await call(api.POST('/api/v1/integrations/connections/sync-all/', { body: { provider } }))
    },
    { success: 'Synchronisation started' },
  )
  return { connections, sync, syncing: sync.isPending || connections.some((c) => c.is_syncing) }
}
