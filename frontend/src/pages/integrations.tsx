import { useQuery } from '@tanstack/react-query'
import { Plus, RefreshCw } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { type Schema, api, call } from '@/api/client'
import { Badge, Empty, Loaded, Page, Pager, Panel, type Tone } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Input, Select, ToggleRow } from '@/components/ui/form'
import { AccountSelect, type Connection, DisconnectForm, ImapForm, KeyDetails, KeyForm, PermissionsForm, type Provider, RenameForm, TaskListsForm, TokenForm } from '@/features/accounts'
import { useProviders } from '@/features/sync'
import { useAction } from '@/lib/actions'
import { formatInstant } from '@/lib/dates'
import { useUser } from '@/lib/session'


const STATUS: Record<Connection['status'], [string, Tone]> = { connected: ['Connected', 'good'], error: ['Sync problem', 'warning'], needs_reauth: ['Connect again', 'bad'], disconnected: ['History kept', 'neutral'] }
type Ask = 'connect' | 'rename' | 'task-lists' | 'renew-key' | 'disconnect'

function Account({ provider, connection }: { provider: Provider; connection: Connection }) {
  const { timezone } = useUser()
  const [ask, setAsk] = useState<Ask>()
  const close = () => setAsk(undefined)
  const params = { path: { id: connection.id } }
  const sync = useAction(() => call(api.POST('/api/v1/integrations/connections/{id}/sync/', { params })), { success: 'Synchronisation started' })
  const update = useAction((body: { auto_sync?: boolean; sync_interval_minutes?: number }) => call(api.PATCH('/api/v1/integrations/connections/{id}/', { params, body })))
  const renew = useAction(() => call(api.POST('/api/v1/integrations/connections/{id}/renew-key/', { params })), { onSuccess: () => setAsk('renew-key') })
  const generated = provider.connect_method === 'generated'
  const active = connection.status !== 'disconnected'
  const syncing = sync.isPending || connection.is_syncing
  const readable = provider.permissions.filter((p) => connection.permissions.includes(p.key)).map((p) => p.label).join(', ')
  const intervals = [...new Set([15, 30, 60, 180, 360, 720, 1440, connection.sync_interval_minutes])].sort((a, b) => a - b)
  const facts = [
    connection.name !== connection.account_name && !generated && connection.account_name,
    connection.key_ending && `Key ends in ${connection.key_ending}`,
    connection.last_synced_at ? `${generated ? 'Last received' : 'Synced'} ${formatInstant(connection.last_synced_at, timezone)}` : generated ? 'Nothing received yet' : 'Not synced yet',
  ].filter(Boolean).join(' · ')
  return (
    <li className="grid gap-2 py-3.5 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 basis-40">
          <p className="font-medium break-words">{connection.account_url ? <a href={connection.account_url} target="_blank" rel="noreferrer" className="hover:underline">{connection.name}</a> : connection.name}</p>
          <p className="text-sm break-words text-muted-foreground">{facts}</p>
          {active && readable && <p className="text-sm text-muted-foreground">Reads {readable}</p>}
        </div>
        <Badge tone={STATUS[connection.status][1]}>{STATUS[connection.status][0]}</Badge>
      </div>
      {connection.last_error && <p role="alert" className="rounded-lg border border-destructive/40 p-2.5 text-sm break-words">{connection.last_error}</p>}
      {active && !generated && (
        <div className="flex flex-wrap items-center justify-between gap-x-4">
          <div className="flex-1 basis-52"><ToggleRow label="Sync automatically" checked={connection.auto_sync} disabled={update.isPending} onCheckedChange={(auto_sync) => update.mutate({ auto_sync })} /></div>
          {connection.auto_sync && <Select aria-label={`How often ${connection.name} syncs`} className="w-auto" value={connection.sync_interval_minutes} onChange={(e) => update.mutate({ sync_interval_minutes: Number(e.target.value) })}>{intervals.map((m) => <option key={m} value={m}>{m < 60 ? `Every ${m} minutes` : m === 60 ? 'Every hour' : `Every ${m / 60} hours`}</option>)}</Select>}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {active && !generated && <Button size="sm" variant="outline" loading={syncing} onClick={() => sync.mutate()}>{!syncing && <RefreshCw />}{syncing ? 'Syncing' : 'Sync now'}</Button>}
        {active && provider.has_task_lists && <Button size="sm" variant="outline" onClick={() => setAsk('task-lists')}>Choose tasks</Button>}
        {generated ? (
          <Confirm title={`New key for ${connection.name}?`} description="The old key stops working at once. Put the new one everywhere the old one is used." confirmLabel="Create new key" onConfirm={() => renew.mutate()} trigger={<Button size="sm" variant="outline" loading={renew.isPending}>New key</Button>} />
        ) : provider.is_configured && <Button size="sm" variant="outline" onClick={() => setAsk('connect')}>{connection.status === 'needs_reauth' || !active ? 'Connect again' : provider.connect_method === 'oauth' ? 'Change access' : provider.connect_method === 'token' ? 'Change token' : 'Change password'}</Button>}
        {active && <Button size="sm" variant="ghost" onClick={() => setAsk('rename')}>Rename</Button>}
        <Button size="sm" variant="ghost" onClick={() => setAsk('disconnect')}>{active ? 'Disconnect' : 'Delete history'}</Button>
      </div>
      <ConnectDialog provider={provider} connection={connection} open={ask === 'connect'} close={close} />
      <Dialog open={ask === 'rename'} onOpenChange={close} title={`Rename ${connection.name}`}><RenameForm connection={connection} close={close} /></Dialog>
      <Dialog open={ask === 'task-lists'} onOpenChange={close} title={`Tasks from ${connection.name}`} description="Tasks from the databases you choose appear under Tasks and in your plan."><TaskListsForm connection={connection} close={close} /></Dialog>
      <Dialog open={ask === 'renew-key'} onOpenChange={close} title={`New key for ${connection.name}`}>{renew.data && <KeyDetails provider={provider.key} value={renew.data.key} close={close} />}</Dialog>
      <Dialog open={ask === 'disconnect'} onOpenChange={close} title={active ? `Disconnect ${connection.name}?` : `Delete the history of ${connection.name}?`} description={active ? 'Stored access is deleted and nothing new is collected.' : undefined}><DisconnectForm connection={connection} close={close} /></Dialog>
    </li>
  )
}

function ConnectDialog({ provider, connection, open, close }: { provider: Provider; connection?: Connection; open: boolean; close: () => void }) {
  const oauth = provider.connect_method === 'oauth'
  const forms = {
    oauth: <PermissionsForm provider={provider} connection={connection} />, credentials: <ImapForm close={close} />,
    token: <TokenForm provider={provider} close={close} />, generated: <KeyForm provider={provider} close={close} />,
  }
  return <Dialog open={open} onOpenChange={close} title={connection ? `Connect ${connection.name}` : provider.connect_method === 'generated' ? `New key: ${provider.name}` : `Add ${provider.name}`} description={oauth ? 'Choose what MyLife OS may read. You can change this later.' : undefined}>{forms[provider.connect_method]}</Dialog>
}

function ProviderPanel({ provider }: { provider: Provider }) {
  const [adding, setAdding] = useState(false)
  const { connections } = provider
  const add = provider.connect_method === 'generated' ? 'Create a key' : connections.length ? 'Add account' : `Connect ${provider.name}`
  return (
    <Panel title={provider.name} note={provider.description} actions={connections.length > 0 && provider.is_configured && <Button size="sm" variant="outline" onClick={() => setAdding(true)}><Plus />{add}</Button>}>
      {provider.key === 'browser_extension' && <ExtensionSteps open={!connections.length} />}
      {connections.length > 0 && <ul className="divide-y">{connections.map((c) => <Account key={c.id} provider={provider} connection={c} />)}</ul>}
      {!connections.length && provider.is_configured && <Button onClick={() => setAdding(true)}>{add}</Button>}
      {!provider.is_configured && <p className="text-sm text-muted-foreground">Not set up on this server yet. Add the {provider.name} client ID and secret to the server’s .env file; docs/integrations.md has the steps.</p>}
      <ConnectDialog provider={provider} open={adding} close={() => setAdding(false)} />
    </Panel>
  )
}

const ExtensionSteps = ({ open }: { open: boolean }) => (
  <details open={open} className="mb-4 text-sm">
    <summary className="cursor-pointer font-medium">Install it in Chrome, Edge or Brave</summary>
    <ol className="mt-2 list-decimal space-y-1 pl-5">
      <li><a className="text-accent hover:underline" href="/mylifeos-extension.zip" download>Download the extension</a> and unpack it into a folder that stays where it is.</li>
      <li>Open <code>chrome://extensions</code>, turn on Developer mode, choose Load unpacked and select the folder.</li>
      <li>Create a key here, then enter it and the server address on the page the extension opens.</li>
      <li>Add the sites it may see. The browser hides all others from it.</li>
    </ol>
  </details>
)

function Telegram() {
  const { telegram, timezone } = useUser()
  const link = useAction(() => call(api.POST('/api/v1/accounts/telegram/link-code/')))
  const unlink = useAction(() => call(api.DELETE('/api/v1/accounts/telegram/link-code/')), { success: 'Telegram unlinked' })
  return (
    <Panel title="Telegram" note="Plan, check off habits and get reminders in the bot." actions={telegram && <Badge tone={telegram.is_blocked ? 'bad' : 'good'}>{telegram.is_blocked ? 'Bot is blocked' : 'Linked'}</Badge>}>
      {telegram ? (
        <div className="grid gap-3">
          <p className="text-sm">{telegram.first_name} {telegram.username && <span className="text-muted-foreground">@{telegram.username}</span>}<span className="block text-muted-foreground">Last used {formatInstant(telegram.last_seen_at, timezone)}</span></p>
          {telegram.is_blocked && <p className="text-sm text-destructive">Telegram refuses our messages. Unblock the bot and send it /start.</p>}
          <Confirm title="Unlink Telegram?" description="The bot stops answering you and sending reminders until you link it again." confirmLabel="Unlink" onConfirm={() => unlink.mutate()} trigger={<Button size="sm" variant="ghost" className="justify-self-start">Unlink</Button>} />
        </div>
      ) : link.data ? (
        <div className="grid justify-items-start gap-3 text-sm">
          {link.data.deep_link && <Button asChild><a href={link.data.deep_link} target="_blank" rel="noreferrer">Open the bot</a></Button>}
          <p>{link.data.deep_link ? 'Or send' : 'Send'} this to the bot: <code className="rounded bg-muted px-1.5 py-1 text-base font-semibold select-all">/start {link.data.code}</code></p>
          <p className="text-muted-foreground">The code works once, until {formatInstant(link.data.expires_at, timezone)}. Come back to this page afterwards.</p>
        </div>
      ) : <Button loading={link.isPending} onClick={() => link.mutate()}>Link Telegram</Button>}
    </Panel>
  )
}

const IMPORT: Record<Schema<'ImportBatch'>['status'], [string, Tone]> = { pending: ['Waiting', 'neutral'], processing: ['Reading', 'info'], completed: ['Imported', 'good'], failed: ['Failed', 'bad'] }

function Takeout() {
  const { timezone } = useUser()
  const [file, setFile] = useState<File>()
  const imports = useQuery({
    queryKey: ['imports'], queryFn: () => call(api.GET('/api/v1/integrations/imports/', { params: { query: { page_size: 10 } } })),
    refetchInterval: (q) => (q.state.data?.results.some((b) => b.status === 'pending' || b.status === 'processing') ? 2500 : false),
  })
  const upload = useAction((chosen: File) => call(api.POST('/api/v1/integrations/imports/', {
    body: { file: '' }, bodySerializer: () => { const data = new FormData(); data.append('file', chosen); return data },
  })), { success: 'Upload finished, reading the file' })
  const submit = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); if (file) upload.mutate(file) }
  return (
    <Panel title="Google search and browser history" note="Google has no API for this in Uzbekistan, so you export it yourself.">
      <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm">
        <li>Open <a className="text-accent hover:underline" href="https://takeout.google.com/" target="_blank" rel="noreferrer">Google Takeout</a> and select only My Activity (for searches) or Chrome (for browsing).</li>
        <li>For My Activity, choose JSON as the format. HTML files cannot be read.</li>
        <li>Upload the .zip or .json file here. Uploading the same history twice does not create duplicates.</li>
      </ol>
      <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
        <Input type="file" accept=".zip,.json" aria-label="Takeout file" className="flex-1 basis-60 py-1.5" onChange={(e) => setFile(e.target.files?.[0])} />
        <Button type="submit" disabled={!file} loading={upload.isPending}>Import</Button>
      </form>
      <Loaded query={imports} skeleton="mt-3 h-10">
        {(data) => (
          <ul className="mt-3 divide-y">
            {data.results.map((b) => (
              <li key={b.id} className="py-2 text-sm">
                <p className="flex items-center gap-2"><span className="min-w-0 truncate">{b.original_name}</span><Badge tone={IMPORT[b.status][1]}>{IMPORT[b.status][0]}</Badge></p>
                <p className="text-muted-foreground">{formatInstant(b.created_at, timezone)}{b.status === 'completed' && `: ${b.found} found, ${b.created} new, ${b.skipped} skipped`}</p>
                {b.error && <p className="text-destructive">{b.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Panel>
  )
}

const RUN: Record<Schema<'SyncRun'>['status'], [string, Tone]> = { running: ['Running', 'info'], succeeded: ['Succeeded', 'good'], partial: ['Partly', 'warning'], failed: ['Failed', 'bad'] }

function SyncHistory() {
  const { timezone } = useUser()
  const providers = useProviders()
  const [page, setPage] = useState(1)
  const [account, setAccount] = useState('')
  const query = { page, page_size: 10, ...(account && { connection: account }) }
  const runs = useQuery({ queryKey: ['sync-runs', query], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/integrations/sync-runs/', { params: { query } })) })
  const counts = (result: unknown) => (result && typeof result === 'object' ? Object.entries(result).filter(([, v]) => typeof v === 'number' && v > 0).map(([k, v]) => `${v} ${k.replaceAll('_', ' ')}`).join(', ') : '')
  return (
    <Panel title="Sync history" actions={<AccountSelect className="w-auto max-w-60" value={account} onChange={(e) => { setAccount(e.target.value); setPage(1) }} />}>
      <Loaded query={runs}>
        {(data) => data.count === 0 ? <Empty title="Nothing synced yet" /> : (
          <>
            <ul className="divide-y">
              {data.results.map((r) => (
                <li key={r.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2 text-sm">
                  <span className="font-medium">{providers.data?.find((p) => p.key === r.provider)?.name ?? r.provider}: {r.account_name}</span><Badge tone={RUN[r.status][1]}>{RUN[r.status][0]}</Badge>
                  <span className="text-muted-foreground">{formatInstant(r.created_at, timezone)}{r.trigger === 'automatic' && ', automatic'}</span>
                  {counts(r.result) && <span>{counts(r.result)}</span>}{r.error && <span className="basis-full break-words text-destructive">{r.error}</span>}
                </li>
              ))}
            </ul>
            <Pager page={page} pageSize={10} count={data.count} onChange={setPage} />
          </>
        )}
      </Loaded>
    </Panel>
  )
}

export function IntegrationsPage() {
  const providers = useProviders()
  return (
    <Page title="Integrations" description="Connect as many accounts of each service as you like. Nothing is collected before that, and access is stored encrypted.">
      <Loaded query={providers} skeleton="h-64">
        {(rows) => <div className="gap-6 max-lg:grid lg:columns-2 lg:*:mb-6 lg:*:break-inside-avoid"><Telegram />{rows.map((p) => <ProviderPanel key={p.key} provider={p} />)}<Takeout /></div>}
      </Loaded>
      <SyncHistory />
    </Page>
  )
}
