import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { addDays, addMonths, daysBetween, formatDay, monthEnd, monthStart, weekStart } from '@/lib/dates'
import { useUser } from '@/lib/session'
import { Button } from './ui/button'
import { Input, Select } from './ui/form'

export type Range = { start: string; end: string }
type Unit = 'day' | 'week' | 'month' | 'year' | 'custom'

const rangeFor = (unit: Unit, day: string): Range => {
  switch (unit) {
    case 'day': return { start: day, end: day }
    case 'week': return { start: weekStart(day), end: addDays(weekStart(day), 6) }
    case 'month': return { start: monthStart(day), end: monthEnd(day) }
    default: return { start: `${day.slice(0, 4)}-01-01`, end: `${day.slice(0, 4)}-12-31` }
  }
}

export function useRange(initial: Exclude<Unit, 'custom'> = 'month') {
  const { today } = useUser()
  const [unit, setUnit] = useState<Unit>(initial)
  const [range, setRange] = useState(() => rangeFor(initial, today))
  return { unit, setUnit, range, setRange, today }
}

const label = (unit: Unit, { start, end }: Range) => {
  if (unit === 'month') return formatDay(start, { month: 'long', year: 'numeric' })
  if (unit === 'year') return start.slice(0, 4)
  return start === end ? formatDay(start) : `${formatDay(start, { day: 'numeric', month: 'short' })} – ${formatDay(end)}`
}

/** Steps through days, weeks, months or years without limit, or takes any custom range. */
export function RangePicker({ state, units = ['day', 'week', 'month', 'year', 'custom'] }: { state: ReturnType<typeof useRange>; units?: Unit[] }) {
  const { unit, setUnit, range, setRange, today } = state
  const step = (direction: 1 | -1) => {
    const anchor =
      unit === 'month' ? addMonths(range.start, direction)
      : unit === 'year' ? `${Number(range.start.slice(0, 4)) + direction}-01-01`
      : addDays(range.start, direction * (daysBetween(range.start, range.end) + 1))
    setRange(unit === 'custom' ? { start: anchor, end: addDays(anchor, daysBetween(range.start, range.end)) } : rangeFor(unit, anchor))
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select
        aria-label="Period" className="w-auto" value={unit}
        onChange={(event) => {
          const next = event.target.value as Unit
          setUnit(next)
          if (next !== 'custom') setRange(rangeFor(next, range.end < today ? range.start : today))
        }}
      >
        {units.map((u) => <option key={u} value={u}>{{ day: 'Day', week: 'Week', month: 'Month', year: 'Year', custom: 'Custom' }[u]}</option>)}
      </Select>
      {unit === 'custom' && (
        <>
          <Input type="date" aria-label="From" className="w-auto" value={range.start} max={range.end}
            onChange={(e) => e.target.value && setRange({ start: e.target.value, end: e.target.value > range.end ? e.target.value : range.end })} />
          <Input type="date" aria-label="To" className="w-auto" value={range.end} min={range.start}
            onChange={(e) => e.target.value && setRange({ start: e.target.value < range.start ? e.target.value : range.start, end: e.target.value })} />
        </>
      )}
      <div className="flex items-center gap-1">
        <Button variant="outline" size="icon" aria-label="Previous period" onClick={() => step(-1)}><ChevronLeft /></Button>
        {unit !== 'custom' && <span className="min-w-32 px-1 text-center text-sm font-medium">{label(unit, range)}</span>}
        <Button variant="outline" size="icon" aria-label="Next period" disabled={range.end >= today} onClick={() => step(1)}><ChevronRight /></Button>
      </div>
    </div>
  )
}
