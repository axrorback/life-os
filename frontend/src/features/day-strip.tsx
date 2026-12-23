import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { type Schema, api, call } from '@/api/client'
import { Panel } from '@/components/layout'
import { clock, localTime, minutesOf } from '@/lib/dates'
import { useUser } from '@/lib/session'
import { cn } from '@/lib/utils'

const DAY = 24 * 60
const left = (minutes: number) => `${(100 * minutes) / DAY}%`

/** Today on one 24-hour line: planned blocks, prayer times and the current moment. */
export function DayStrip({ plan }: { plan: Schema<'Plan'> }) {
  const { today, timezone } = useUser()
  const prayers = useQuery({
    queryKey: ['prayers', 'day', today],
    queryFn: () => call(api.GET('/api/v1/prayers/day/', { params: { query: { date: today } } })),
  })
  const [now, setNow] = useState(() => localTime(timezone))
  useEffect(() => {
    const timer = setInterval(() => setNow(localTime(timezone)), 20_000)
    return () => clearInterval(timer)
  }, [timezone])

  const blocks = plan.items.filter((i) => i.start_time && i.status !== 'moved').map((i) => ({
    ...i, from: minutesOf(i.start_time!), to: i.end_time ? minutesOf(i.end_time) : minutesOf(i.start_time!) + 30,
  }))
  const current = blocks.find((b) => b.from <= minutesOf(now) && minutesOf(now) < b.to)
  const next = blocks.find((b) => b.from > minutesOf(now))
  const status = current ? `Now: ${current.title}, until ${clock(current.end_time) || 'done'}` : next ? `Next: ${next.title} at ${clock(next.start_time)}` : 'No more timed plans today'
  return (
    <Panel title="Today, hour by hour" note={status} actions={<Link to="/planning" className="text-sm font-medium text-accent hover:underline">Open plan</Link>}>
      <div className="overflow-x-auto pb-1">
        <div className="relative h-32 min-w-[680px]">
          {Array.from({ length: 13 }, (_, i) => i * 2).map((hour) => (
            <div key={hour} className="absolute top-0 bottom-0 border-l" style={{ left: left(Math.min(hour * 60, DAY - 1)) }}>
              {hour < 24 && <span className="pl-1 text-[11px] text-muted-foreground tabular-nums">{String(hour).padStart(2, '0')}</span>}
            </div>
          ))}
          {blocks.map((b) => (
            <div key={b.id} title={`${clock(b.start_time)}${b.end_time ? `–${clock(b.end_time)}` : ''} ${b.title}`}
              className={cn('absolute top-6 h-11 overflow-hidden rounded-md border border-panel px-1.5 py-1 text-xs leading-tight font-medium',
                b.status === 'done' ? 'bg-muted text-muted-foreground line-through' : 'bg-accent-soft text-accent')}
              style={{ left: left(b.from), width: left(b.to - b.from), minWidth: 14 }}>
              {b.title}
            </div>
          ))}
          <div className="absolute inset-x-0 bottom-0 h-11 border-t">
            {prayers.data?.prayers.map((slot) => {
              const at = localTime(timezone, slot.time)
              const state = slot.record?.status
              return (
                <Link key={slot.prayer} to="/prayers" className="absolute top-1.5 -translate-x-1/2 text-center text-[11px] leading-tight whitespace-nowrap text-muted-foreground hover:text-foreground" style={{ left: left(minutesOf(at)) }}>
                  <span className={cn('block font-medium', state === 'completed' && 'text-good', state === 'missed' && 'text-destructive')}>
                    {state === 'completed' ? '✓ ' : state === 'missed' ? '✕ ' : ''}{slot.label}
                  </span>
                  <span className="tabular-nums">{at}</span>
                </Link>
              )
            })}
          </div>
          <div className="absolute top-0 bottom-0 w-0.5 bg-destructive" style={{ left: left(minutesOf(now)) }} aria-hidden>
            <span className="absolute -top-0.5 -left-[3px] size-2 rounded-full bg-destructive" />
          </div>
        </div>
      </div>
    </Panel>
  )
}
