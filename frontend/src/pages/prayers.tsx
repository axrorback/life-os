import { useQuery } from '@tanstack/react-query'
import { Check, ChevronLeft, ChevronRight, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { z } from 'zod'
import { type Schema, api, call } from '@/api/client'
import { TimeChart } from '@/components/charts'
import { RangePicker, useRange } from '@/components/date-range'
import { FormFooter } from '@/components/form-footer'
import { Badge, Empty, Loaded, Meter, Page, Pager, Panel, Stat, Stats, rate } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm, Dialog } from '@/components/ui/dialog'
import { Field, Input, Select } from '@/components/ui/form'
import { useAction } from '@/lib/actions'
import { addDays, formatDay, localTime } from '@/lib/dates'
import { text, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'
import { cn, plural } from '@/lib/utils'

type Prayer = Schema<'PrayerSlot'>['prayer']
export const PRAYERS: Record<Prayer, string> = { bomdod: 'Bomdod', peshin: 'Peshin', asr: 'Asr', shom: 'Shom', xufton: 'Xufton' }
const NAMES = Object.keys(PRAYERS) as Prayer[]

function PrayerRow({ slot, day, isNext }: { slot: Schema<'PrayerSlot'>; day: string; isNext: boolean }) {
  const { timezone } = useUser()
  const key = { prayer: slot.prayer, date: day }
  const record = useAction((input: { status: 'completed' | 'missed'; timeliness?: 'on_time' | 'late' }) => call(api.POST('/api/v1/prayers/records/', { body: { ...key, ...input } })))
  const clear = useAction(() => call(api.DELETE('/api/v1/prayers/records/', { params: { query: key } })))
  const saved = slot.record
  const busy = record.isPending || clear.isPending
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
      <time className="w-12 text-lg font-semibold tabular-nums">{localTime(timezone, slot.time)}</time>
      <div className="min-w-0 flex-1">
        <p className="flex items-center gap-2 font-medium">{slot.label}{isNext && <Badge tone="info">Next</Badge>}</p>
        <p className="text-sm text-muted-foreground">
          {!saved ? (slot.has_started ? 'Not recorded' : 'Not yet') : saved.status === 'missed' ? <span className="text-destructive">Missed, added to qazo</span> : (
            <span className="text-good">Completed{saved.timeliness === 'on_time' ? ' on time' : saved.timeliness === 'late' ? ' late' : ''}</span>
          )}
        </p>
      </div>
      {saved ? (
        <div className="flex items-center gap-2">
          {saved.status === 'completed' && (
            <Select aria-label={`${slot.label}, when prayed`} className="h-8 w-auto" value={saved.timeliness ?? ''} disabled={busy}
              onChange={(e) => record.mutate({ status: 'completed', timeliness: e.target.value as 'on_time' | 'late' })}>
              {!saved.timeliness && <option value="">When?</option>}<option value="on_time">On time</option><option value="late">Late</option>
            </Select>
          )}
          <Button size="sm" variant="ghost" loading={busy} onClick={() => clear.mutate()}>Undo</Button>
        </div>
      ) : slot.has_started && (
        <div className="flex gap-2">
          <Button size="sm" loading={busy} onClick={() => record.mutate({ status: 'completed' })}>{!busy && <Check />}Completed</Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => record.mutate({ status: 'missed' })}><X />Missed</Button>
        </div>
      )}
    </li>
  )
}

