import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { api, call } from '@/api/client'
import { Page, Panel } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { errorMessage } from '@/lib/actions'

/** Where the provider sends the browser back. The code goes to the API, which checks the state
 *  against the signed-in user and exchanges it; no token ever reaches this page. */
export function OAuthCallbackPage() {
  const { provider = '' } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const queries = useQueryClient()
  const started = useRef(false)
  const [code, state, refused] = [params.get('code'), params.get('state'), params.get('error')]
  const [error, setError] = useState(refused === 'access_denied' ? 'You did not allow access, so nothing was connected.' : refused || !code || !state ? 'The provider did not complete the connection.' : '')

  useEffect(() => {
    if (error || started.current) return
    started.current = true // a code works only once
    call(api.POST('/api/v1/integrations/{provider}/callback/', { params: { path: { provider } }, body: { code: code!, state: state! } }))
      .then(async () => {
        toast.success('Connected. The first sync has started.')
        await queries.invalidateQueries()
        navigate('/integrations', { replace: true })
      })
      .catch((reason) => setError(errorMessage(reason)))
  }, [provider, code, state, error, queries, navigate])

  return (
    <Page title="Connecting your account">
      <Panel>
        {error ? <div className="grid justify-items-start gap-4"><p role="alert">{error}</p><Button asChild><Link to="/integrations">Back to integrations</Link></Button></div> : <p role="status">Checking with the provider…</p>}
      </Panel>
    </Page>
  )
}
