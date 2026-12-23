import { useQuery } from '@tanstack/react-query'
import { Download, RotateCw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { z } from 'zod'
import { type Schema, api, call, downloadFile } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Badge, Empty, Loaded, Page, Pager, Panel, type Tone } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Confirm } from '@/components/ui/dialog'
import { Field, Input, Select, ToggleRow } from '@/components/ui/form'
import { useAction } from '@/lib/actions'
import { formatDay, formatInstant, monthStart } from '@/lib/dates'
import { useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'
import { fileSize } from '@/lib/utils'

type Report = Schema<'Report'>
const TYPES: Record<Report['type'], string> = { daily: 'Daily', weekly: 'Weekly', monthly: 'Monthly', yearly: 'Yearly', custom: 'Custom' }
const STATUS: Record<Report['status'], [string, Tone]> = { pending: ['Waiting', 'neutral'], processing: ['Preparing', 'info'], completed: ['Ready', 'good'], failed: ['Failed', 'bad'] }

const schema = z.object({ type: z.enum(['daily', 'weekly', 'monthly', 'yearly', 'custom']), date: z.string(), start: z.string(), end: z.string() })
  .refine((v) => v.type === 'custom' || v.date, { path: ['date'], message: 'Choose a day.' })
  .refine((v) => v.type !== 'custom' || (v.start && v.end && v.start <= v.end), { path: ['end'], message: 'Choose a start and an end after it.' })

function RequestForm() {
  const { today } = useUser()
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema, defaults: { type: 'weekly' as Report['type'], date: today, start: monthStart(today), end: today },
    save: ({ type, date, start, end }) => call(api.POST('/api/v1/reports/', { body: type === 'custom' ? { type, start, end } : { type, date } })),
    success: 'The report is being prepared',
  })
  const type = form.watch('type')
  return (
    <form onSubmit={submit} noValidate className="grid gap-4">
      <Field label="Report">{(p) => <Select {...p} {...form.register('type')}>{Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Field>
      {type === 'custom' ? (
        <div className="grid grid-cols-2 gap-3">
          <Field label="From">{(p) => <Input {...p} type="date" {...form.register('start')} />}</Field>
          <Field label="To" error={fail('end')}>{(p) => <Input {...p} type="date" {...form.register('end')} />}</Field>
        </div>
      ) : <Field label={type === 'daily' ? 'Day' : 'Any day in the period'} error={fail('date')}>{(p) => <Input {...p} type="date" {...form.register('date')} />}</Field>}
      <FormFooter saving={saving} error={rootError} label="Create PDF" />
    </form>
  )
}

function ScheduleForm() {
  const schedule = useQuery({ queryKey: ['reports', 'schedule'], queryFn: () => call(api.GET('/api/v1/reports/schedule/')) })
  const save = useAction((body: Partial<Schema<'Schedule'>>) => call(api.PATCH('/api/v1/reports/schedule/', { body })))
  const rows = { daily: ['Daily', 'Every morning, for the day before'], weekly: ['Weekly', 'On Monday, for the week before'], monthly: ['Monthly', 'On the 1st, for the month before'], yearly: ['Yearly', 'On 1 January, for the year before'] } as const
  return (
    <Loaded query={schedule}>
      {(data) => <div className="divide-y">{(Object.keys(rows) as (keyof typeof rows)[]).map((k) => <ToggleRow key={k} label={rows[k][0]} hint={rows[k][1]} checked={data[k]} disabled={save.isPending} onCheckedChange={(on) => save.mutate({ [k]: on })} />)}</div>}
    </Loaded>
  )
}

function ReportRow({ report }: { report: Report }) {
  const { timezone } = useUser()
  const path = { path: { id: report.id } }
  const download = useAction(() => downloadFile(`/api/v1/reports/${report.id}/download/`, report.filename))
  const retry = useAction(() => call(api.POST('/api/v1/reports/{id}/retry/', { params: path })))
  const remove = useAction(() => call(api.DELETE('/api/v1/reports/{id}/', { params: path })), { success: 'Report deleted' })
  const [label, tone] = STATUS[report.status]
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
      <div className="min-w-0 flex-1 basis-52">
        <p className="flex items-center gap-2 font-medium">{TYPES[report.type]} report<Badge tone={tone}>{label}</Badge>{report.is_automatic && <Badge>Automatic</Badge>}</p>
        <p className="text-sm text-muted-foreground">{report.start === report.end ? formatDay(report.start) : `${formatDay(report.start)} – ${formatDay(report.end)}`}. Created {formatInstant(report.created_at, timezone)}{report.size !== null && `, ${fileSize(report.size)}`}</p>
        {report.status === 'failed' && <p className="text-sm text-destructive">{report.error}</p>}
      </div>
      <div className="flex gap-1">
        {report.status === 'completed' && <Button size="sm" variant="outline" loading={download.isPending} onClick={() => download.mutate()}>{!download.isPending && <Download />}Download</Button>}
        {report.status === 'failed' && <Button size="sm" variant="outline" loading={retry.isPending} onClick={() => retry.mutate()}>{!retry.isPending && <RotateCw />}Try again</Button>}
        <Confirm title="Delete this report?" description="The PDF file is deleted. You can create the same report again, because your data stays." confirmLabel="Delete report" onConfirm={() => remove.mutate()}
          trigger={<Button variant="ghost" size="icon-sm" aria-label="Delete report"><Trash2 /></Button>} />
      </div>
    </li>
  )
}

export function ReportsPage() {
  const [page, setPage] = useState(1)
  const [type, setType] = useState('')
  const query = { page, ...(type && { type: type as Report['type'] }) }
  const reports = useQuery({
    queryKey: ['reports', query], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/reports/', { params: { query } })),
    refetchInterval: (q) => (q.state.data?.results.some((r) => r.status === 'pending' || r.status === 'processing') ? 2500 : false),
  })
  return (
    <Page title="Reports">
      <div className="grid items-start gap-6 lg:grid-cols-[2fr_1fr]">
        <Panel title="History" actions={<Select aria-label="Type" className="w-auto" value={type} onChange={(e) => { setType(e.target.value); setPage(1) }}><option value="">All types</option>{Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}>
          <Loaded query={reports}>
            {(data) => data.count === 0 ? <Empty title="No reports yet">Create one here, or turn on a schedule.</Empty> : <><ul className="divide-y">{data.results.map((r) => <ReportRow key={r.id} report={r} />)}</ul><Pager page={page} count={data.count} onChange={setPage} /></>}
          </Loaded>
        </Panel>
        <div className="grid gap-6"><Panel title="New report"><RequestForm /></Panel><Panel title="Automatic reports"><ScheduleForm /></Panel></div>
      </div>
    </Page>
  )
}