function Day() {
  const { today, timezone } = useUser()
  const [day, setDay] = useState(today)
  const query = useQuery({ queryKey: ['prayers', 'day', day], queryFn: () => call(api.GET('/api/v1/prayers/day/', { params: { query: { date: day } } })) })
  return (
    <Panel title={day === today ? 'Today' : formatDay(day, { weekday: 'long', day: 'numeric', month: 'long' })} note={query.data && `${query.data.completed} of 5 completed. Sunrise at ${localTime(timezone, query.data.sunrise)}`} actions={
      <>
        <Button variant="outline" size="icon" aria-label="Previous day" onClick={() => setDay(addDays(day, -1))}><ChevronLeft /></Button>
        <Input type="date" aria-label="Day" className="w-auto" value={day} max={today} onChange={(e) => e.target.value && setDay(e.target.value)} />
        <Button variant="outline" size="icon" aria-label="Next day" disabled={day >= today} onClick={() => setDay(addDays(day, 1))}><ChevronRight /></Button>
      </>
    }>
      <Loaded query={query} skeleton="h-72">
        {(data) => <ul className="divide-y">{data.prayers.map((slot) => <PrayerRow key={slot.prayer} slot={slot} day={day} isNext={day === today && slot.prayer === data.next_prayer} />)}</ul>}
      </Loaded>
    </Panel>
  )
}

function Streaks() {
  const streaks = useQuery({ queryKey: ['prayers', 'streaks'], queryFn: () => call(api.GET('/api/v1/prayers/streaks/')) })
  return (
    <Panel title="Streaks" note="Counted separately for each prayer">
      <Loaded query={streaks}>
        {(data) => (
          <table className="w-full text-sm">
            <thead><tr className="border-b text-muted-foreground"><th className="py-2 text-left font-medium">Prayer</th><th className="text-right font-medium">Current</th><th className="text-right font-medium">Longest</th></tr></thead>
            <tbody className="divide-y tabular-nums">{NAMES.map((p) => <tr key={p}><td className="py-2.5">{PRAYERS[p]}</td><td className="text-right font-semibold">{plural(data[p].current, 'days')}</td><td className="text-right">{plural(data[p].longest, 'days')}</td></tr>)}</tbody>
          </table>
        )}
      </Loaded>
    </Panel>
  )
}

function Statistics() {
  const picker = useRange('month')
  const stats = useQuery({ queryKey: ['prayers', 'statistics', picker.range], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/prayers/statistics/', { params: { query: picker.range } })) })
  return (
    <Panel title="Statistics" actions={<RangePicker state={picker} />}>
      <Loaded query={stats} skeleton="h-64">
        {(d) => (
          <div className="grid gap-6">
            <Stats>
              <Stat label="Completed" value={rate(d.rate)} note={`${d.completed} of ${d.expected}`} />
              <Stat label="On time" value={d.on_time} />
              <Stat label="Missed" value={d.prayers.reduce((n, p) => n + p.missed, 0)} />
              <Stat label="Not recorded" value={d.prayers.reduce((n, p) => n + p.unrecorded, 0)} />
            </Stats>
            <div className="grid gap-6 lg:grid-cols-2">
              <ul className="grid content-start gap-3">
                {d.prayers.map((p) => (
                  <li key={p.prayer}><p className="mb-1 flex justify-between text-sm"><span>{p.label}</span><span className="tabular-nums">{rate(p.rate)} <span className="text-muted-foreground">({p.on_time} on time, {p.late} late)</span></span></p><Meter value={p.rate} label={p.label} /></li>
                ))}
              </ul>
              {d.daily.length > 1 && <TimeChart name="Prayers per day" max={5} points={d.daily.map((x) => ({ date: x.date, value: x.completed }))} />}
            </div>
          </div>
        )}
      </Loaded>
    </Panel>
  )
}

const qazoSchema = z.object({ prayer: z.enum(['bomdod', 'peshin', 'asr', 'shom', 'xufton']), count: z.string().regex(/^[1-9]\d{0,3}$/, 'Enter 1 to 9999.'), date: z.string().min(1, 'Choose a date.'), note: text(200) })

function QazoForm({ kind, close }: { kind: 'owed' | 'completed'; close: () => void }) {
  const { today } = useUser()
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: qazoSchema, defaults: { prayer: 'bomdod' as Prayer, count: '1', date: today, note: '' },
    save: (v) => call(api.POST('/api/v1/prayers/qazo/', { body: { ...v, kind, count: Number(v.count) } })), success: 'Qazo saved', onSaved: close,
  })
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Prayer">{(p) => <Select {...p} {...form.register('prayer')}>{NAMES.map((n) => <option key={n} value={n}>{PRAYERS[n]}</option>)}</Select>}</Field>
      <Field label="How many" error={fail('count')}>{(p) => <Input {...p} inputMode="numeric" {...form.register('count')} />}</Field>
      <Field label="Date" error={fail('date')}>{(p) => <Input {...p} type="date" max={today} {...form.register('date')} />}</Field>
      <Field label="Note" error={fail('note')}>{(p) => <Input {...p} {...form.register('note')} />}</Field>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} onCancel={close} /></div>
    </form>
  )
}

