import { Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Badge, type Tone } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Checkbox, Field, Input, Select, Textarea } from '@/components/ui/form'
import { useAction } from '@/lib/actions'
import { clock, formatDay } from '@/lib/dates'
import { orNull, requiredText, text, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'
import { cn } from '@/lib/utils'
import { ProjectSelect } from './projects'

export type Task = Schema<'Task'>
export type Priority = Task['priority']

export const PRIORITIES: Record<Priority, { label: string; tone: Tone }> = {
  1: { label: 'Low', tone: 'neutral' },
  2: { label: 'Medium', tone: 'neutral' },
  3: { label: 'High', tone: 'warning' },
  4: { label: 'Urgent', tone: 'bad' },
}
export const PriorityOptions = () => Object.entries(PRIORITIES).map(([value, { label }]) => <option key={value} value={value}>{label}</option>)
export const PriorityBadge = ({ value }: { value: Priority }) =>
  value > 2 ? <Badge tone={PRIORITIES[value].tone}>{PRIORITIES[value].label}</Badge> : null

const schema = z.object({
  title: requiredText(200),
  description: text(5000),
  project: z.string(),
  priority: z.string(),
  status: z.enum(['todo', 'in_progress', 'done', 'cancelled']),
  due_date: z.string(),
  due_time: z.string(),
})

export function TaskDialog({ task, defaults, open, onOpenChange }: {
  task?: Task; defaults?: { project?: string; due_date?: string }; open: boolean; onOpenChange: (open: boolean) => void
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={task ? 'Edit task' : 'New task'}>
      <TaskForm task={task} defaults={defaults} close={() => onOpenChange(false)} />
    </Dialog>
  )
}

function TaskForm({ task, defaults, close }: { task?: Task; defaults?: { project?: string; due_date?: string }; close: () => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema,
    defaults: {
      title: task?.title ?? '', description: task?.description ?? '', project: task?.project ?? defaults?.project ?? '',
      priority: String(task?.priority ?? 2), status: task?.status ?? 'todo',
      due_date: task ? (task.due_date ?? '') : (defaults?.due_date ?? ''), due_time: clock(task?.due_time),
    },
    save: (v) => {
      const body = {
        ...v, project: orNull(v.project), priority: Number(v.priority) as Priority, due_date: orNull(v.due_date), due_time: orNull(v.due_time),
      }
      return task
        ? call(api.PATCH('/api/v1/tasks/{id}/', { params: { path: { id: task.id } }, body }))
        : call(api.POST('/api/v1/tasks/', { body }))
    },
    success: task ? 'Task saved' : 'Task added',
    onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Title" error={fail('title')} className="sm:col-span-2">{(p) => <Input {...p} autoFocus {...form.register('title')} />}</Field>
      <Field label="Description" error={fail('description')} className="sm:col-span-2">{(p) => <Textarea {...p} {...form.register('description')} />}</Field>
      <Field label="Due date" error={fail('due_date')}>{(p) => <Input {...p} type="date" {...form.register('due_date')} />}</Field>
      <Field label="Time" error={fail('due_time')}>{(p) => <Input {...p} type="time" {...form.register('due_time')} />}</Field>
      <Field label="Priority">{(p) => <Select {...p} {...form.register('priority')}><PriorityOptions /></Select>}</Field>
      <Field label="Status">{(p) => (
        <Select {...p} {...form.register('status')}>
          <option value="todo">To do</option><option value="in_progress">In progress</option><option value="done">Done</option><option value="cancelled">Cancelled</option>
        </Select>
      )}</Field>
      <Field label="Project" className="sm:col-span-2">{(p) => <ProjectSelect {...p} {...form.register('project')} />}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

export function TaskList({ tasks, showProject = true }: { tasks: Task[]; showProject?: boolean }) {
  const [editing, setEditing] = useState<Task>()
  return (
    <>
      <ul className="divide-y">{tasks.map((task) => <TaskRow key={task.id} task={task} showProject={showProject} onEdit={() => setEditing(task)} />)}</ul>
      {editing && <TaskDialog key={editing.id} task={editing} open onOpenChange={() => setEditing(undefined)} />}
    </>
  )
}

function TaskRow({ task, showProject, onEdit }: { task: Task; showProject: boolean; onEdit: () => void }) {
  const { today } = useUser()
  const path = { path: { id: task.id } }
  const done = task.status === 'done'
  const toggle = useAction(() => call(api.PATCH('/api/v1/tasks/{id}/', { params: path, body: { status: done ? 'todo' : 'done' } })))
  const remove = useAction(() => call(api.DELETE('/api/v1/tasks/{id}/', { params: path })), { success: 'Task deleted' })
  const overdue = !done && task.status !== 'cancelled' && task.due_date !== null && task.due_date < today
  return (
    <li className="flex items-center gap-3 py-2.5">
      <Checkbox checked={done} disabled={toggle.isPending || task.status === 'cancelled'} onCheckedChange={() => toggle.mutate()} aria-label={`${task.title}, done`} />
      <div className="min-w-0 flex-1">
        <p className={cn('break-words', (done || task.status === 'cancelled') && 'text-muted-foreground line-through')}>{task.title}</p>
        <p className="flex flex-wrap items-center gap-x-2 text-sm text-muted-foreground empty:hidden">
          {task.due_date && <span className={cn(overdue && 'text-destructive')}>{overdue ? 'Overdue since ' : ''}{formatDay(task.due_date)}{task.due_time && `, ${clock(task.due_time)}`}</span>}
          {showProject && task.project && <Link to={`/projects/${task.project}`} className="hover:underline">{task.project_name}</Link>}
          {task.account_name && (task.external_url?.startsWith('https://') ? <a href={task.external_url} target="_blank" rel="noreferrer" className="hover:underline">{task.account_name}</a> : <span>{task.account_name}</span>)}
          {task.status === 'in_progress' && <Badge tone="info">In progress</Badge>}
        </p>
      </div>
      <PriorityBadge value={task.priority} />
      <div className="flex">
        <Button variant="ghost" size="icon-sm" aria-label={`Edit ${task.title}`} onClick={onEdit}><Pencil /></Button>
        <Confirm title="Delete this task?" description={`“${task.title}” and its place on the timeline will be removed.`} confirmLabel="Delete task" onConfirm={() => remove.mutate()}
          trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${task.title}`}><Trash2 /></Button>} />
      </div>
    </li>
  )
}
