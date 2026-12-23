import { useQuery } from '@tanstack/react-query'
import { Flame } from 'lucide-react'
import { Link } from 'react-router'
import { type Schema, api, call } from '@/api/client'
import { TimeChart, RankedBars, granularityFor } from '@/components/charts'
import { RangePicker, useRange } from '@/components/date-range'
import { Badge, Empty, Loaded, Page, Panel, Stat, Stats, rate } from '@/components/layout'
import { DayStrip } from '@/features/day-strip'
import { HabitChecklist } from '@/features/habits'
import { TaskList } from '@/features/tasks'
import { formatDay, formatDuration } from '@/lib/dates'
import { useUser } from '@/lib/session'

function Streaks({ data }: { data: Schema<'Streaks'> }) {
  const labels = { bomdod: 'Bomdod', peshin: 'Peshin', asr: 'Asr', shom: 'Shom', xufton: 'Xufton' }
  const rows = [
    { key: 'github', name: 'GitHub', unit: 'days', to: '/github', ...data.github },
    ...Object.entries(data.prayers).map(([key, streak]) => ({ key, name: labels[key as keyof typeof labels], unit: 'days', to: '/prayers', ...streak })),
    ...data.habits.map((h) => ({ ...h, key: h.id, to: '/habits' })),
  ]
  return (
    <ul className="grid gap-x-8 sm:grid-cols-2">
      {rows.map((row) => (
        <li key={row.key} className="flex items-center justify-between gap-3 border-b py-2 text-sm">
          <Link to={row.to} className="truncate hover:underline">{row.name}</Link>
          <span className="flex shrink-0 items-center gap-1.5 tabular-nums">
            {row.current > 0 && <Flame className="size-3.5 text-warning" aria-hidden />}
            <b className="font-semibold">{row.current}</b> {row.current === 1 ? row.unit.replace(/s$/, '') : row.unit}
            <span className="text-muted-foreground">best {row.longest}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

function Trends() {
  const picker = useRange('month')
  const { start, end } = picker.range
  const query = { start, end }
  const series = useQuery({ queryKey: ['timeseries', query], queryFn: () => call(api.GET('/api/v1/analytics/timeseries/', { params: { query } })) })
  const split = useQuery({ queryKey: ['distribution', query], queryFn: () => call(api.GET('/api/v1/analytics/distribution/', { params: { query } })) })
  const granularity = granularityFor(start, end)
  const points = (field: 'productivity' | 'activities' | 'contributions' | 'prayers_completed' | 'habit_rate') =>
    (series.data ?? []).map((row) => ({ date: row.date, value: row[field] }))
  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
        <h2 className="text-lg font-semibold">Trends</h2>
        <RangePicker state={picker} units={['week', 'month', 'year', 'custom']} />
      </div>
      <Loaded query={series} skeleton="h-72">
        {() => (
          <div className="grid gap-4 lg:grid-cols-2">
            <TimeChart name="Productivity" note="Mean of task, habit and plan completion" points={points('productivity')} granularity={granularity} max={100} unit="%" />
            <TimeChart name="Activities" note="Everything on the timeline" points={points('activities')} granularity={granularity} />
            <TimeChart name="Habits kept" note="Share of the habits that were due" points={points('habit_rate')} granularity={granularity} max={100} unit="%" />
            <TimeChart name="Prayers completed" points={points('prayers_completed')} granularity={granularity} max={granularity === 'day' ? 5 : undefined} />
            <TimeChart name="GitHub contributions" points={points('contributions')} granularity={granularity} />
            <Panel title="Activity by project" note="Recorded time is shown only where it was measured">
              <Loaded query={split}>
                {(data) => data.projects.length === 0 ? <Empty title="No project activity in this period">Link activities, tasks or repositories to a project to see them here.</Empty> : (
                  <RankedBars rows={data.projects.slice(0, 8).map((p) => ({
                    key: p.project_id, value: p.activities, label: <Link to={`/projects/${p.project_id}`} className="hover:underline">{p.name}</Link>,
                    note: p.tracked_seconds ? formatDuration(p.tracked_seconds) : undefined,
                  }))} />
                )}
              </Loaded>
            </Panel>
          </div>
        )}
      </Loaded>
    </section>
  )
}

export function OverviewPage() {
  const user = useUser()
  const dashboard = useQuery({ queryKey: ['dashboard'], queryFn: () => call(api.GET('/api/v1/analytics/dashboard/')) })
  const plan = useQuery({ queryKey: ['plan', 'daily', user.today], queryFn: () => call(api.POST('/api/v1/planning/plans/', { body: { date: user.today, kind: 'daily' } })) })
  const upcoming = useQuery({
    queryKey: ['tasks', 'overview'],
    queryFn: async () => {
      const load = (bucket: 'overdue' | 'today' | 'upcoming') => call(api.GET('/api/v1/tasks/', { params: { query: { bucket, page_size: 6 } } }))
      const [overdue, today, later] = await Promise.all([load('overdue'), load('today'), load('upcoming')])
      return [...overdue.results, ...today.results, ...later.results].slice(0, 8)
    },
  })
  return (
    <Page title={formatDay(user.today, { weekday: 'long', day: 'numeric', month: 'long' })}>
      <Loaded query={plan} skeleton="h-48">{(data) => <DayStrip plan={data} />}</Loaded>
      <Loaded query={dashboard} skeleton="h-40">
        {(data) => (
          <>
            <Panel title="Today">
              <Stats>
                <Stat label="Productivity" value={rate(data.today.productivity)} note={`${rate(data.week.productivity)} this week, ${rate(data.month.productivity)} this month`} />
                <Stat label="Tasks completed" value={data.today.tasks_completed} note={`${data.today.tasks_due_done} of ${data.today.tasks_due} due today`} />
                <Stat label="Habits" value={`${data.today.habits_done}/${data.today.habits_expected}`} note={`${rate(data.week.habit_rate)} this week`} />
                <Stat label="Prayers" value={`${data.today.prayers_completed}/5`} note={`${data.week.prayers_completed} this week`} />
                <Stat label="GitHub contributions" value={data.today.contributions} note={`${data.week.contributions} this week`} />
                <Stat label="Activities" value={data.today.activities} note={data.today.tracked_seconds ? `${formatDuration(data.today.tracked_seconds)} recorded` : 'No recorded time'} />
                <Stat label="Plan" value={`${data.today.plan_done}/${data.today.plan_total}`} note={data.today.plan_total ? rate(data.today.plan_rate) : 'Nothing planned'} />
                <Stat label="Active projects" value={data.active_projects} />
              </Stats>
            </Panel>
            <div className="grid items-start gap-6 lg:grid-cols-2">
              <Panel title="Upcoming tasks" actions={<Link to="/tasks" className="text-sm font-medium text-accent hover:underline">All tasks</Link>}>
                <Loaded query={upcoming}>{(tasks) => tasks.length ? <TaskList tasks={tasks} /> : <Empty title="No upcoming tasks">Tasks with a due date appear here.</Empty>}</Loaded>
              </Panel>
              <Panel title="Habits today" actions={<Link to="/habits" className="text-sm font-medium text-accent hover:underline">All habits</Link>}>
                <HabitChecklist day={user.today} />
              </Panel>
              <Panel title="Streaks" note="Each one is counted on its own"><Streaks data={data.streaks} /></Panel>
              <Panel title="Deadlines" note="The next 14 days">
                {data.deadlines.length === 0 ? <Empty title="No deadlines in the next two weeks" /> : (
                  <ul className="divide-y">
                    {data.deadlines.map((d) => (
                      <li key={`${d.kind}-${d.id}`} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                        <Link to={d.project ? `/projects/${d.project}` : '/habits'} className="min-w-0 truncate hover:underline">{d.title}</Link>
                        <span className="flex shrink-0 items-center gap-2 text-muted-foreground">{d.is_overdue && <Badge tone="bad">Overdue</Badge>}{formatDay(d.date)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </div>
          </>
        )}
      </Loaded>
      <Trends />
    </Page>
  )
}