function Qazo() {
  const [adding, setAdding] = useState<'owed' | 'completed'>()
  const [page, setPage] = useState(1)
  const balance = useQuery({ queryKey: ['qazo', 'balance'], queryFn: () => call(api.GET('/api/v1/prayers/qazo/balance/')) })
  const entries = useQuery({ queryKey: ['qazo', page], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/prayers/qazo/', { params: { query: { page } } })) })
  const remove = useAction((id: string) => call(api.DELETE('/api/v1/prayers/qazo/{id}/', { params: { path: { id } } })))
  return (
    <Panel title="Qazo" note="Prayers you still owe" actions={<><Button size="sm" onClick={() => setAdding('completed')}>Prayed qazo</Button><Button size="sm" variant="outline" onClick={() => setAdding('owed')}>Add owed</Button></>}>
      <Loaded query={balance}>
        {(data) => (
          <dl className="grid grid-cols-5 gap-2 border-b pb-4">
            {NAMES.map((p) => <div key={p}><dt className="truncate text-sm text-muted-foreground">{PRAYERS[p]}</dt><dd className={cn('text-2xl font-semibold', data[p].balance === 0 && 'text-muted-foreground')}>{data[p].balance}</dd></div>)}
          </dl>
        )}
      </Loaded>
      <Loaded query={entries}>
        {(data) => data.count === 0 ? <Empty title="No qazo recorded" /> : (
          <>
            <ul className="divide-y">
              {data.results.map((e) => (
                <li key={e.id} className="flex items-center gap-3 py-2 text-sm">
                  <Badge tone={e.kind === 'completed' ? 'good' : 'warning'}>{e.kind === 'completed' ? 'Prayed' : 'Owed'}</Badge>
                  <span className="min-w-0 flex-1">{PRAYERS[e.prayer]}{e.count > 1 && ` × ${e.count}`} <span className="text-muted-foreground">{formatDay(e.date)}{e.note && `, ${e.note}`}</span></span>
                  {e.is_linked ? <span className="text-muted-foreground">From a missed prayer</span> : (
                    <Confirm title="Delete this entry?" description="The qazo balance is recalculated without it." confirmLabel="Delete entry" onConfirm={() => remove.mutate(e.id)}
                      trigger={<Button variant="ghost" size="icon-sm" aria-label="Delete entry"><Trash2 /></Button>} />
                  )}
                </li>
              ))}
            </ul>
            <Pager page={page} count={data.count} onChange={setPage} />
          </>
        )}
      </Loaded>
      <Dialog open={adding !== undefined} onOpenChange={() => setAdding(undefined)} title={adding === 'owed' ? 'Add owed prayers' : 'Record qazo you prayed'}>
        {adding && <QazoForm kind={adding} close={() => setAdding(undefined)} />}
      </Dialog>
    </Panel>
  )
}

export function PrayersPage() {
  return (
    <Page title="Prayers" description={<>Nothing is marked for you: a prayer counts only when you confirm it. <Link to="/settings/prayers" className="text-accent hover:underline">Prayer time settings</Link></>}>
      <div className="grid items-start gap-6 lg:grid-cols-[3fr_2fr]"><Day /><Streaks /></div>
      <Statistics />
      <Qazo />
    </Page>
  )
}
