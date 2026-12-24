import { useQuery } from '@tanstack/react-query'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { RangePicker, useRange } from '@/components/date-range'
import { FormFooter } from '@/components/form-footer'
import { Badge, Empty, Loaded, Page, Pager, Panel } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Field, Input, Select, Textarea } from '@/components/ui/form'
import { AccountSelect } from '@/features/accounts'
import { ProjectSelect } from '@/features/projects'
import { useAction } from '@/lib/actions'
import { formatDay, formatDuration, localDay, localTime, zonedToIso } from '@/lib/dates'
import { orNull, requiredText, splitTags, text, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'

type Activity = Schema<'Activity'>

export const SOURCES: Record<Activity['source'], string> = {
  manual: 'Web app', telegram: 'Telegram bot', github: 'GitHub', google_calendar: 'Google Calendar', gmail: 'Gmail', email: 'Email',
  google_search: 'Google Search', browser: 'Browser history', browser_extension: 'Browser extension', wakatime: 'WakaTime', notion: 'Notion', webhook: 'Webhook', task: 'Tasks', habit: 'Habits', project: 'Projects',
}
const MANUAL_TYPES = { general: 'General', work: 'Work', study: 'Study', meeting: 'Meeting', note: 'Note' }

const schema = z.object({
  title: requiredText(300), description: text(5000), type: z.string(), occurred_at: z.string().min(1, 'Choose when it happened.'),
  minutes: z.string().regex(/^$|^[1-9]\d{0,3}$/, 'Enter whole minutes.'), project: z.string(), category: text(60), tags: z.string(),
})

function ActivityForm({ activity, close }: { activity?: Activity; close: () => void }) {
  const { timezone } = useUser()
  const synced = activity?.is_automatic ?? false
  const when = activity ? new Date(activity.occurred_at) : new Date()
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema,
    defaults: {
      title: activity?.title ?? '', description: activity?.description ?? '', type: activity?.type ?? 'general',
      occurred_at: `${localDay(timezone, when)}T${localTime(timezone, when)}`,
      minutes: activity?.duration_seconds ? String(Math.round(activity.duration_seconds / 60)) : '',
      project: activity?.project ?? '', category: activity?.category ?? '', tags: activity?.tags.join(', ') ?? '',
    },
    save: (v) => {
      const labels = { project: orNull(v.project), category: v.category, tags: splitTags(v.tags) }
      const body = {
        ...labels, title: v.title, description: v.description, type: v.type as Activity['type'],
        occurred_at: zonedToIso(v.occurred_at, timezone), duration_seconds: v.minutes ? Number(v.minutes) * 60 : null,
      }
      return activity
        ? call(api.PATCH('/api/v1/activity/{id}/', { params: { path: { id: activity.id } }, body: synced ? labels : body }))
        : call(api.POST('/api/v1/activity/', { body }))
    },
    success: activity ? 'Activity saved' : 'Activity added',
    onSaved: close,
  })
  const types = activity && !(activity.type in MANUAL_TYPES) ? { ...MANUAL_TYPES, [activity.type]: activity.type } : MANUAL_TYPES
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      {synced ? <p className="text-sm text-muted-foreground sm:col-span-2">{activity?.title}. Collected from {SOURCES[activity!.source]}, so only its labels can be changed.</p> : (
        <>
          <Field label="What did you do?" error={fail('title')} className="sm:col-span-2">{(p) => <Input {...p} autoFocus {...form.register('title')} />}</Field>
          <Field label="Details" error={fail('description')} className="sm:col-span-2">{(p) => <Textarea {...p} {...form.register('description')} />}</Field>
          <Field label="When" error={fail('occurred_at')}>{(p) => <Input {...p} type="datetime-local" {...form.register('occurred_at')} />}</Field>
          <Field label="Minutes spent" hint="Only if you measured it." error={fail('minutes')}>{(p) => <Input {...p} inputMode="numeric" {...form.register('minutes')} />}</Field>
          <Field label="Type">{(p) => <Select {...p} {...form.register('type')}>{Object.entries(types).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Field>
        </>
      )}
      <Field label="Project">{(p) => <ProjectSelect {...p} {...form.register('project')} />}</Field>
      <Field label="Category" error={fail('category')}>{(p) => <Input {...p} {...form.register('category')} />}</Field>
      <Field label="Tags" hint="Separate with commas." error={fail('tags')}>{(p) => <Input {...p} {...form.register('tags')} />}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

export function ActivityPage() {
  const { timezone } = useUser()
  const picker = useRange('week')
  const [filters, setFilters] = useState({ source: '', account: '', project: '', category: '', origin: '', search: '' })
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<Activity | 'new'>()
  const change = (name: keyof typeof filters) => (event: { target: { value: string } }) => { setFilters({ ...filters, [name]: event.target.value }); setPage(1) }
  const query = {
    ...picker.range, page, page_size: 50,
    ...(filters.source && { source: [filters.source as Activity['source']] }), ...(filters.account && { account: filters.account }), ...(filters.project && { project: filters.project }),
    ...(filters.category && { category: filters.category }), ...(filters.origin && { is_automatic: filters.origin === 'automatic' }), ...(filters.search && { search: filters.search }),
  }
  const list = useQuery({ queryKey: ['activity', query], queryFn: () => call(api.GET('/api/v1/activity/', { params: { query } })), placeholderData: (previous) => previous })
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/activity/{id}/', { params: { path: { id } } })), { success: 'Activity deleted' })
  const grouped = Object.entries(Object.groupBy(list.data?.results ?? [], (a) => localDay(timezone, new Date(a.occurred_at)))) as [string, Activity[]][]
  const url = (a: Activity) => { const value = (a.metadata as { url?: unknown } | null)?.url; return typeof value === 'string' && value.startsWith('https://') ? value : null }
  return (
    <Page title="Activity" description="Everything you did, in one timeline." actions={<Button onClick={() => setEditing('new')}><Plus />Activity</Button>}>
      <Panel>
        <div className="grid gap-3 border-b pb-4">
          <RangePicker state={{ ...picker, setRange: (range) => { picker.setRange(range); setPage(1) } }} />
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-6">
            <Input type="search" aria-label="Search" placeholder="Search" value={filters.search} onChange={change('search')} className="col-span-2 lg:col-span-1" />
            <Select aria-label="Source" value={filters.source} onChange={change('source')}><option value="">All sources</option>{Object.entries(SOURCES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
            <AccountSelect value={filters.account} onChange={change('account')} />
            <ProjectSelect aria-label="Project" emptyLabel="All projects" value={filters.project} onChange={change('project')} />
            <Select aria-label="Origin" value={filters.origin} onChange={change('origin')}><option value="">Any origin</option><option value="automatic">Collected</option><option value="manual">Entered</option></Select>
            <Input aria-label="Category" placeholder="Category" value={filters.category} onChange={change('category')} />
          </div>
        </div>
        <Loaded query={list}>
          {(data) => data.count === 0 ? (
            <Empty title="Nothing in this period">Add an activity, connect an account under Integrations, or choose another period.</Empty>
          ) : (
            <>
              {grouped.map(([day, items]) => (
                <section key={day} className="pt-4">
                  <h2 className="text-sm font-semibold">{formatDay(day, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</h2>
                  <ul className="divide-y">
                    {items.map((a) => (
                      <li key={a.id} className="grid grid-cols-[3rem_1fr_auto] items-start gap-x-3 py-2.5">
                        <time className="pt-px text-sm text-muted-foreground tabular-nums">{localTime(timezone, a.occurred_at)}</time>
                        <div className="min-w-0">
                          <p className="break-words">{url(a) ? <a href={url(a)!} target="_blank" rel="noreferrer" className="hover:underline">{a.title}</a> : a.title}</p>
                          {a.description && <p className="line-clamp-2 text-sm break-words text-muted-foreground">{a.description}</p>}
                          <p className="mt-1 flex flex-wrap items-center gap-1.5 text-sm text-muted-foreground">
                            <Badge tone={a.is_automatic ? 'neutral' : 'info'}>{SOURCES[a.source]}</Badge>
                            {a.accounts.map((account) => <span key={account.id}>{account.name}</span>)}
                            {a.project_name && <span>{a.project_name}</span>}
                            {a.category && <span>{a.category}</span>}
                            {a.duration_seconds && <span>{formatDuration(a.duration_seconds)}</span>}
                            {a.tags.map((tag) => <span key={tag}>#{tag}</span>)}
                          </p>
                        </div>
                        <div className="flex">
                          <Button variant="ghost" size="icon-sm" aria-label={`Edit ${a.title}`} onClick={() => setEditing(a)}><Pencil /></Button>
                          {!a.is_automatic && a.source !== 'task' && a.source !== 'habit' && (
                            <Confirm title="Delete this activity?" description={`“${a.title}” will be removed from your history.`} confirmLabel="Delete activity" onConfirm={() => remove.mutate(a.id)}
                              trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${a.title}`}><Trash2 /></Button>} />
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
              <Pager page={page} count={data.count} pageSize={50} onChange={setPage} />
            </>
          )}
        </Loaded>
      </Panel>
      <Dialog open={editing !== undefined} onOpenChange={() => setEditing(undefined)} title={editing === 'new' ? 'New activity' : 'Edit activity'}>
        {editing && <ActivityForm activity={editing === 'new' ? undefined : editing} close={() => setEditing(undefined)} />}
      </Dialog>
    </Page>
  )
}
