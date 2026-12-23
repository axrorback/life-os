import { useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, CalendarArrowUp, ChevronLeft, ChevronRight, Pencil, Plus, Trash2 } from 'lucide-react'
import { type FormEvent, type ReactNode, useState } from 'react'
import { useSearchParams } from 'react-router'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Badge, Empty, Loaded, Meter, Page, Pager, Panel, rate } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Checkbox, Field, Input, Select, Switch, Textarea } from '@/components/ui/form'
import { type Priority, PriorityBadge, PriorityOptions } from '@/features/tasks'
import { useAction } from '@/lib/actions'
import { addDays, clock, formatDay, weekStart } from '@/lib/dates'
import { orNull, requiredText, text, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'
import { cn } from '@/lib/utils'

type Plan = Schema<'Plan'>
type Item = Schema<'PlanItem'>
type Section = Schema<'PlanSection'>

const times = (v: { start_time: string | null; end_time: string | null }) => (v.start_time ? `${clock(v.start_time)}${v.end_time ? `–${clock(v.end_time)}` : ''}` : '')
const timeOrder = (v: { start_time: string; end_time: string }) => !v.end_time || (v.start_time !== '' && v.end_time > v.start_time)
const orderError = { path: ['end_time'], message: 'The end must be after the start.' }

const itemSchema = z.object({ title: requiredText(200), start_time: z.string(), end_time: z.string(), priority: z.string(), section: z.string() }).refine(timeOrder, orderError)

function ItemForm({ item, plan, close }: { item: Item; plan: Plan; close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: itemSchema,
    defaults: { title: item.title, start_time: clock(item.start_time), end_time: clock(item.end_time), priority: String(item.priority), section: item.section ?? '' },
    save: (v) => call(api.PATCH('/api/v1/planning/items/{id}/', { params: { path: { id: item.id } }, body: { ...v, start_time: orNull(v.start_time), end_time: orNull(v.end_time), section: orNull(v.section), priority: Number(v.priority) as Priority } })),
    success: 'Item saved', onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Title" error={fail('title')} className="sm:col-span-2">{(p) => <Input {...p} autoFocus {...form.register('title')} />}</Field>
      <Field label="Start" error={fail('start_time')}>{(p) => <Input {...p} type="time" {...form.register('start_time')} />}</Field>
      <Field label="End" error={fail('end_time')}>{(p) => <Input {...p} type="time" {...form.register('end_time')} />}</Field>
      <Field label="Priority">{(p) => <Select {...p} {...form.register('priority')}><PriorityOptions /></Select>}</Field>
      <Field label="Section">{(p) => <Select {...p} {...form.register('section')}><option value="">None</option>{plan.sections.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}</Select>}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

function moved(ids: string[], index: number, step: 1 | -1) {
  const next = [...ids]
  ;[next[index], next[index + step]] = [next[index + step]!, next[index]!]
  return next
}

function MoveButtons({ index, count, label, onMove }: { index: number; count: number; label: string; onMove: (step: 1 | -1) => void }) {
  return (
    <>
      <Button variant="ghost" size="icon-sm" aria-label={`Move ${label} up`} disabled={index === 0} onClick={() => onMove(-1)}><ArrowUp /></Button>
      <Button variant="ghost" size="icon-sm" aria-label={`Move ${label} down`} disabled={index === count - 1} onClick={() => onMove(1)}><ArrowDown /></Button>
    </>
  )
}

function ItemRow({ item, index, plan, onEdit, onMove }: { item: Item; index: number; plan: Plan; onEdit: () => void; onMove: (step: 1 | -1) => void }) {
  const path = { path: { id: item.id } }
  const status = useAction((value: 'planned' | 'done' | 'missed') => call(api.POST('/api/v1/planning/items/{id}/status/', { params: path, body: { status: value } })))
  const postpone = useAction(() => call(api.POST('/api/v1/planning/items/{id}/move/', { params: path, body: {} })), { success: plan.kind === 'weekly' ? 'Moved to next week' : 'Moved to the next day' })
  const remove = useAction(() => call(api.DELETE('/api/v1/planning/items/{id}/', { params: path })))
  const section = plan.sections.find((s) => s.id === item.section)
  const settled = item.status !== 'planned'
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
      <Checkbox checked={item.status === 'done'} disabled={status.isPending || item.status === 'moved'} onCheckedChange={() => status.mutate(item.status === 'done' ? 'planned' : 'done')} aria-label={`${item.title}, done`} />
      <div className="min-w-0 flex-1 basis-40">
        <p className={cn('break-words', settled && 'text-muted-foreground', item.status === 'done' && 'line-through')}>{item.title}</p>
        <p className="flex flex-wrap gap-x-2 text-sm text-muted-foreground tabular-nums empty:hidden">{[times(item), section?.title, item.project_name].filter(Boolean).map((v) => <span key={v}>{v}</span>)}</p>
      </div>
      <PriorityBadge value={item.priority} />
      {item.status === 'moved' && <Badge>Moved</Badge>}
      {item.status === 'missed' && <Badge tone="warning">Not done</Badge>}
      <div className="flex">
        {item.status !== 'moved' && item.status !== 'done' && <Button variant="ghost" size="icon-sm" aria-label={`Move ${item.title} to the next ${plan.kind === 'weekly' ? 'week' : 'day'}`} title="Postpone" loading={postpone.isPending} onClick={() => postpone.mutate()}><CalendarArrowUp /></Button>}
        <MoveButtons index={index} count={plan.items.length} label={item.title} onMove={onMove} />
        <Button variant="ghost" size="icon-sm" aria-label={`Edit ${item.title}`} onClick={onEdit}><Pencil /></Button>
        <Confirm title="Remove from the plan?" description={item.task ? 'The task itself stays in your task list.' : `“${item.title}” will be removed.`} confirmLabel="Remove" onConfirm={() => remove.mutate()}
          trigger={<Button variant="ghost" size="icon-sm" aria-label={`Remove ${item.title}`}><Trash2 /></Button>} />
      </div>
    </li>
  )
}

function Items({ plan }: { plan: Plan }) {
  const [title, setTitle] = useState('')
  const [start, setStart] = useState('')
  const [task, setTask] = useState('')
  const [editing, setEditing] = useState<Item>()
  const open = useQuery({ queryKey: ['tasks', 'open'], queryFn: () => call(api.GET('/api/v1/tasks/', { params: { query: { status: ['todo', 'in_progress'], page_size: 100 } } })) })
  const add = useAction(() => call(api.POST('/api/v1/planning/items/', { body: task ? { plan: plan.id, task, start_time: orNull(start) } : { plan: plan.id, title: title.trim(), start_time: orNull(start) } })), { onSuccess: () => { setTitle(''); setStart(''); setTask('') } })
  const reorder = useAction((ids: string[]) => call(api.POST('/api/v1/planning/plans/{id}/reorder-items/', { params: { path: { id: plan.id } }, body: { ids } })))
  const submit = (e: FormEvent) => { e.preventDefault(); if (task || title.trim()) add.mutate() }
  const planned = new Set(plan.items.map((i) => i.task))
  const available = open.data?.results.filter((t) => !planned.has(t.id)) ?? []
  const { performance } = plan
  return (
    <Panel title="Plan" note={performance.planned ? `${performance.done} of ${performance.planned} done` : undefined} actions={performance.rate !== null && <div className="flex w-32 items-center gap-2 text-sm"><Meter value={performance.rate} label="Plan completion" />{rate(performance.rate)}</div>}>
      {plan.items.length === 0 ? <Empty title="Nothing planned yet">Write the first thing below, add one of your tasks, or use a template.</Empty> : (
        <ul className="divide-y">{plan.items.map((item, i) => <ItemRow key={item.id} item={item} index={i} plan={plan} onEdit={() => setEditing(item)} onMove={(step) => reorder.mutate(moved(plan.items.map((x) => x.id), i, step))} />)}</ul>
      )}
      <form onSubmit={submit} className="mt-3 flex flex-wrap gap-2 border-t pt-4">
        {!task && <Input aria-label="New item" placeholder="What do you want to do?" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} className="min-w-44 flex-1" />}
        {available.length > 0 && !title && (
          <Select aria-label="Add one of my tasks" value={task} onChange={(e) => setTask(e.target.value)} className={task ? 'min-w-44 flex-1' : 'w-auto max-w-44'}>
            <option value="">or pick a task</option>{available.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </Select>
        )}
        <Input aria-label="Start time" type="time" value={start} onChange={(e) => setStart(e.target.value)} className="w-auto" />
        <Button type="submit" loading={add.isPending} disabled={!task && !title.trim()}>{!add.isPending && <Plus />}Add</Button>
      </form>
      <Dialog open={editing !== undefined} onOpenChange={() => setEditing(undefined)} title="Edit item">{editing && <ItemForm item={editing} plan={plan} close={() => setEditing(undefined)} />}</Dialog>
    </Panel>
  )
}

const sectionSchema = z.object({ title: requiredText(80), content: text(5000), start_time: z.string(), end_time: z.string() }).refine(timeOrder, orderError)

function SectionForm({ section, plan, suggestion, close }: { section?: Section; plan: Plan; suggestion?: Schema<'SectionSuggestion'>; close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: sectionSchema,
    defaults: { title: section?.title ?? suggestion?.title ?? '', content: section?.content ?? '', start_time: clock(section?.start_time), end_time: clock(section?.end_time) },
    save: (v) => {
      const body = { ...v, start_time: orNull(v.start_time), end_time: orNull(v.end_time) }
      return section ? call(api.PATCH('/api/v1/planning/sections/{id}/', { params: { path: { id: section.id } }, body })) : call(api.POST('/api/v1/planning/sections/', { body: { ...body, plan: plan.id, key: suggestion?.key ?? '' } }))
    },
    onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Section" error={fail('title')} className="sm:col-span-2">{(p) => <Input {...p} {...form.register('title')} />}</Field>
      <Field label="Start" error={fail('start_time')}>{(p) => <Input {...p} type="time" {...form.register('start_time')} />}</Field>
      <Field label="End" error={fail('end_time')}>{(p) => <Input {...p} type="time" {...form.register('end_time')} />}</Field>
      <Field label="Details" error={fail('content')} className="sm:col-span-2">{(p) => <Textarea {...p} autoFocus {...form.register('content')} />}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

function Sections({ plan }: { plan: Plan }) {
  const [form, setForm] = useState<{ section?: Section; suggestion?: Schema<'SectionSuggestion'> }>()
  const suggestions = useQuery({ queryKey: ['planning', 'suggestions'], staleTime: Infinity, queryFn: () => call(api.GET('/api/v1/planning/plans/section-suggestions/')) })
  const reorder = useAction((ids: string[]) => call(api.POST('/api/v1/planning/plans/{id}/reorder-sections/', { params: { path: { id: plan.id } }, body: { ids } })))
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/planning/sections/{id}/', { params: { path: { id } } })))
  const unused = suggestions.data?.filter((s) => !plan.sections.some((x) => x.key === s.key)) ?? []
  return (
    <Panel title="Sections" note="All optional" actions={
      <Select aria-label="Add a section" className="w-auto" value="" onChange={(e) => setForm({ suggestion: unused.find((s) => s.key === e.target.value) })}>
        <option value="" disabled>Add a section</option>{unused.map((s) => <option key={s.key} value={s.key}>{s.title}</option>)}<option value="custom">Your own section</option>
      </Select>
    }>
      {plan.sections.length === 0 ? <Empty title="No sections">Describe parts of the day, such as wake-up time, work schedule or notes.</Empty> : (
        <ul className="divide-y">
          {plan.sections.map((s, i) => (
            <li key={s.id} className="flex items-start gap-2 py-2.5">
              <div className="min-w-0 flex-1"><p className="text-sm font-medium">{s.title} <span className="font-normal text-muted-foreground tabular-nums">{times(s)}</span></p>{s.content && <p className="text-sm break-words whitespace-pre-line text-muted-foreground">{s.content}</p>}</div>
              <div className="flex">
                <MoveButtons index={i} count={plan.sections.length} label={s.title} onMove={(step) => reorder.mutate(moved(plan.sections.map((x) => x.id), i, step))} />
                <Button variant="ghost" size="icon-sm" aria-label={`Edit ${s.title}`} onClick={() => setForm({ section: s })}><Pencil /></Button>
                <Confirm title={`Remove ${s.title}?`} description="Its text is deleted. Items in it stay in the plan." confirmLabel="Remove section" onConfirm={() => remove.mutate(s.id)}
                  trigger={<Button variant="ghost" size="icon-sm" aria-label={`Remove ${s.title}`}><Trash2 /></Button>} />
              </div>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={form !== undefined} onOpenChange={() => setForm(undefined)} title={form?.section ? 'Edit section' : 'New section'}>{form && <SectionForm {...form} plan={plan} close={() => setForm(undefined)} />}</Dialog>
    </Panel>
  )
}

function Templates({ plan }: { plan: Plan }) {
  const [name, setName] = useState('')
  const templates = useQuery({ queryKey: ['planning', 'templates', plan.kind], queryFn: () => call(api.GET('/api/v1/planning/templates/', { params: { query: { kind: plan.kind, page_size: 100 } } })) })
  const path = { path: { id: plan.id } }
  const apply = useAction((template: string) => call(api.POST('/api/v1/planning/plans/{id}/apply-template/', { params: path, body: { template } })), { success: 'Template added to the plan' })
  const save = useAction(() => call(api.POST('/api/v1/planning/plans/{id}/save-as-template/', { params: path, body: { name: name.trim() } })), { success: 'Template saved', onSuccess: () => setName('') })
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/planning/templates/{id}/', { params: { path: { id } } })))
  const isEmpty = !plan.items.length && !plan.sections.length
  return (
    <Panel title="Templates">
      <Loaded query={templates}>
        {(data) => data.count === 0 ? <p className="text-sm text-muted-foreground">Save a good plan as a template to reuse it.</p> : (
          <ul className="divide-y">
            {data.results.map((t) => (
              <li key={t.id} className="flex items-center gap-2 py-1.5">
                <span className="min-w-0 flex-1 truncate text-sm">{t.name} <span className="text-muted-foreground">({t.items.length} items)</span></span>
                <Button size="sm" variant="outline" loading={apply.isPending} onClick={() => apply.mutate(t.id)}>Use</Button>
                <Confirm title={`Delete ${t.name}?`} description="Plans made from it stay as they are." confirmLabel="Delete template" onConfirm={() => remove.mutate(t.id)}
                  trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${t.name}`}><Trash2 /></Button>} />
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      <form onSubmit={(e) => { e.preventDefault(); if (name.trim() && !isEmpty) save.mutate() }} className="mt-3 flex gap-2">
        <Input aria-label="Template name" placeholder="Name this plan" maxLength={80} value={name} disabled={isEmpty} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" variant="outline" loading={save.isPending} disabled={!name.trim()}>Save</Button>
      </form>
    </Panel>
  )
}

function Review({ plan }: { plan: Plan }) {
  const [note, setNote] = useState(plan.review_note)
  const [rating, setRating] = useState(plan.rating)
  const [closeOpen, setCloseOpen] = useState(false)
  const open = plan.items.filter((i) => i.status === 'planned').length
  const save = useAction(() => call(api.POST('/api/v1/planning/plans/{id}/review/', { params: { path: { id: plan.id } }, body: { note, rating, close_open_items: closeOpen } })), { success: 'Review saved' })
  return (
    <Panel title="Review" note={plan.reviewed_at ? 'Reviewed' : 'How did it go?'}>
      <div className="grid gap-4">
        <div role="group" aria-label="Rating" className="flex gap-1.5">
          {[1, 2, 3, 4, 5].map((n) => <Button key={n} variant={rating === n ? 'default' : 'outline'} size="sm" className="flex-1" aria-pressed={rating === n} onClick={() => setRating(rating === n ? null : n)}>{n}</Button>)}
        </div>
        <Textarea aria-label="Review note" placeholder="What went well, what did not" value={note} onChange={(e) => setNote(e.target.value)} />
        {open > 0 && <label className="flex items-center gap-3 text-sm"><Switch checked={closeOpen} onCheckedChange={setCloseOpen} />Mark {open} open item{open === 1 ? '' : 's'} as not done</label>}
        <Button className="justify-self-start" loading={save.isPending} onClick={() => save.mutate()}>Save review</Button>
      </div>
    </Panel>
  )
}

function History({ onOpen }: { onOpen: (day: string) => void }) {
  const [page, setPage] = useState(1)
  const days = useQuery({ queryKey: ['summaries', page], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/analytics/daily-summaries/', { params: { query: { page, page_size: 10 } } })) })
  return (
    <Panel title="Daily summaries" note="Saved every night">
      <Loaded query={days}>
        {(data) => data.count === 0 ? <Empty title="No finished days yet">Every past day is summarised here, and stays forever.</Empty> : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[34rem] text-sm">
                <thead><tr className="border-b text-left text-muted-foreground"><th className="py-2 font-medium">Day</th>{['Plan', 'Tasks', 'Habits', 'Prayers', 'Contributions', 'Productivity'].map((h) => <th key={h} className="pl-3 text-right font-medium">{h}</th>)}</tr></thead>
                <tbody className="divide-y tabular-nums">
                  {data.results.map((d) => (
                    <tr key={d.date}>
                      <td className="py-2"><button type="button" className="hover:underline" onClick={() => onOpen(d.date)}>{formatDay(d.date)}</button></td>
                      <Cell>{rate(d.metrics.plan_rate)}</Cell><Cell>{d.metrics.tasks_completed}</Cell><Cell>{rate(d.metrics.habit_rate)}</Cell>
                      <Cell>{d.metrics.prayers_completed}/5</Cell><Cell>{d.metrics.contributions}</Cell><Cell>{rate(d.productivity)}</Cell>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={page} pageSize={10} count={data.count} onChange={setPage} />
          </>
        )}
      </Loaded>
    </Panel>
  )
}
const Cell = ({ children }: { children: ReactNode }) => <td className="pl-3 text-right">{children}</td>

export function PlanningPage() {
  const { today } = useUser()
  const [params, setParams] = useSearchParams()
  const weekly = params.get('view') === 'week'
  const asked = params.get('date') ?? ''
  const day = /^\d{4}-\d{2}-\d{2}$/.test(asked) ? asked : today
  const date = weekly ? weekStart(day) : day
  const go = (next: string, week = weekly) => setParams({ ...(week && { view: 'week' }), ...(next !== today && { date: next }) })
  const filter = { date, kind: weekly ? 'weekly' as const : 'daily' as const }
  const plan = useQuery({ queryKey: ['plan', filter], queryFn: async () => (await call(api.GET('/api/v1/planning/plans/', { params: { query: filter } }))).results[0] ?? null })
  const create = useAction(() => call(api.POST('/api/v1/planning/plans/', { body: filter })))
  const step = weekly ? 7 : 1
  const title = weekly ? `${formatDay(date, { day: 'numeric', month: 'short' })} – ${formatDay(addDays(date, 6))}` : date === today ? 'Today' : date === addDays(today, 1) ? 'Tomorrow' : formatDay(date, { weekday: 'long', day: 'numeric', month: 'long' })
  return (
    <Page title="Planning" description={title} actions={
      <>
        <Select aria-label="View" className="w-auto" value={weekly ? 'week' : 'day'} onChange={(e) => go(date, e.target.value === 'week')}><option value="day">Day</option><option value="week">Week</option></Select>
        <Button variant="outline" size="icon" aria-label="Previous" onClick={() => go(addDays(date, -step))}><ChevronLeft /></Button>
        <Input type="date" aria-label="Date" className="w-auto" value={date} onChange={(e) => e.target.value && go(e.target.value)} />
        <Button variant="outline" size="icon" aria-label="Next" onClick={() => go(addDays(date, step))}><ChevronRight /></Button>
        {date !== today && !weekly && <Button variant="outline" onClick={() => go(today)}>Today</Button>}
      </>
    }>
      <Loaded query={plan} skeleton="h-64">
        {(p) => p === null ? (
          <Panel><Empty title={weekly ? 'No plan for this week' : 'No plan for this day'} action={<Button loading={create.isPending} onClick={() => create.mutate()}>Create the plan</Button>}>{weekly ? 'Set what the week is about.' : 'A new plan starts with the tasks that are due on this day.'}</Empty></Panel>
        ) : (
          <div key={p.id} className="grid items-start gap-6 lg:grid-cols-[3fr_2fr]">
            <div className="grid min-w-0 gap-6"><Items plan={p} /><Sections plan={p} /></div>
            <div className="grid min-w-0 gap-6"><Review plan={p} /><Templates plan={p} /></div>
          </div>
        )}
      </Loaded>
      <History onOpen={(d) => go(d, false)} />
    </Page>
  )
}
