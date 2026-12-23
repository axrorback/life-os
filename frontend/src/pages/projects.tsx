import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, call } from '@/api/client'
import { RangePicker, useRange } from '@/components/date-range'
import { Badge, Empty, Loaded, Meter, Page, Panel, rate } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/form'
import { PROJECT_STATUS, ProjectDialog, useProjects } from '@/features/projects'
import { formatDay, formatDuration, formatInstant } from '@/lib/dates'
import { useUser } from '@/lib/session'

function WorkedOn() {
  const picker = useRange('week')
  const work = useQuery({
    queryKey: ['projects', 'work', picker.range],
    queryFn: () => call(api.GET('/api/v1/projects/work/', { params: { query: picker.range } })),
  })
  return (
    <Panel title="What I worked on" actions={<RangePicker state={picker} />}>
      <Loaded query={work}>
        {(rows) => rows.length === 0 ? <Empty title="No project activity in this period">Commits to linked repositories, finished tasks and your own entries count here.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[32rem] text-sm">
              <thead><tr className="border-b text-left text-muted-foreground">
                <th className="py-2 font-medium">Project</th>
                {['Activities', 'Commits', 'Tasks done', 'Recorded time'].map((h) => <th key={h} className="py-2 pl-4 text-right font-medium">{h}</th>)}
              </tr></thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.project_id} className="border-b last:border-0 tabular-nums">
                    <td className="py-2.5"><Link to={`/projects/${row.project_id}`} className="font-medium hover:underline">{row.name}</Link></td>
                    <td className="pl-4 text-right">{row.activities}</td><td className="pl-4 text-right">{row.commits}</td>
                    <td className="pl-4 text-right">{row.tasks_completed}</td><td className="pl-4 text-right">{formatDuration(row.tracked_seconds)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Loaded>
    </Panel>
  )
}

export function ProjectsPage() {
  const { timezone } = useUser()
  const navigate = useNavigate()
  const projects = useProjects()
  const [adding, setAdding] = useState(false)
  const [status, setStatus] = useState('')
  const [search, setSearch] = useState('')
  return (
    <Page title="Projects" actions={<Button onClick={() => setAdding(true)}><Plus />Project</Button>}>
      <Panel>
        <div className="mb-2 grid gap-2 sm:grid-cols-[1fr_12rem]">
          <Input type="search" aria-label="Search projects" placeholder="Search projects" value={search} onChange={(e) => setSearch(e.target.value)} />
          <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Any status</option><option value="inactive">Active, but quiet</option>
            {Object.entries(PROJECT_STATUS).map(([key, { label }]) => <option key={key} value={key}>{label}</option>)}
          </Select>
        </div>
        <Loaded query={projects}>
          {(data) => {
            const rows = data.results.filter((p) => (!status || (status === 'inactive' ? p.is_inactive : p.status === status)) && p.name.toLowerCase().includes(search.toLowerCase()))
            if (!data.count) return <Empty title="No projects yet" action={<Button onClick={() => setAdding(true)}><Plus />Create a project</Button>}>Register what you are working on, then link its GitHub repositories and tasks.</Empty>
            if (!rows.length) return <Empty title="No projects match">Change the search or the status.</Empty>
            return (
              <ul className="divide-y">
                {rows.map((p) => (
                  <li key={p.id}>
                    <Link to={`/projects/${p.id}`} className="-mx-2 grid gap-x-6 gap-y-2 rounded-lg px-2 py-3.5 hover:bg-muted/60 sm:grid-cols-[1fr_12rem] sm:items-center">
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-2 font-medium">{p.name}<Badge tone={PROJECT_STATUS[p.status].tone}>{PROJECT_STATUS[p.status].label}</Badge>{p.is_inactive && <Badge tone="warning">Quiet for 14 days</Badge>}</p>
                        <p className="truncate text-sm text-muted-foreground">
                          {[p.technologies.join(', '), p.target_date && `target ${formatDay(p.target_date)}`, p.last_activity_at && `last activity ${formatInstant(p.last_activity_at, timezone)}`].filter(Boolean).join(' · ') || 'No activity yet'}
                        </p>
                      </div>
                      <div>
                        <p className="mb-1 flex justify-between text-sm"><span className="text-muted-foreground">{p.tasks_done}/{p.tasks_total} tasks</span><span>{rate(p.progress)}</span></p>
                        <Meter value={p.progress} label={`${p.name} progress`} />
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )
          }}
        </Loaded>
      </Panel>
      <WorkedOn />
      <ProjectDialog open={adding} onOpenChange={setAdding} onSaved={(project) => navigate(`/projects/${project.id}`)} />
    </Page>
  )
}
