import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Pencil, Plus, Trash2, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { type Schema, api, call } from '@/api/client'
import { Badge, Empty, Loaded, Meter, Page, Panel, Stat, Stats, rate } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm } from '@/components/ui/dialog'
import { Checkbox, Input, Textarea } from '@/components/ui/form'
import { PROJECT_STATUS, type Project, ProjectDialog } from '@/features/projects'
import { TaskDialog, TaskList } from '@/features/tasks'
import { useAction } from '@/lib/actions'
import { formatDay, formatInstant } from '@/lib/dates'
import { useUser } from '@/lib/session'
import { cn } from '@/lib/utils'

function Tasks({ project }: { project: Project }) {
  const [adding, setAdding] = useState(false)
  const query = { project: project.id, page_size: 100 }
  const tasks = useQuery({ queryKey: ['tasks', query], queryFn: () => call(api.GET('/api/v1/tasks/', { params: { query } })) })
  return (
    <Panel title="Tasks" actions={<Button size="sm" variant="outline" onClick={() => setAdding(true)}><Plus />Task</Button>}>
      <Loaded query={tasks}>
        {(data) => data.count ? <TaskList tasks={[...data.results].sort((a, b) => Number(a.status === 'done') - Number(b.status === 'done'))} showProject={false} />
          : <Empty title="No tasks yet">Tasks and milestones together make up the progress.</Empty>}
      </Loaded>
      <TaskDialog open={adding} onOpenChange={setAdding} defaults={{ project: project.id }} />
    </Panel>
  )
}

