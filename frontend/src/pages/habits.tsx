import { useQuery } from '@tanstack/react-query'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { CalendarHeatmap } from '@/components/charts'
import { RangePicker, useRange } from '@/components/date-range'
import { FormFooter } from '@/components/form-footer'
import { Badge, Empty, Loaded, Meter, Page, Panel, Stat, Stats, rate } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Field, Input, Select, Switch, Textarea } from '@/components/ui/form'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { HabitChecklist, amount } from '@/features/habits'
import { WeekdayPicker, describeWeekdays } from '@/features/weekdays'
import { useAction } from '@/lib/actions'
import { clock, formatDay } from '@/lib/dates'
import { orNull, requiredText, text, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'
import { plural } from '@/lib/utils'

type Habit = Schema<'HabitWithStats'>
type Goal = Schema<'Goal'>
const positive = z.string().regex(/^\d+([.,]\d{1,2})?$/, 'Enter a number.').refine((v) => Number(v.replace(',', '.')) > 0, 'Must be more than 0.')
const decimal = (value: string) => value.replace(',', '.')

const habitSchema = z
  .object({
    name: requiredText(100), description: text(2000), category: text(60), tracking: z.enum(['boolean', 'numeric', 'duration', 'custom']),
    unit: text(20), target: positive, frequency: z.enum(['daily', 'weekdays', 'weekly']), weekdays: z.array(z.number()), times_per_week: z.string(),
    reminder_time: z.string(), start_date: z.string().min(1, 'Choose a start date.'), is_active: z.boolean(),
  })
  .refine((v) => v.frequency !== 'weekdays' || v.weekdays.length > 0, { path: ['weekdays'], message: 'Choose at least one weekday.' })
  .refine((v) => !['numeric', 'custom'].includes(v.tracking) || v.unit, { path: ['unit'], message: 'Enter a unit, such as pages.' })

function HabitForm({ habit, close }: { habit?: Habit; close: () => void }) {
  const { today } = useUser()
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: habitSchema,
    defaults: {
      name: habit?.name ?? '', description: habit?.description ?? '', category: habit?.category ?? '', tracking: habit?.tracking ?? 'boolean', unit: habit?.unit ?? '',
      target: habit ? amount(habit.target) : '1', frequency: habit?.frequency ?? 'daily', weekdays: habit?.weekdays ?? [], times_per_week: String(habit?.times_per_week ?? 3),
      reminder_time: clock(habit?.reminder_time), start_date: habit?.start_date ?? today, is_active: habit?.is_active ?? true,
    },
    save: (v) => {
      const body = { ...v, target: decimal(v.target), reminder_time: orNull(v.reminder_time), times_per_week: v.frequency === 'weekly' ? Number(v.times_per_week) : null }
      return habit ? call(api.PATCH('/api/v1/habits/{id}/', { params: { path: { id: habit.id } }, body })) : call(api.POST('/api/v1/habits/', { body }))
    },
    success: habit ? 'Habit saved' : 'Habit added',
    onSaved: close,
  })
  const [tracking, frequency] = form.watch(['tracking', 'frequency'])
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Name" error={fail('name')} className="sm:col-span-2">{(p) => <Input {...p} autoFocus placeholder="Read books" {...form.register('name')} />}</Field>
      <Field label="Track as">{(p) => <Select {...p} {...form.register('tracking')}><option value="boolean">Done or not done</option><option value="numeric">Quantity</option><option value="duration">Minutes</option><option value="custom">Custom unit</option></Select>}</Field>
      {tracking !== 'boolean' && <Field label={tracking === 'duration' ? 'Target minutes' : 'Target'} error={fail('target')}>{(p) => <Input {...p} inputMode="decimal" {...form.register('target')} />}</Field>}
      {(tracking === 'numeric' || tracking === 'custom') && <Field label="Unit" error={fail('unit')}>{(p) => <Input {...p} placeholder="pages, glasses, km" {...form.register('unit')} />}</Field>}
      <Field label="How often">{(p) => <Select {...p} {...form.register('frequency')}><option value="daily">Every day</option><option value="weekdays">On chosen weekdays</option><option value="weekly">Some times per week</option></Select>}</Field>
      {frequency === 'weekly' && <Field label="Times per week">{(p) => <Select {...p} {...form.register('times_per_week')}>{[1, 2, 3, 4, 5, 6, 7].map((n) => <option key={n}>{n}</option>)}</Select>}</Field>}
      {frequency === 'weekdays' && <WeekdayPicker className="sm:col-span-2" error={fail('weekdays')} value={form.watch('weekdays')} onChange={(d) => form.setValue('weekdays', d, { shouldValidate: true })} />}
      <Field label="Reminder" hint="Sent through Telegram." error={fail('reminder_time')}>{(p) => <Input {...p} type="time" {...form.register('reminder_time')} />}</Field>
      <Field label="Start date" error={fail('start_date')}>{(p) => <Input {...p} type="date" {...form.register('start_date')} />}</Field>
      <Field label="Category" error={fail('category')} className="sm:col-span-2">{(p) => <Input {...p} placeholder="Health, learning" {...form.register('category')} />}</Field>
      <Field label="Description" error={fail('description')} className="sm:col-span-2">{(p) => <Textarea {...p} {...form.register('description')} />}</Field>
      {habit && <label className="flex items-center gap-3 text-sm font-medium sm:col-span-2"><Switch checked={form.watch('is_active')} onCheckedChange={(v) => form.setValue('is_active', v)} />Active</label>}
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

