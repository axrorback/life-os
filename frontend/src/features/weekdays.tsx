import { cn } from '@/lib/utils'

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export const describeWeekdays = (days: number[]) => [...days].sort((a, b) => a - b).map((d) => WEEKDAYS[d]).join(', ')

export function WeekdayPicker({ value, onChange, error, className }: { value: number[]; onChange: (days: number[]) => void; error?: string; className?: string }) {
  return (
    <fieldset className={cn('grid gap-1.5', className)}>
      <legend className="mb-1.5 text-sm font-medium">Weekdays</legend>
      <div className="flex flex-wrap gap-1.5">
        {WEEKDAYS.map((name, day) => (
          <button key={name} type="button" aria-pressed={value.includes(day)}
            onClick={() => onChange(value.includes(day) ? value.filter((d) => d !== day) : [...value, day].sort((a, b) => a - b))}
            className={cn('h-9 min-w-12 rounded-md border border-input px-2 text-sm font-medium', value.includes(day) ? 'border-primary bg-primary text-primary-foreground' : 'hover:bg-muted')}>
            {name}
          </button>
        ))}
      </div>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </fieldset>
  )
}