function Milestones({ project }: { project: Project }) {
  const list = useQuery({ queryKey: ['milestones', project.id], queryFn: () => call(api.GET('/api/v1/projects/milestones/', { params: { query: { project: project.id, page_size: 100 } } })) })
  const [title, setTitle] = useState('')
  const [due, setDue] = useState('')
  const add = useAction(() => call(api.POST('/api/v1/projects/milestones/', { body: { project: project.id, title: title.trim(), due_date: due || null } })), { onSuccess: () => { setTitle(''); setDue('') } })
  const toggle = useAction((m: Schema<'Milestone'>) => call(api.PATCH('/api/v1/projects/milestones/{id}/', { params: { path: { id: m.id } }, body: { completed_at: m.completed_at ? null : new Date().toISOString() } })))
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/projects/milestones/{id}/', { params: { path: { id } } })))
  const submit = (event: FormEvent) => { event.preventDefault(); if (title.trim()) add.mutate() }
  return (
    <Panel title="Milestones">
      <Loaded query={list}>
        {(data) => data.count === 0 ? <Empty title="No milestones yet" /> : (
          <ul className="divide-y">
            {data.results.map((m) => (
              <li key={m.id} className="flex items-center gap-3 py-2">
                <Checkbox checked={Boolean(m.completed_at)} onCheckedChange={() => toggle.mutate(m)} aria-label={`${m.title}, reached`} />
                <span className={cn('min-w-0 flex-1 break-words', m.completed_at && 'text-muted-foreground line-through')}>{m.title}</span>
                {m.due_date && <span className="text-sm text-muted-foreground">{formatDay(m.due_date)}</span>}
                <Confirm title="Delete this milestone?" description={`“${m.title}” will be removed from the project.`} confirmLabel="Delete milestone" onConfirm={() => remove.mutate(m.id)}
                  trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${m.title}`}><X /></Button>} />
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      <form onSubmit={submit} className="mt-3 flex flex-wrap gap-2">
        <Input aria-label="New milestone" placeholder="New milestone" maxLength={160} value={title} onChange={(e) => setTitle(e.target.value)} className="min-w-40 flex-1" />
        <Input aria-label="Due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} className="w-auto" />
        <Button type="submit" variant="outline" loading={add.isPending} disabled={!title.trim()}>Add</Button>
      </form>
    </Panel>
  )
}

function Repositories({ project }: { project: Project }) {
  const { timezone } = useUser()
  const [value, setValue] = useState('')
  const commits = useQuery({ queryKey: ['projects', project.id, 'commits'], queryFn: () => call(api.GET('/api/v1/projects/{id}/commits/', { params: { path: { id: project.id } } })) })
  const link = useAction(() => call(api.POST('/api/v1/projects/{id}/repositories/', { params: { path: { id: project.id } }, body: { repository: value } })), { success: 'Repository linked', onSuccess: () => setValue('') })
  const unlink = useAction((id: string) => call(api.DELETE('/api/v1/projects/{id}/repositories/{link_id}/', { params: { path: { id: project.id, link_id: id } } })))
  return (
    <Panel title="GitHub">
      <ul className="flex flex-wrap gap-2">
        {project.repositories.map((r) => (
          <li key={r.id} className="flex items-center gap-1 rounded-md bg-muted py-1 pr-1 pl-2.5 text-sm">
            <a href={r.url} target="_blank" rel="noreferrer" className="hover:underline">{r.full_name}</a>
            <Button variant="ghost" size="icon-sm" className="size-6" aria-label={`Unlink ${r.full_name}`} onClick={() => unlink.mutate(r.id)}><X /></Button>
          </li>
        ))}
      </ul>
      <form onSubmit={(e) => { e.preventDefault(); if (value.trim()) link.mutate() }} className="mt-3 flex gap-2">
        <Input aria-label="Repository" placeholder="owner/name or GitHub URL" value={value} onChange={(e) => setValue(e.target.value)} />
        <Button type="submit" variant="outline" loading={link.isPending} disabled={!value.trim()}>Link</Button>
      </form>
      <h3 className="mt-5 mb-1 text-sm font-medium">Latest commits</h3>
      <Loaded query={commits}>
        {(rows) => rows.length === 0 ? <p className="text-sm text-muted-foreground">{project.repositories.length ? 'No synced commits yet. They appear after the next GitHub sync.' : 'Link a repository to see its commits.'}</p> : (
          <ul className="divide-y">
            {rows.map((c) => (
              <li key={c.id} className="py-2 text-sm">
                <a href={c.html_url} target="_blank" rel="noreferrer" className="block truncate hover:underline">{c.message.split('\n')[0]}</a>
                <span className="text-muted-foreground">{c.repository_name}, {formatInstant(c.authored_at, timezone)}</span>
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Panel>
  )
}

function Notes({ project }: { project: Project }) {
  const { timezone } = useUser()
  const [body, setBody] = useState('')
  const notes = useQuery({ queryKey: ['notes', project.id], queryFn: () => call(api.GET('/api/v1/projects/notes/', { params: { query: { project: project.id, page_size: 100 } } })) })
  const add = useAction(() => call(api.POST('/api/v1/projects/notes/', { body: { project: project.id, body } })), { onSuccess: () => setBody('') })
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/projects/notes/{id}/', { params: { path: { id } } })))
  return (
    <Panel title="Notes">
      <form onSubmit={(e) => { e.preventDefault(); if (body.trim()) add.mutate() }} className="grid justify-items-end gap-2">
        <Textarea aria-label="New note" placeholder="Write a note" value={body} onChange={(e) => setBody(e.target.value)} />
        <Button type="submit" size="sm" variant="outline" loading={add.isPending} disabled={!body.trim()}>Add note</Button>
      </form>
      <Loaded query={notes}>
        {(data) => (
          <ul className="divide-y">
            {data.results.map((n) => (
              <li key={n.id} className="flex items-start gap-2 py-3">
                <div className="min-w-0 flex-1"><p className="break-words whitespace-pre-line">{n.body}</p><p className="mt-1 text-sm text-muted-foreground">{formatInstant(n.created_at, timezone)}</p></div>
                <Confirm title="Delete this note?" description="The note cannot be recovered." confirmLabel="Delete note" onConfirm={() => remove.mutate(n.id)}
                  trigger={<Button variant="ghost" size="icon-sm" aria-label="Delete note"><Trash2 /></Button>} />
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Panel>
  )
}

export function ProjectPage() {
  const { id = '' } = useParams()
  const { timezone } = useUser()
  const navigate = useNavigate()
  const [editing, setEditing] = useState(false)
  const query = useQuery({ queryKey: ['projects', id], queryFn: () => call(api.GET('/api/v1/projects/{id}/', { params: { path: { id } } })) })
  const remove = useAction(() => call(api.DELETE('/api/v1/projects/{id}/', { params: { path: { id } } })), { success: 'Project deleted', onSuccess: () => navigate('/projects') })
  const project = query.data
  return (
    <Page
      title={project?.name ?? 'Project'}
      description={<Link to="/projects" className="inline-flex items-center gap-1 hover:underline"><ArrowLeft className="size-3.5" />All projects</Link>}
      actions={project && (
        <>
          <Button variant="outline" onClick={() => setEditing(true)}><Pencil />Edit</Button>
          <Confirm title={`Delete ${project.name}?`} description="Its milestones and notes are deleted. Tasks and activities stay, without a project." confirmLabel="Delete project" onConfirm={() => remove.mutate()}
            trigger={<Button variant="destructive"><Trash2 />Delete</Button>} />
        </>
      )}
    >
      <Loaded query={query} skeleton="h-64">
        {(p) => (
          <>
            <Panel>
              {p.description && <p className="mb-4 max-w-prose whitespace-pre-line">{p.description}</p>}
              <Stats>
                <Stat label="Progress" value={rate(p.progress)} note={<Meter value={p.progress} label="Progress" />} />
                <Stat label="Tasks" value={`${p.tasks_done}/${p.tasks_total}`} note={`${p.milestones_done} of ${p.milestones_total} milestones`} />
                <Stat label="Status" value={<Badge tone={PROJECT_STATUS[p.status].tone}>{PROJECT_STATUS[p.status].label}</Badge>} note={p.is_inactive ? 'Quiet for 14 days' : p.category} />
                <Stat label="Target date" value={p.target_date ? formatDay(p.target_date) : '–'} note={p.start_date ? `Started ${formatDay(p.start_date)}` : undefined} />
              </Stats>
              <p className="mt-4 text-sm text-muted-foreground">{[p.technologies.join(', '), `Last activity: ${formatInstant(p.last_activity_at, timezone)}`].filter(Boolean).join(' · ')}</p>
            </Panel>
            <div className="grid items-start gap-6 lg:grid-cols-2">
              <Tasks project={p} /><Milestones project={p} /><Repositories project={p} /><Notes project={p} />
            </div>
            <ProjectDialog project={p} open={editing} onOpenChange={setEditing} />
          </>
        )}
      </Loaded>
    </Page>
  )
}
