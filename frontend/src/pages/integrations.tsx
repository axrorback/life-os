import { useQuery } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Badge, Empty, Loaded, Page, Pager, Panel, type Tone } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Checkbox, Field, Input, Select, ToggleRow } from '@/components/ui/form'
import { useProviders } from '@/features/sync'
import { useAction } from '@/lib/actions'
import { formatInstant } from '@/lib/dates'
import { requiredText, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'

type Provider = Schema<'Provider'>
type Connection = Schema<'Connection'>

const STATUS: Record<Connection['status'], [string, Tone]> = { connected: ['Connected', 'good'], error: ['Sync problem', 'warning'], needs_reauth: ['Connect again', 'bad'] }
const NAMES: Record<string, string> = { github: 'GitHub', google: 'Google', imap: 'Email' }

function PermissionsForm({ provider }: { provider: Provider }) {
  const granted = provider.connection?.permissions
  const [chosen, setChosen] = useState(() => new Set(provider.permissions.filter((p) => p.required || granted?.includes(p.key)).map((p) => p.key)))
  const start = useAction(() => call(api.POST('/api/v1/integrations/{provider}/authorize/', { params: { path: { provider: provider.key } }, body: { permissions: [...chosen] } })), {
    onSuccess: ({ authorize_url }) => window.location.assign(authorize_url),
  })
  const toggle = (key: string) => { const next = new Set(chosen); if (!next.delete(key)) next.add(key); setChosen(next) }
  return (
    <div className="grid gap-4">
      <ul className="grid gap-3">
        {provider.permissions.map((p) => (
          <li key={p.key}>
            <label className="flex items-start gap-3">
              <Checkbox className="mt-0.5" checked={chosen.has(p.key)} disabled={p.required} onCheckedChange={() => toggle(p.key)} />
              <span><span className="block text-sm font-medium">{p.label}{p.required && ' (required)'}</span><span className="block text-sm text-muted-foreground">{p.description}</span></span>
            </label>
          </li>
        ))}
      </ul>
      <Button className="justify-self-end" loading={start.isPending} onClick={() => start.mutate()}>Continue to {provider.name}</Button>
    </div>
  )
}

const imapSchema = z.object({
  host: z.string().trim().regex(/^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/, 'Enter a server name, such as imap.gmail.com.'),
  port: z.string().regex(/^\d{1,5}$/, 'Enter a port number.'), username: requiredText(254), password: z.string().min(1, 'This field is required.'),
})

function ImapForm({ close }: { close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: imapSchema, defaults: { host: '', port: '993', username: '', password: '' },
    save: (v) => call(api.POST('/api/v1/integrations/imap/connect/', { body: { ...v, port: Number(v.port) } })), success: 'Email connected', onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-[1fr_6rem]">
      <Field label="IMAP server" error={fail('host')}>{(p) => <Input {...p} autoFocus placeholder="imap.example.com" {...form.register('host')} />}</Field>
      <Field label="Port" error={fail('port')}>{(p) => <Input {...p} inputMode="numeric" {...form.register('port')} />}</Field>
      <Field label="Username" error={fail('username')} className="sm:col-span-2">{(p) => <Input {...p} autoComplete="off" {...form.register('username')} />}</Field>
      <Field label="App password" hint="Create one in your mail account. It is stored encrypted, and only message headers are read." error={fail('password')} className="sm:col-span-2">{(p) => <Input {...p} type="password" autoComplete="new-password" {...form.register('password')} />}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} label="Connect" onCancel={close} /></div>
    </form>
  )
}

function DisconnectDialog({ connection, name, close }: { connection: Connection; name: string; close: () => void }) {
  const [deleteData, setDeleteData] = useState(false)
  const disconnect = useAction(() => call(api.DELETE('/api/v1/integrations/connections/{id}/', { params: { path: { id: connection.id }, query: { delete_data: deleteData } } })), { success: `${name} disconnected`, onSuccess: close })
  return (
    <div className="grid gap-4">
      <label className="flex items-start gap-3 text-sm"><Checkbox className="mt-0.5" checked={deleteData} onCheckedChange={(v) => setDeleteData(v === true)} /><span><b className="block font-medium">Also delete everything it collected</b><span className="text-muted-foreground">This cannot be undone. If you leave it off, your history stays.</span></span></label>
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={close}>Cancel</Button><Button variant="destructive" loading={disconnect.isPending} onClick={() => disconnect.mutate()}>Disconnect</Button></div>
    </div>
  )
}

