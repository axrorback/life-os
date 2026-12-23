import { useQuery } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Empty, Loaded, Page, Pager, Panel } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Field, Input, Select, Switch } from '@/components/ui/form'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { AccountSelect } from '@/features/accounts'
import { ProjectSelect } from '@/features/projects'
import { type Priority, PriorityOptions, TaskDialog, TaskList } from '@/features/tasks'
import { WeekdayPicker, describeWeekdays } from '@/features/weekdays'
import { useAction } from '@/lib/actions'
import { clock, formatDay } from '@/lib/dates'
import { orNull, requiredText, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'

const BUCKETS = { today: 'Today', overdue: 'Overdue', upcoming: 'Upcoming', someday: 'No date', done: 'Completed' }
type Bucket = keyof typeof BUCKETS

const EMPTY: Record<Bucket, [string, string]> = {
  today: ['Nothing is due today', 'Add a task with today’s date, or plan your day on the Planning page.'],
  overdue: ['Nothing is overdue', 'Tasks that pass their due date appear here.'],
  upcoming: ['No upcoming tasks', 'Tasks due after today appear here.'],
  someday: ['No tasks without a date', 'Use these for ideas you have not scheduled yet.'],
  done: ['No completed tasks yet', 'Finished tasks stay here as history.'],
}

function Bucketed({ bucket }: { bucket: Bucket }) {
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [project, setProject] = useState('')
  const [account, setAccount] = useState('')
  const query = {
    page, ...(bucket === 'done' ? { status: ['done' as const], ordering: '-completed_at' } : { bucket }),
    ...(search && { search }), ...(project && { project }), ...(account && { account }),
  }
  const tasks = useQuery({ queryKey: ['tasks', query], queryFn: () => call(api.GET('/api/v1/tasks/', { params: { query } })), placeholderData: (previous) => previous })
  const filtered = Boolean(search || project || account)
  return (
    <Panel>
      <div className="mb-2 grid gap-2 sm:grid-cols-[1fr_14rem] lg:grid-flow-col lg:auto-cols-[14rem] lg:grid-cols-[1fr]">
        <Input type="search" aria-label="Search tasks" placeholder="Search tasks" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1) }} />
        <ProjectSelect aria-label="Project" emptyLabel="All projects" value={project} onChange={(e) => { setProject(e.target.value); setPage(1) }} />
        <AccountSelect emptyLabel="Imported and own" value={account} onChange={(e) => { setAccount(e.target.value); setPage(1) }} />
      </div>
      <Loaded query={tasks}>
        {(data) => data.count === 0 ? (
          filtered ? <Empty title="No tasks match">Change the search or the filters.</Empty> : <Empty title={EMPTY[bucket][0]}>{EMPTY[bucket][1]}</Empty>
        ) : <><TaskList tasks={data.results} /><Pager page={page} count={data.count} onChange={setPage} /></>}
      </Loaded>
    </Panel>
  )
}

type Recurring = Schema<'RecurringTask'>

const recurringSchema = z
  .object({
    title: requiredText(200), project: z.string(), priority: z.string(), frequency: z.enum(['daily', 'weekly', 'monthly']),
    weekdays: z.array(z.number()), day_of_month: z.string(), due_time: z.string(), start_date: z.string().min(1, 'Choose a start date.'), end_date: z.string(),
  })
  .refine((v) => v.frequency !== 'weekly' || v.weekdays.length > 0, { path: ['weekdays'], message: 'Choose at least one weekday.' })
  .refine((v) => v.frequency !== 'monthly' || /^([1-9]|[12]\d|3[01])$/.test(v.day_of_month), { path: ['day_of_month'], message: 'Enter a day from 1 to 31.' })

