import { useQuery } from '@tanstack/react-query'
import { api, call } from '@/api/client'
import { useAction } from '@/lib/actions'

/** All providers with their connections. Polls while a sync runs, so its result shows by itself. */
export const useProviders = () =>
  useQuery({
    queryKey: ['providers'],
    queryFn: () => call(api.GET('/api/v1/integrations/providers/')),
    refetchInterval: (query) => (query.state.data?.some((p) => p.connection?.is_syncing) ? 3000 : false),
  })

export function useSync(provider?: string) {
  const providers = useProviders()
  const sync = useAction(
    (id: string) => call(api.POST('/api/v1/integrations/connections/{id}/sync/', { params: { path: { id } } })),
    { success: 'Synchronisation started' },
  )
  const connection = providers.data?.find((p) => p.key === provider)?.connection ?? null
  return { connection, sync, syncing: sync.isPending || (connection?.is_syncing ?? false) }
}
