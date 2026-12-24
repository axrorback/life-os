import { Check, Copy } from 'lucide-react'
import { type ComponentProps, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Empty, Loaded } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Checkbox, Field, Input, Select } from '@/components/ui/form'
import { useAction } from '@/lib/actions'
import { requiredText, text, useApiForm } from '@/lib/form'
import { useProviders } from './sync'

export type Provider = Schema<'Provider'>
export type Connection = Provider['connections'][number]

/** Choose one connected account, or all. Hidden while there is nothing to choose between. */
export function AccountSelect({ provider, atLeast = 1, emptyLabel = 'All accounts', ...props }: { provider?: string; atLeast?: number; emptyLabel?: string } & ComponentProps<typeof Select>) {
  const providers = useProviders()
  const groups = (providers.data ?? []).filter((p) => p.connections.length > 0 && (!provider || p.key === provider))
  if (groups.reduce((sum, p) => sum + p.connections.length, 0) < atLeast) return null
  const options = (p: Provider) => p.connections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)
  return (
    <Select aria-label="Account" {...props}>
      <option value="">{emptyLabel}</option>
      {provider ? groups.flatMap(options) : groups.map((p) => <optgroup key={p.key} label={p.name}>{options(p)}</optgroup>)}
    </Select>
  )
}

const LABEL_HINT = 'Your own name for this account, such as Personal or Work. Optional.'

/** Permissions for a provider with OAuth. With a connection it renews that account, without one it adds another. */
export function PermissionsForm({ provider, connection }: { provider: Provider; connection?: Connection }) {
  const [chosen, setChosen] = useState(() => new Set(provider.permissions.filter((p) => p.required || connection?.permissions.includes(p.key)).map((p) => p.key)))
  const [label, setLabel] = useState('')
  const start = useAction(() => call(api.POST('/api/v1/integrations/{provider}/authorize/', {
    params: { path: { provider: provider.key } }, body: { permissions: [...chosen], label: label.trim(), connection: connection?.id },
  })), { onSuccess: ({ authorize_url }) => window.location.assign(authorize_url) })
  const toggle = (key: string) => { const next = new Set(chosen); if (!next.delete(key)) next.add(key); setChosen(next) }
  return (
    <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); start.mutate() }}>
      {!connection && <Field label="Name" hint={LABEL_HINT}>{(p) => <Input {...p} maxLength={60} value={label} onChange={(e) => setLabel(e.target.value)} />}</Field>}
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
      <Button type="submit" className="justify-self-end" loading={start.isPending}>Continue to {provider.name}</Button>
    </form>
  )
}

const imapSchema = z.object({
  label: text(60), host: z.string().trim().regex(/^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/, 'Enter a server name, such as imap.gmail.com.'),
  port: z.string().regex(/^\d{1,5}$/, 'Enter a port number.'), username: requiredText(254), password: z.string().min(1, 'This field is required.'),
})

export function ImapForm({ close }: { close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: imapSchema, defaults: { label: '', host: '', port: '993', username: '', password: '' },
    save: (v) => call(api.POST('/api/v1/integrations/imap/connect/', { body: { ...v, port: Number(v.port) } })), success: 'Email connected', onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-[1fr_6rem]">
      <Field label="IMAP server" error={fail('host')}>{(p) => <Input {...p} autoFocus placeholder="imap.example.com" {...form.register('host')} />}</Field>
      <Field label="Port" error={fail('port')}>{(p) => <Input {...p} inputMode="numeric" {...form.register('port')} />}</Field>
      <Field label="Username" error={fail('username')} className="sm:col-span-2">{(p) => <Input {...p} autoComplete="off" {...form.register('username')} />}</Field>
      <Field label="App password" hint="Create one in your mail account. It is stored encrypted, and only message headers are read." error={fail('password')} className="sm:col-span-2">{(p) => <Input {...p} type="password" autoComplete="new-password" {...form.register('password')} />}</Field>
      <Field label="Name" hint={LABEL_HINT} error={fail('label')} className="sm:col-span-2">{(p) => <Input {...p} {...form.register('label')} />}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} label="Connect" onCancel={close} /></div>
    </form>
  )
}

const tokenSchema = z.object({ token: requiredText(2000), label: text(60) })

export function TokenForm({ provider, close }: { provider: Provider; close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: tokenSchema, defaults: { token: '', label: '' },
    save: (body) => call(api.POST('/api/v1/integrations/{provider}/connect/', { params: { path: { provider: provider.key } }, body })), success: `${provider.name} connected`, onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4">
      <p className="text-sm text-muted-foreground">{provider.setup_hint} <a href={provider.setup_url ?? undefined} target="_blank" rel="noreferrer" className="text-accent hover:underline">Open {provider.name}</a></p>
      <Field label="Token" error={fail('token')}>{(p) => <Input {...p} autoFocus type="password" autoComplete="off" {...form.register('token')} />}</Field>
      <Field label="Name" hint={LABEL_HINT} error={fail('label')}>{(p) => <Input {...p} {...form.register('label')} />}</Field>
      <FormFooter saving={saving} error={rootError} label="Connect" onCancel={close} />
    </form>
  )
}

function CopyField({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false)
  const copy = () => navigator.clipboard?.writeText(value).then(() => setCopied(true))
  return (
    <Field label={label}>
      {(p) => <div className="flex gap-2"><Input {...p} readOnly value={value} className="font-mono" onFocus={(e) => e.target.select()} /><Button variant="outline" size="icon" aria-label={`Copy ${label.toLowerCase()}`} onClick={copy}>{copied ? <Check /> : <Copy />}</Button></div>}
    </Field>
  )
}