function RecurringForm({ close }: { close: () => void }) {
  const { today } = useUser()
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: recurringSchema,
    defaults: { title: '', project: '', priority: '2', frequency: 'daily', weekdays: [], day_of_month: '1', due_time: '', start_date: today, end_date: '' },
    save: (v) => call(api.POST('/api/v1/tasks/recurring/', { body: {
      ...v, project: orNull(v.project), priority: Number(v.priority) as Priority, due_time: orNull(v.due_time), end_date: orNull(v.end_date),
      day_of_month: v.frequency === 'monthly' ? Number(v.day_of_month) : null, weekdays: v.frequency === 'weekly' ? v.weekdays : [],
    } })),
    success: 'Recurring task added',
    onSaved: close,
  })
  const frequency = form.watch('frequency')
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Title" error={fail('title')} className="sm:col-span-2">{(p) => <Input {...p} autoFocus {...form.register('title')} />}</Field>
      <Field label="Repeats">{(p) => <Select {...p} {...form.register('frequency')}><option value="daily">Every day</option><option value="weekly">On chosen weekdays</option><option value="monthly">Every month</option></Select>}</Field>
      <Field label="Time" error={fail('due_time')}>{(p) => <Input {...p} type="time" {...form.register('due_time')} />}</Field>
      {frequency === 'weekly' && <WeekdayPicker className="sm:col-span-2" error={fail('weekdays')} value={form.watch('weekdays')} onChange={(days) => form.setValue('weekdays', days, { shouldValidate: true })} />}
      {frequency === 'monthly' && <Field label="Day of the month" hint="31 means the last day in shorter months." error={fail('day_of_month')} className="sm:col-span-2">{(p) => <Input {...p} inputMode="numeric" {...form.register('day_of_month')} />}</Field>}
      <Field label="Starts" error={fail('start_date')}>{(p) => <Input {...p} type="date" {...form.register('start_date')} />}</Field>
      <Field label="Ends" hint="Leave empty to repeat without an end." error={fail('end_date')}>{(p) => <Input {...p} type="date" {...form.register('end_date')} />}</Field>
      <Field label="Priority">{(p) => <Select {...p} {...form.register('priority')}><PriorityOptions /></Select>}</Field>
      <Field label="Project">{(p) => <ProjectSelect {...p} {...form.register('project')} />}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

function RecurringTasks() {
  const [adding, setAdding] = useState(false)
  const rules = useQuery({ queryKey: ['tasks', 'recurring'], queryFn: () => call(api.GET('/api/v1/tasks/recurring/', { params: { query: { page_size: 200 } } })) })
  const toggle = useAction((rule: Recurring) => call(api.PATCH('/api/v1/tasks/recurring/{id}/', { params: { path: { id: rule.id } }, body: { is_active: !rule.is_active } })))
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/tasks/recurring/{id}/', { params: { path: { id } } })), { success: 'Recurring task deleted' })
  const describe = (rule: Recurring) => {
    const when = rule.frequency === 'daily' ? 'Every day' : rule.frequency === 'weekly' ? describeWeekdays(rule.weekdays) : `Monthly on day ${rule.day_of_month}`
    return [when, clock(rule.due_time) && `at ${clock(rule.due_time)}`, rule.end_date && `until ${formatDay(rule.end_date)}`].filter(Boolean).join(' ')
  }
  return (
    <Panel actions={<Button size="sm" variant="outline" onClick={() => setAdding(true)}><Plus />Recurring task</Button>} title="Rules" note="Each rule creates its task on every matching day">
      <Loaded query={rules}>
        {(data) => data.results.length === 0 ? <Empty title="No recurring tasks">Add one for things that repeat, such as a weekly review or paying rent.</Empty> : (
          <ul className="divide-y">
            {data.results.map((rule) => (
              <li key={rule.id} className="flex items-center gap-3 py-2.5">
                <div className="min-w-0 flex-1"><p className="truncate">{rule.title}</p><p className="text-sm text-muted-foreground">{describe(rule)}</p></div>
                <Switch checked={rule.is_active} onCheckedChange={() => toggle.mutate(rule)} aria-label={`${rule.title}, active`} />
                <Confirm title="Delete this rule?" description="Tasks it already created stay." confirmLabel="Delete rule" onConfirm={() => remove.mutate(rule.id)}
                  trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${rule.title}`}><Trash2 /></Button>} />
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      <Dialog open={adding} onOpenChange={setAdding} title="New recurring task"><RecurringForm close={() => setAdding(false)} /></Dialog>
    </Panel>
  )
}

export function TasksPage() {
  const { today } = useUser()
  const [adding, setAdding] = useState(false)
  return (
    <Page title="Tasks" actions={<Button onClick={() => setAdding(true)}><Plus />Task</Button>}>
      <Tabs defaultValue="today">
        <TabsList>
          {Object.entries(BUCKETS).map(([key, label]) => <TabsTrigger key={key} value={key}>{label}</TabsTrigger>)}
          <TabsTrigger value="recurring">Recurring</TabsTrigger>
        </TabsList>
        {(Object.keys(BUCKETS) as Bucket[]).map((key) => <TabsContent key={key} value={key}><Bucketed bucket={key} /></TabsContent>)}
        <TabsContent value="recurring"><RecurringTasks /></TabsContent>
      </Tabs>
      <TaskDialog open={adding} onOpenChange={setAdding} defaults={{ due_date: today }} />
    </Page>
  )
}
