import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import type { Tone } from '@/components/layout'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select, Textarea } from '@/components/ui/form'
import { orNull, requiredText, splitTags, text, useApiForm } from '@/lib/form'

export type Project = Schema<'Project'>

export const PROJECT_STATUS: Record<Project['status'], { label: string; tone: Tone }> = {
  idea: { label: 'Idea', tone: 'neutral' },
  active: { label: 'Active', tone: 'info' },
  paused: { label: 'Paused', tone: 'warning' },
  completed: { label: 'Completed', tone: 'good' },
  archived: { label: 'Archived', tone: 'neutral' },
}

export const useProjects = () =>
  useQuery({
    queryKey: ['projects', 'all'],
    queryFn: () => call(api.GET('/api/v1/projects/', { params: { query: { page_size: 200, ordering: 'name' } } })),
  })

export function ProjectSelect({ emptyLabel = 'No project', ...props }: { emptyLabel?: string } & React.ComponentProps<'select'>) {
  const projects = useProjects()
  return (
    <Select {...props} key={projects.data ? 'loaded' : 'loading'}>
      <option value="">{emptyLabel}</option>
      {projects.data?.results.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
    </Select>
  )
}

const schema = z
  .object({
    name: requiredText(120),
    description: text(5000),
    status: z.enum(['idea', 'active', 'paused', 'completed', 'archived']),
    category: text(60),
    start_date: z.string(),
    target_date: z.string(),
    technologies: z.string(),
    progress_mode: z.enum(['auto', 'manual']),
    manual_progress: z.string().regex(/^\d{1,2}$|^100$/, 'Enter 0 to 100.'),
  })
  .refine((v) => !v.start_date || !v.target_date || v.target_date >= v.start_date, {
    path: ['target_date'], message: 'The target date is before the start date.',
  })

export function ProjectDialog({ project, open, onOpenChange, onSaved }: {
  project?: Project; open: boolean; onOpenChange: (open: boolean) => void; onSaved?: (project: Project) => void
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={project ? 'Edit project' : 'New project'}>
      <ProjectForm project={project} onCancel={() => onOpenChange(false)} onSaved={(saved) => { onOpenChange(false); onSaved?.(saved) }} />
    </Dialog>
  )
}

function ProjectForm({ project, onCancel, onSaved }: { project?: Project; onCancel: () => void; onSaved: (project: Project) => void }) {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema,
    defaults: {
      name: project?.name ?? '', description: project?.description ?? '', status: project?.status ?? 'active',
      category: project?.category ?? '', start_date: project?.start_date ?? '', target_date: project?.target_date ?? '',
      technologies: project?.technologies.join(', ') ?? '', progress_mode: project?.progress_mode ?? 'auto',
      manual_progress: String(project?.manual_progress ?? 0),
    },
    save: (v) => {
      const body = {
        ...v, start_date: orNull(v.start_date), target_date: orNull(v.target_date),
        technologies: splitTags(v.technologies), manual_progress: Number(v.manual_progress),
      }
      return project
        ? call(api.PATCH('/api/v1/projects/{id}/', { params: { path: { id: project.id } }, body }))
        : call(api.POST('/api/v1/projects/', { body }))
    },
    success: project ? 'Project saved' : 'Project created',
    onSaved,
  })
  const manual = form.watch('progress_mode') === 'manual'
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Name" error={fail('name')} className="sm:col-span-2">{(p) => <Input {...p} autoFocus {...form.register('name')} />}</Field>
      <Field label="Description" error={fail('description')} className="sm:col-span-2">{(p) => <Textarea {...p} {...form.register('description')} />}</Field>
      <Field label="Status">{(p) => (
        <Select {...p} {...form.register('status')}>
          {Object.entries(PROJECT_STATUS).map(([key, { label }]) => <option key={key} value={key}>{label}</option>)}
        </Select>
      )}</Field>
      <Field label="Category" error={fail('category')}>{(p) => <Input {...p} placeholder="Work, university" {...form.register('category')} />}</Field>
      <Field label="Start date">{(p) => <Input {...p} type="date" {...form.register('start_date')} />}</Field>
      <Field label="Target date" error={fail('target_date')}>{(p) => <Input {...p} type="date" {...form.register('target_date')} />}</Field>
      <Field label="Technologies" hint="Separate with commas." error={fail('technologies')} className="sm:col-span-2">{(p) => <Input {...p} placeholder="Django, React" {...form.register('technologies')} />}</Field>
      <Field label="Progress">{(p) => (
        <Select {...p} {...form.register('progress_mode')}><option value="auto">From tasks and milestones</option><option value="manual">Set by hand</option></Select>
      )}</Field>
      {manual && <Field label="Percent complete" error={fail('manual_progress')}>{(p) => <Input {...p} inputMode="numeric" {...form.register('manual_progress')} />}</Field>}
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={onCancel} /></div>
    </form>
  )
}