const frequencyText = (h: Habit) => (h.frequency === 'daily' ? 'Every day' : h.frequency === 'weekdays' ? describeWeekdays(h.weekdays) : `${h.times_per_week} times a week`)

function HabitDetail({ habit }: { habit: Habit }) {
  const picker = useRange('year')
  const { today } = useUser()
  const range = { start: picker.range.start, end: picker.range.end > today ? today : picker.range.end }
  const entries = useQuery({
    queryKey: ['habits', habit.id, 'entries', range], enabled: range.start <= range.end,
    queryFn: () => call(api.GET('/api/v1/habits/{id}/entries/', { params: { path: { id: habit.id }, query: range } })),
  })
  const { stats } = habit
  const level = (value: string, done: boolean) => (done ? 4 : Math.max(1, Math.min(3, Math.ceil((3 * Number(value)) / Number(habit.target)))))
  return (
    <div className="grid gap-5">
      {habit.description && <p className="max-w-prose text-sm whitespace-pre-line">{habit.description}</p>}
      <Stats>
        <Stat label="Current streak" value={plural(stats.streak.current, stats.streak_unit)} />
        <Stat label="Longest streak" value={plural(stats.streak.longest, stats.streak_unit)} />
        <Stat label="This week" value={rate(stats.week.rate)} note={`${stats.week.done} of ${stats.week.expected}`} />
        <Stat label="This month" value={rate(stats.month.rate)} note={`${stats.month.done} of ${stats.month.expected}`} />
        <Stat label="All time" value={rate(stats.overall.rate)} note={`${stats.overall.done} of ${stats.overall.expected}`} />
      </Stats>
      <div className="grid gap-3">
        <RangePicker state={picker} units={['month', 'year']} />
        <Loaded query={entries}>
          {(rows) => <CalendarHeatmap {...range} cells={new Map(rows.map((e) => [e.date, { level: level(e.value, e.is_completed), value: Number(e.value) }]))}
            describe={(v) => (habit.tracking === 'boolean' ? (v ? 'Done' : 'Not done') : `${v} ${habit.unit}`)} />}
        </Loaded>
      </div>
    </div>
  )
}

