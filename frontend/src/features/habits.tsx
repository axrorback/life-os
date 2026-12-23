import { useQuery } from '@tanstack/react-query'
import { Minus, Plus } from 'lucide-react'
import { useState } from 'react'
import { type Schema, api, call } from '@/api/client'
import { Empty, Loaded } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Checkbox, Input } from '@/components/ui/form'
import { useAction } from '@/lib/actions'
import { cn } from '@/lib/utils'

/** The API sends decimals as strings such as "8.00". */
export const amount = (value: string) => String(Number(value))

type LogInput = { id: string; date: string } & ({ completed: boolean } | { value: string } | { increment: string })

export const useLogHabit = () =>
  useAction(({ id, ...body }: LogInput) => call(api.POST('/api/v1/habits/{id}/log/', { params: { path: { id } }, body })))

export function HabitChecklist({ day }: { day: string }) {
  const habits = useQuery({
    queryKey: ['habits', 'day', day],
    queryFn: () => call(api.GET('/api/v1/habits/day/', { params: { query: { date: day } } })),
  })
  return (
    <Loaded query={habits}>
      {(rows) => rows.length === 0 ? <Empty title="No habits due">Habits that are expected on this day appear here.</Empty> : (
        <ul className="divide-y">{rows.map((row) => <HabitRow key={row.habit.id} row={row} day={day} />)}</ul>
      )}
    </Loaded>
  )
}

function HabitRow({ row, day }: { row: Schema<'HabitDay'>; day: string }) {
  const log = useLogHabit()
  const { habit } = row
  const base = { id: habit.id, date: day }
  const unit = habit.frequency === 'weekly' ? 'week' : 'day'
  return (
    <li className="flex min-h-12 items-center gap-3 py-1.5">
      <Checkbox checked={row.is_completed} disabled={log.isPending} aria-label={`${habit.name}, done`}
        onCheckedChange={() => log.mutate({ ...base, completed: !row.is_completed })} />
      <div className="min-w-0 flex-1">
        <p className={cn('truncate', row.is_completed && 'text-muted-foreground')}>{habit.name}</p>
        {row.current_streak > 0 && <p className="text-sm text-muted-foreground">{row.current_streak} {unit} streak</p>}
      </div>
      {habit.tracking !== 'boolean' && (
        <div className="flex items-center gap-1 text-sm">
          <Button variant="ghost" size="icon-sm" aria-label={`Less ${habit.name}`} disabled={log.isPending || Number(row.value) <= 0} onClick={() => log.mutate({ ...base, increment: '-1' })}><Minus /></Button>
          <ValueInput key={row.value} value={amount(row.value)} label={habit.name} onSave={(value) => log.mutate({ ...base, value })} />
          <Button variant="ghost" size="icon-sm" aria-label={`More ${habit.name}`} disabled={log.isPending} onClick={() => log.mutate({ ...base, increment: '1' })}><Plus /></Button>
          <span className="text-muted-foreground">of {amount(habit.target)} {habit.unit}</span>
        </div>
      )}
    </li>
  )
}

function ValueInput({ value, label, onSave }: { value: string; label: string; onSave: (value: string) => void }) {
  const [draft, setDraft] = useState(value)
  const commit = () => (draft !== value && draft !== '' && Number(draft) >= 0 ? onSave(draft) : setDraft(value))
  return (
    <Input type="number" min={0} step="any" aria-label={`${label}, amount`} className="h-8 w-16 px-2 text-center" value={draft}
      onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
  )
}