/** The new key with everything needed to use it. The server cannot show it a second time. */
export function KeyDetails({ provider, value, close }: { provider: string; value: string; close: () => void }) {
  const url = `${window.location.origin}/api/v1/integrations/incoming/`
  return (
    <div className="grid grid-cols-1 gap-4">
      <p className="text-sm">Copy the key now. It is not shown again.</p>
      <CopyField label="Key" value={value} />
      {provider === 'webhook' ? (
        <>
          <CopyField label="Address" value={url} />
          <div className="text-sm">
            <p className="mb-1.5 font-medium">Try it</p>
            <pre className="overflow-x-auto rounded-lg bg-muted p-3 text-xs">{`curl ${url} \\\n  -H "Authorization: Bearer ${value}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"title": "Gym", "duration_seconds": 3600}'`}</pre>
            <p className="mt-2 text-muted-foreground">Only title is required. Also possible: description, type, occurred_at, project, category, tags, url and id. In iPhone Shortcuts use “Get Contents of URL” with method POST, the Authorization header and a JSON body.</p>
          </div>
        </>
      ) : <CopyField label="Server address" value={window.location.origin} />}
      <Button className="justify-self-end" onClick={close}>Done</Button>
    </div>
  )
}

export function KeyForm({ provider, close }: { provider: Provider; close: () => void }) {
  const [key, setKey] = useState('')
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: z.object({ label: requiredText(60) }), defaults: { label: '' },
    save: (body) => call(api.POST('/api/v1/integrations/{provider}/keys/', { params: { path: { provider: provider.key } }, body })), onSaved: (created) => setKey(created.key),
  })
  if (key) return <KeyDetails provider={provider.key} value={key} close={close} />
  return (
    <form onSubmit={submit} noValidate className="grid gap-4">
      <Field label="Name" hint={provider.key === 'webhook' ? 'What will use the key, such as iPhone or Backup script.' : 'Which browser it is for, such as Work laptop.'} error={fail('label')}>{(p) => <Input {...p} autoFocus {...form.register('label')} />}</Field>
      <FormFooter saving={saving} error={rootError} label="Create key" onCancel={close} />
    </form>
  )
}

export function RenameForm({ connection, close }: { connection: Connection; close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: z.object({ label: text(60) }), defaults: { label: connection.label },
    save: (body) => call(api.PATCH('/api/v1/integrations/connections/{id}/', { params: { path: { id: connection.id } }, body })), success: 'Name saved', onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4">
      <Field label="Name" hint={`Leave it empty to show ${connection.account_name}.`} error={fail('label')}>{(p) => <Input {...p} autoFocus {...form.register('label')} />}</Field>
      <FormFooter saving={saving} error={rootError} onCancel={close} />
    </form>
  )
}

export function TaskListsForm({ connection, close }: { connection: Connection; close: () => void }) {
  const path = { path: { id: connection.id } }
  const lists = useQuery({ queryKey: ['task-lists', connection.id], staleTime: 0, gcTime: 0, queryFn: () => call(api.GET('/api/v1/integrations/connections/{id}/task-lists/', { params: path })) })
  const [changed, setChanged] = useState<Record<string, boolean>>({})
  const save = useAction((ids: string[]) => call(api.PATCH('/api/v1/integrations/connections/{id}/task-lists/', { params: path, body: { ids } })), { success: 'Saved. The tasks arrive in a moment.', onSuccess: close })
  return (
    <Loaded query={lists}>
      {(rows) => rows.length === 0 ? <Empty title="No task databases found">Only databases with a status or a checkbox can hold tasks. With an internal connection, add it to the database in Notion first.</Empty> : (
        <div className="grid gap-4">
          <ul className="grid gap-3">
            {rows.map((l) => <li key={l.id}><label className="flex items-center gap-3 text-sm font-medium"><Checkbox checked={changed[l.id] ?? l.selected} onCheckedChange={(on) => setChanged({ ...changed, [l.id]: on === true })} />{l.name}</label></li>)}
          </ul>
          <div className="flex justify-end gap-2"><Button variant="outline" onClick={close}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate(rows.filter((l) => changed[l.id] ?? l.selected).map((l) => l.id))}>Save</Button></div>
        </div>
      )}
    </Loaded>
  )
}

export function DisconnectForm({ connection, close }: { connection: Connection; close: () => void }) {
  const gone = connection.status === 'disconnected'
  const [deleteData, setDeleteData] = useState(gone)
  const disconnect = useAction(() => call(api.DELETE('/api/v1/integrations/connections/{id}/', { params: { path: { id: connection.id }, query: { delete_data: deleteData } } })), { success: gone ? `${connection.name} deleted` : `${connection.name} disconnected`, onSuccess: close })
  return (
    <div className="grid gap-4">
      {gone ? <p className="text-sm">Everything it collected is deleted. This cannot be undone. What another account also reported stays.</p> : (
        <label className="flex items-start gap-3 text-sm"><Checkbox className="mt-0.5" checked={deleteData} onCheckedChange={(v) => setDeleteData(v === true)} /><span><b className="block font-medium">Also delete everything it collected</b><span className="text-muted-foreground">This cannot be undone. If you leave it off, your history stays, and connecting the account again continues it.</span></span></label>
      )}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={close}>Cancel</Button><Button variant="destructive" loading={disconnect.isPending} onClick={() => disconnect.mutate()}>{gone ? 'Delete history' : 'Disconnect'}</Button></div>
    </div>
  )
}