function HabitCard({ habit, onEdit }: { habit: Habit; onEdit: () => void }) {
  const [open, setOpen] = useState(false)
  const remove = useAction(() => call(api.DELETE('/api/v1/habits/{id}/', { params: { path: { id: habit.id } } })), { success: 'Habit deleted' })
  return (
    <li className="py-3.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-56">
          <p className="flex flex-wrap items-center gap-2 font-medium">{habit.name}{habit.category && <Badge>{habit.category}</Badge>}{!habit.is_active && <Badge tone="warning">Paused</Badge>}</p>
          <p className="text-sm text-muted-foreground">
            {frequencyText(habit)}{habit.tracking !== 'boolean' && `, ${amount(habit.target)} ${habit.unit}`}{habit.reminder_time && `, reminder at ${clock(habit.reminder_time)}`}
          </p>
        </div>
        <p className="text-sm tabular-nums">Streak: <b className="font-semibold">{plural(habit.stats.streak.current, habit.stats.streak_unit)}</b></p>
        <div className="flex">
          <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide history' : 'History'}</Button>
          <Button variant="ghost" size="icon-sm" aria-label={`Edit ${habit.name}`} onClick={onEdit}><Pencil /></Button>
          <Confirm title={`Delete ${habit.name}?`} description="Its whole history and streak are deleted too. To keep them, pause the habit instead." confirmLabel="Delete habit" onConfirm={() => remove.mutate()}
            trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${habit.name}`}><Trash2 /></Button>} />
        </div>
      </div>
      {open && <div className="mt-4 border-t pt-4"><HabitDetail habit={habit} /></div>}
    </li>
  )
}

function Habits() {
  const { today } = useUser()
  const [day, setDay] = useState(today)
  const [editing, setEditing] = useState<Habit | 'new'>()
  const habits = useQuery({ queryKey: ['habits', 'all'], queryFn: () => call(api.GET('/api/v1/habits/', { params: { query: { page_size: 200 } } })) })
  return (
    <div className="grid gap-6">
      <Panel title="Checklist" actions={<Input type="date" aria-label="Day" className="w-auto" value={day} max={today} onChange={(e) => e.target.value && setDay(e.target.value)} />}><HabitChecklist day={day} /></Panel>
      <Panel title="All habits" note="Every habit keeps its own streak" actions={<Button size="sm" onClick={() => setEditing('new')}><Plus />Habit</Button>}>
        <Loaded query={habits}>
          {(data) => data.count ? <ul className="divide-y">{data.results.map((h) => <HabitCard key={h.id} habit={h} onEdit={() => setEditing(h)} />)}</ul>
            : <Empty title="No habits yet" action={<Button onClick={() => setEditing('new')}><Plus />Create a habit</Button>}>Start with one small thing, such as reading ten pages a day.</Empty>}
        </Loaded>
      </Panel>
      <Dialog open={editing !== undefined} onOpenChange={() => setEditing(undefined)} title={editing === 'new' ? 'New habit' : 'Edit habit'}>
        {editing && <HabitForm habit={editing === 'new' ? undefined : editing} close={() => setEditing(undefined)} />}
      </Dialog>
    </div>
  )
}

const goalSchema = z.object({
  title: requiredText(160), description: text(2000), category: text(60), unit: text(20), target: positive,
  current: z.string().regex(/^\d+([.,]\d{1,2})?$/, 'Enter a number.'), target_date: z.string(), dropped: z.boolean(),
})

function GoalForm({ goal, close }: { goal?: Goal; close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: goalSchema,
    defaults: {
      title: goal?.title ?? '', description: goal?.description ?? '', category: goal?.category ?? '', unit: goal?.unit ?? '', target: goal ? amount(goal.target) : '1',
      current: goal ? amount(goal.current) : '0', target_date: goal?.target_date ?? '', dropped: goal?.status === 'dropped',
    },
    save: ({ dropped, ...v }) => {
      const body = { ...v, target: decimal(v.target), current: decimal(v.current), target_date: orNull(v.target_date), status: dropped ? 'dropped' as const : 'active' as const }
      return goal ? call(api.PATCH('/api/v1/habits/goals/{id}/', { params: { path: { id: goal.id } }, body })) : call(api.POST('/api/v1/habits/goals/', { body }))
    },
    success: 'Goal saved',
    onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Goal" error={fail('title')} className="sm:col-span-2">{(p) => <Input {...p} autoFocus placeholder="Read 12 books" {...form.register('title')} />}</Field>
      <Field label="Current" error={fail('current')}>{(p) => <Input {...p} inputMode="decimal" {...form.register('current')} />}</Field>
      <Field label="Target" error={fail('target')}>{(p) => <Input {...p} inputMode="decimal" {...form.register('target')} />}</Field>
      <Field label="Unit" error={fail('unit')}>{(p) => <Input {...p} placeholder="books" {...form.register('unit')} />}</Field>
      <Field label="Target date">{(p) => <Input {...p} type="date" {...form.register('target_date')} />}</Field>
      <Field label="Category" error={fail('category')} className="sm:col-span-2">{(p) => <Input {...p} {...form.register('category')} />}</Field>
      <Field label="Description" error={fail('description')} className="sm:col-span-2">{(p) => <Textarea {...p} {...form.register('description')} />}</Field>
      {goal && <label className="flex items-center gap-3 text-sm font-medium sm:col-span-2"><Switch checked={form.watch('dropped')} onCheckedChange={(v) => form.setValue('dropped', v)} />I no longer pursue this</label>}
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

const GOAL_BADGE = { active: null, achieved: <Badge tone="good">Achieved</Badge>, dropped: <Badge>Dropped</Badge> }

function Goals() {
  const [editing, setEditing] = useState<Goal | 'new'>()
  const goals = useQuery({ queryKey: ['goals'], queryFn: () => call(api.GET('/api/v1/habits/goals/', { params: { query: { page_size: 200 } } })) })
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/habits/goals/{id}/', { params: { path: { id } } })), { success: 'Goal deleted' })
  return (
    <Panel title="Personal goals" actions={<Button size="sm" onClick={() => setEditing('new')}><Plus />Goal</Button>}>
      <Loaded query={goals}>
        {(data) => data.count === 0 ? <Empty title="No goals yet">A goal has a number to reach and, if you like, a date.</Empty> : (
          <ul className="divide-y">
            {data.results.map((g) => (
              <li key={g.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3.5">
                <div className="min-w-0 flex-1 basis-56">
                  <p className="flex flex-wrap items-center gap-2 font-medium">{g.title}{GOAL_BADGE[g.status]}</p>
                  <p className="text-sm text-muted-foreground">{amount(g.current)} of {amount(g.target)} {g.unit}{g.target_date && `, by ${formatDay(g.target_date)}`}</p>
                </div>
                <div className="w-32"><Meter value={g.progress} label={`${g.title} progress`} /></div>
                <div className="flex">
                  <Button variant="ghost" size="sm" onClick={() => setEditing(g)}>Update</Button>
                  <Confirm title="Delete this goal?" description={`“${g.title}” will be removed.`} confirmLabel="Delete goal" onConfirm={() => remove.mutate(g.id)}
                    trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${g.title}`}><Trash2 /></Button>} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      <Dialog open={editing !== undefined} onOpenChange={() => setEditing(undefined)} title={editing === 'new' ? 'New goal' : 'Update goal'}>
        {editing && <GoalForm goal={editing === 'new' ? undefined : editing} close={() => setEditing(undefined)} />}
      </Dialog>
    </Panel>
  )
}

export function HabitsPage() {
  return (
    <Page title="Habits and goals">
      <Tabs defaultValue="habits">
        <TabsList><TabsTrigger value="habits">Habits</TabsTrigger><TabsTrigger value="goals">Goals</TabsTrigger></TabsList>
        <TabsContent value="habits"><Habits /></TabsContent>
        <TabsContent value="goals"><Goals /></TabsContent>
      </Tabs>
    </Page>
  )
}
