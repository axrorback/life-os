import { type ReactNode, useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { addDays, daysBetween, formatDay, weekStart } from '@/lib/dates'
import { cn } from '@/lib/utils'
import { Panel } from './layout'
import { Button } from './ui/button'

type Point = { date: string; value: number | null }
type Granularity = 'day' | 'week' | 'month'

const tick = (day: string, granularity: Granularity) =>
  granularity === 'month' ? formatDay(day, { month: 'short', year: '2-digit' }) : formatDay(day, { day: 'numeric', month: 'short' })

const title = (day: string, granularity: Granularity) =>
  granularity === 'month' ? formatDay(day, { month: 'long', year: 'numeric' })
  : granularity === 'week' ? `Week of ${formatDay(day)}`
  : formatDay(day, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })

/** Which bucket size the API picks for a range (analytics.readable_granularity). */
export const granularityFor = (start: string, end: string): Granularity => {
  const days = daysBetween(start, end) + 1
  return days <= 45 ? 'day' : days <= 200 ? 'week' : 'month'
}

/** One measure over time. The same numbers are available as a table. */
export function TimeChart({ name, note, points, granularity = 'day', max, unit = '', className }: {
  name: string; note?: ReactNode; points: Point[]; granularity?: Granularity; max?: number; unit?: string; className?: string
}) {
  const [asTable, setAsTable] = useState(false)
  const empty = points.every((p) => !p.value)
  return (
    <Panel title={name} note={note} className={className} actions={!empty && (
      <Button size="sm" variant="ghost" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>{asTable ? 'Show chart' : 'Show table'}</Button>
    )}>
      {empty ? (
        <p className="grid h-56 place-items-center text-sm text-muted-foreground">Nothing recorded in this period.</p>
      ) : asTable ? (
        <div className="h-56 overflow-y-auto">
          <table className="w-full text-sm">
            <tbody>
              {points.map((p) => (
                <tr key={p.date} className="border-b last:border-0">
                  <th scope="row" className="py-1.5 text-left font-normal">{title(p.date, granularity)}</th>
                  <td className="py-1.5 text-right tabular-nums">{p.value === null ? '–' : `${p.value}${unit}`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="h-56" role="img" aria-label={`${name}, bar chart. Use Show table for the values.`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={points} margin={{ top: 8, right: 0, bottom: 0, left: -20 }} barCategoryGap={2}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="date" tickFormatter={(d) => tick(d, granularity)} tickLine={false} axisLine={false} minTickGap={24}
                tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }} />
              <YAxis allowDecimals={false} domain={[0, max ?? 'auto']} tickCount={max === 5 ? 6 : 5} tickLine={false} axisLine={false}
                tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }} />
              <Tooltip
                cursor={{ fill: 'var(--muted)' }}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as Point | undefined
                  if (!active || !point) return null
                  return (
                    <div className="rounded-md border bg-panel px-2.5 py-1.5 text-sm shadow-md">
                      <div className="font-semibold">{point.value === null ? 'No data' : `${point.value}${unit}`}</div>
                      <div className="text-muted-foreground">{title(point.date, granularity)}</div>
                    </div>
                  )
                }}
              />
              <Bar dataKey="value" fill="var(--chart)" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  )
}

/** Horizontal bars for a ranked list. Every bar is labelled, so no legend is needed. */
export function RankedBars({ rows }: { rows: { key: string; label: ReactNode; value: number; note?: string }[] }) {
  const top = Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="grid gap-3">
      {rows.map((row) => (
        <li key={row.key}>
          <div className="flex justify-between gap-3 text-sm">
            <span className="truncate">{row.label}</span>
            <span className="shrink-0 tabular-nums">{row.value}{row.note && <span className="text-muted-foreground"> · {row.note}</span>}</span>
          </div>
          <div className="mt-1 h-2 rounded-r-full bg-chart" style={{ width: `${Math.max(1, (100 * row.value) / top)}%` }} />
        </li>
      ))}
    </ul>
  )
}

const HEAT = ['var(--heat-0)', 'var(--heat-1)', 'var(--heat-2)', 'var(--heat-3)', 'var(--heat-4)']

/** Weeks as columns and weekdays as rows, like GitHub's contribution calendar. */
export function CalendarHeatmap({ start, end, cells, describe }: {
  start: string; end: string; cells: Map<string, { level: number; value: number }>; describe: (value: number) => string
}) {
  const [hover, setHover] = useState<string | null>(null)
  const weeks = useMemo(() => {
    const first = weekStart(start)
    return Array.from({ length: Math.floor(daysBetween(first, end) / 7) + 1 }, (_, w) =>
      Array.from({ length: 7 }, (_, d) => addDays(first, w * 7 + d)),
    )
  }, [start, end])
  const text = (day: string) => `${describe(cells.get(day)?.value ?? 0)}, ${formatDay(day, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}`
  return (
    <div>
      <div className="overflow-x-auto pb-1">
        <div className="grid w-max gap-[3px]" role="img" aria-label={`Calendar from ${formatDay(start)} to ${formatDay(end)}`} onMouseLeave={() => setHover(null)}>
          <div className="flex h-4 gap-[3px] pl-8 text-[11px] text-muted-foreground">
            {weeks.map((week, i) => {
              const month = week.find((d) => d.endsWith('-01') && d >= start && d <= end) ?? (i === 0 && weeks[2]?.[6].slice(5, 7) === week[6].slice(5, 7) ? week[6] : null)
              return <span key={week[0]} className="w-[13px] overflow-visible whitespace-nowrap">{month && formatDay(month, { month: 'short' })}</span>
            })}
          </div>
          <div className="flex gap-[3px]">
            <div className="grid w-[29px] grid-rows-7 gap-[3px] text-[11px] leading-[13px] text-muted-foreground">
              <span>Mon</span><span /><span>Wed</span><span /><span>Fri</span><span /><span />
            </div>
            {weeks.map((week) => (
              <div key={week[0]} className="grid grid-rows-7 gap-[3px]">
                {week.map((day) => (
                  <div
                    key={day} title={day >= start && day <= end ? text(day) : undefined} onMouseEnter={() => setHover(day)}
                    className={cn('size-[13px] rounded-[3px]', (day < start || day > end) && 'invisible')}
                    style={{ background: HEAT[cells.get(day)?.level ?? 0] }}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-2 flex min-h-5 flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>{hover && hover >= start && hover <= end ? text(hover) : ''}</span>
        <span className="flex items-center gap-1">Less{HEAT.map((c) => <i key={c} className="size-[11px] rounded-[3px]" style={{ background: c }} />)}More</span>
      </div>
    </div>
  )
}