function ProviderPanel({ provider }: { provider: Provider }) {
  const { timezone } = useUser()
  const [dialog, setDialog] = useState<'connect' | 'disconnect'>()
  const { connection } = provider
  const path = { path: { id: connection?.id ?? '' } }
  const sync = useAction(() => call(api.POST('/api/v1/integrations/connections/{id}/sync/', { params: path })), { success: 'Synchronisation started' })
  const update = useAction((body: { auto_sync?: boolean; sync_interval_minutes?: number }) => call(api.PATCH('/api/v1/integrations/connections/{id}/', { params: path, body })))
  const oauth = provider.connect_method === 'oauth'
  const syncing = sync.isPending || connection?.is_syncing
  const intervals = [...new Set([15, 30, 60, 180, 360, 720, 1440, connection?.sync_interval_minutes ?? 60])].sort((a, b) => a - b)
  return (
    <Panel title={provider.name} note={provider.description} actions={connection ? <Badge tone={STATUS[connection.status][1]}>{STATUS[connection.status][0]}</Badge> : undefined}>
      {!connection ? (
        provider.is_configured ? <Button onClick={() => setDialog('connect')}>Connect {provider.name}</Button>
          : <p className="text-sm text-muted-foreground">Not set up on this server yet. Add the {provider.name} client ID and secret to the server’s .env file; docs/integrations.md has the steps.</p>
      ) : (
        <div className="grid gap-3">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
            <dt className="text-muted-foreground">Account</dt>
            <dd className="min-w-0 truncate">{connection.account_url ? <a href={connection.account_url} target="_blank" rel="noreferrer" className="hover:underline">{connection.account_name}</a> : connection.account_name}</dd>
            {provider.permissions.length > 0 && <><dt className="text-muted-foreground">Can read</dt><dd>{provider.permissions.filter((p) => connection.permissions.includes(p.key)).map((p) => p.label).join(', ') || 'Nothing'}</dd></>}
            <dt className="text-muted-foreground">Last sync</dt><dd>{formatInstant(connection.last_synced_at, timezone)}</dd>
          </dl>
          {connection.last_error && <p role="alert" className="rounded-lg border border-destructive/40 p-2.5 text-sm">{connection.last_error}</p>}
          <ToggleRow label="Sync automatically" checked={connection.auto_sync} disabled={update.isPending} onCheckedChange={(auto_sync) => update.mutate({ auto_sync })} />
          {connection.auto_sync && (
            <label className="flex items-center justify-between gap-3 text-sm font-medium">Every
              <Select className="w-auto" value={connection.sync_interval_minutes} onChange={(e) => update.mutate({ sync_interval_minutes: Number(e.target.value) })}>{intervals.map((m) => <option key={m} value={m}>{m < 60 ? `${m} minutes` : `${m / 60} hour${m === 60 ? '' : 's'}`}</option>)}</Select>
            </label>
          )}
          <div className="flex flex-wrap gap-2 pt-1">
            <Button size="sm" variant="outline" loading={syncing} onClick={() => sync.mutate()}>{!syncing && <RefreshCw />}{syncing ? 'Syncing' : 'Sync now'}</Button>
            <Button size="sm" variant="outline" onClick={() => setDialog('connect')}>{connection.status === 'needs_reauth' ? 'Connect again' : oauth ? 'Change access' : 'Change account'}</Button>
            <Button size="sm" variant="ghost" onClick={() => setDialog('disconnect')}>Disconnect</Button>
          </div>
        </div>
      )}
      <Dialog open={dialog === 'connect'} onOpenChange={() => setDialog(undefined)} title={`Connect ${provider.name}`} description={oauth ? 'Choose what MyLife OS may read. You can change this later.' : undefined}>{oauth ? <PermissionsForm provider={provider} /> : <ImapForm close={() => setDialog(undefined)} />}</Dialog>
      {connection && <Dialog open={dialog === 'disconnect'} onOpenChange={() => setDialog(undefined)} title={`Disconnect ${provider.name}?`} description="Stored access is deleted and syncing stops."><DisconnectDialog connection={connection} name={provider.name} close={() => setDialog(undefined)} /></Dialog>}
    </Panel>
  )
}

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
  const [page, setPage] = useState(1)
  const runs = useQuery({ queryKey: ['sync-runs', page], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/integrations/sync-runs/', { params: { query: { page, page_size: 10 } } })) })
  const counts = (result: unknown) => (result && typeof result === 'object' ? Object.entries(result).filter(([, v]) => typeof v === 'number' && v > 0).map(([k, v]) => `${v} ${k.replaceAll('_', ' ')}`).join(', ') : '')
  return (
    <Panel title="Sync history">
      <Loaded query={runs}>
        {(data) => data.count === 0 ? <Empty title="Nothing synced yet" /> : (
          <>
            <ul className="divide-y">
              {data.results.map((r) => (
                <li key={r.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2 text-sm">
                  <span className="font-medium">{NAMES[r.provider] ?? r.provider}</span><Badge tone={RUN[r.status][1]}>{RUN[r.status][0]}</Badge>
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
    <Page title="Integrations" description="Nothing is collected until you connect it. Access is stored encrypted.">
      <Loaded query={providers} skeleton="h-64">
        {(rows) => <div className="grid items-start gap-6 lg:grid-cols-2"><Telegram />{rows.map((p) => <ProviderPanel key={p.key} provider={p} />)}<Takeout /></div>}
      </Loaded>
      <SyncHistory />
    </Page>
  )
}
