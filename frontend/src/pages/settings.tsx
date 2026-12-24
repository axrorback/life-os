import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { z } from 'zod'
import { type Schema, adoptToken, api, call, downloadFile } from '@/api/client'
import { FormFooter } from '@/components/form-footer'
import { Badge, Empty, Loaded, Page, Pager, Panel, type Tone } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, ToggleRow } from '@/components/ui/form'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { SystemStatus } from '@/features/uptime'
import { useAction } from '@/lib/actions'
import { clock, formatInstant } from '@/lib/dates'
import { text, useApiForm } from '@/lib/form'
import { useUser } from '@/lib/session'
import { type Theme, setTheme, useTheme } from '@/lib/theme'
import { fileSize } from '@/lib/utils'

const TABS = { profile: 'Profile', notifications: 'Notifications', prayers: 'Prayer times', system: 'System', backups: 'Backups', log: 'Log' }

const profileSchema = z.object({ display_name: text(100), timezone: z.string() })
const ZONES = Intl.supportedValuesOf('timeZone')

function Profile() {
  const user = useUser()
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: profileSchema, defaults: { display_name: user.display_name, timezone: user.timezone },
    save: (body) => call(api.PATCH('/api/v1/accounts/me/', { body })), success: 'Profile saved',
  })
  return (
    <Panel title="Profile" note={user.email}>
      <form onSubmit={submit} noValidate className="grid gap-4">
        <Field label="Name" error={fail('display_name')}>{(p) => <Input {...p} {...form.register('display_name')} />}</Field>
        <Field label="Timezone" hint="Decides when a day begins and when reminders are sent." error={fail('timezone')}>{(p) => <Select {...p} {...form.register('timezone')}>{[...new Set([user.timezone, ...ZONES])].map((z) => <option key={z}>{z}</option>)}</Select>}</Field>
        <FormFooter saving={saving} error={rootError} />
      </form>
    </Panel>
  )
}

const passwordSchema = z.object({ current_password: z.string().min(1, 'Enter your current password.'), new_password: z.string().min(10, 'Use at least 10 characters.'), repeat: z.string() })
  .refine((v) => v.new_password === v.repeat, { path: ['repeat'], message: 'The passwords are not the same.' })

function Password() {
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: passwordSchema, defaults: { current_password: '', new_password: '', repeat: '' },
    save: ({ current_password, new_password }) => call(api.POST('/api/v1/accounts/change-password/', { body: { current_password, new_password } })),
    success: 'Password changed. Other devices are signed out.', onSaved: ({ access }) => { adoptToken(access); form.reset() },
  })
  return (
    <Panel title="Password">
      <form onSubmit={submit} noValidate className="grid gap-4">
        <Field label="Current password" error={fail('current_password')}>{(p) => <Input {...p} type="password" autoComplete="current-password" {...form.register('current_password')} />}</Field>
        <Field label="New password" error={fail('new_password')}>{(p) => <Input {...p} type="password" autoComplete="new-password" {...form.register('new_password')} />}</Field>
        <Field label="New password again" error={fail('repeat')}>{(p) => <Input {...p} type="password" autoComplete="new-password" {...form.register('repeat')} />}</Field>
        <FormFooter saving={saving} error={rootError} label="Change password" />
      </form>
    </Panel>
  )
}

function Appearance() {
  const { theme } = useTheme()
  return (
    <Panel title="Appearance">
      <Field label="Theme">{(p) => <Select {...p} value={theme} onChange={(e) => setTheme(e.target.value as Theme)}><option value="system">Same as the device</option><option value="light">Light</option><option value="dark">Dark</option></Select>}</Field>
    </Panel>
  )
}

type Preference = Schema<'Preference'>

function Notifications() {
  const { telegram } = useUser()
  const query = useQuery({ queryKey: ['preferences'], queryFn: () => call(api.GET('/api/v1/notifications/preferences/')) })
  const save = useAction((body: Partial<Preference>) => call(api.PATCH('/api/v1/notifications/preferences/', { body })))
  const test = useAction(() => call(api.POST('/api/v1/notifications/test/')), { success: 'Test message sent' })
  const row = (data: Preference, key: 'morning' | 'evening' | 'review', label: string, hint: string) => (
    <div className="flex items-center gap-3">
      <div className="flex-1"><ToggleRow label={label} hint={hint} checked={data[`${key}_enabled`]} onCheckedChange={(on) => save.mutate({ [`${key}_enabled`]: on })} /></div>
      <Input key={data[`${key}_time`]} type="time" aria-label={`${label}, time`} className="order-first w-auto" defaultValue={clock(data[`${key}_time`])} disabled={!data[`${key}_enabled`]}
        onBlur={(e) => e.target.value && e.target.value !== clock(data[`${key}_time`]) && save.mutate({ [`${key}_time`]: e.target.value })} />
    </div>
  )
  return (
    <Panel title="Telegram messages" note={telegram ? undefined : 'Link Telegram on the Integrations page to receive these.'} actions={telegram && <Button size="sm" variant="outline" loading={test.isPending} onClick={() => test.mutate()}>Send a test</Button>}>
      <Loaded query={query}>
        {(data) => (
          <div className="divide-y">
            {row(data, 'morning', 'Morning plan', 'Today’s plan, tasks and habits')}
            {row(data, 'evening', 'Plan tomorrow', 'Asks what you want to do tomorrow')}
            {row(data, 'review', 'Daily review', 'Asks how the day went')}
            <ToggleRow label="Habit reminders" hint="At the time you set for each habit" checked={data.habits_enabled} onCheckedChange={(habits_enabled) => save.mutate({ habits_enabled })} />
            <ToggleRow label="Prayer reminders" hint="With buttons to record the prayer" checked={data.prayers_enabled} onCheckedChange={(prayers_enabled) => save.mutate({ prayers_enabled })} />
            {data.prayers_enabled && (
              <label className="flex items-center justify-between gap-4 py-3 text-sm font-medium">Remind me
                <Select className="w-auto" value={data.prayer_minutes_before} onChange={(e) => save.mutate({ prayer_minutes_before: Number(e.target.value) })}>
                  {[...new Set([0, 5, 10, 15, 20, 30, data.prayer_minutes_before])].sort((a, b) => a - b).map((m) => <option key={m} value={m}>{m ? `${m} minutes before` : 'At prayer time'}</option>)}
                </Select>
              </label>
            )}
            <ToggleRow label="Backups" hint="Result of every database backup" checked={data.backups_enabled} onCheckedChange={(backups_enabled) => save.mutate({ backups_enabled })} />
            <ToggleRow label="Reports" hint="When a PDF is ready" checked={data.reports_enabled} onCheckedChange={(reports_enabled) => save.mutate({ reports_enabled })} />
            <ToggleRow label="Integrations" hint="When a connection stops working" checked={data.integrations_enabled} onCheckedChange={(integrations_enabled) => save.mutate({ integrations_enabled })} />
          </div>
        )}
      </Loaded>
    </Panel>
  )
}

const TIMES = { bomdod: 'Bomdod', sunrise: 'Sunrise', peshin: 'Peshin', asr: 'Asr', shom: 'Shom', xufton: 'Xufton' }
type TimeKey = keyof typeof TIMES
const TIME_KEYS = Object.keys(TIMES) as TimeKey[]
const number = (min: number, max: number) => z.string().refine((v) => v.trim() !== '' && Number(v) >= min && Number(v) <= max, `Enter a number from ${min} to ${max}.`)
const perPrayer = <T extends z.ZodType>(value: T) => z.object({ bomdod: value, sunrise: value, peshin: value, asr: value, shom: value, xufton: value })
const prayerSchema = z.object({
  source: z.enum(['calculated', 'manual']), location_name: text(80), latitude: number(-90, 90), longitude: number(-180, 180), fajr_angle: number(5, 25), isha_angle: number(5, 25),
  asr_method: z.string(), offsets: perPrayer(z.string().regex(/^-?\d{0,3}$/, 'Whole minutes.')), manual_times: perPrayer(z.string()),
}).refine((v) => v.source === 'calculated' || TIME_KEYS.every((k) => v.manual_times[k]), { path: ['source'], message: 'Enter all six times.' })

function PrayerTimesForm({ settings }: { settings: Schema<'PrayerSettings'> }) {
  const offsets = settings.offsets as Partial<Record<TimeKey, number>>
  const manual = settings.manual_times as Partial<Record<TimeKey, string>>
  const each = (value: (key: TimeKey) => string) => Object.fromEntries(TIME_KEYS.map((k) => [k, value(k)])) as Record<TimeKey, string>
  const { form, submit, saving, fail, rootError } = useApiForm({
    schema: prayerSchema,
    defaults: {
      source: settings.source, location_name: settings.location_name, latitude: String(settings.latitude), longitude: String(settings.longitude), fajr_angle: String(settings.fajr_angle), isha_angle: String(settings.isha_angle),
      asr_method: String(settings.asr_method), offsets: each((k) => String(offsets[k] ?? 0)), manual_times: each((k) => clock(manual[k])),
    },
    save: (v) => call(api.PATCH('/api/v1/prayers/settings/', { body: {
      source: v.source, location_name: v.location_name, latitude: Number(v.latitude), longitude: Number(v.longitude), fajr_angle: Number(v.fajr_angle), isha_angle: Number(v.isha_angle), asr_method: Number(v.asr_method) as 1 | 2,
      offsets: Object.fromEntries(TIME_KEYS.map((k) => [k, Number(v.offsets[k]) || 0])), manual_times: Object.fromEntries(TIME_KEYS.filter((k) => v.manual_times[k]).map((k) => [k, v.manual_times[k]])),
    } })),
    success: 'Prayer times saved',
  })
  const calculated = form.watch('source') === 'calculated'
  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Times" error={fail('source')} className="sm:col-span-2">{(p) => <Select {...p} {...form.register('source')}><option value="calculated">Calculate from my location</option><option value="manual">Enter them by hand</option></Select>}</Field>
      {calculated && (
        <>
          <Field label="Place" error={fail('location_name')}>{(p) => <Input {...p} {...form.register('location_name')} />}</Field>
          <Field label="Asr">{(p) => <Select {...p} {...form.register('asr_method')}><option value="2">Hanafi (later)</option><option value="1">Standard (earlier)</option></Select>}</Field>
          <Field label="Latitude" error={fail('latitude')}>{(p) => <Input {...p} inputMode="decimal" {...form.register('latitude')} />}</Field>
          <Field label="Longitude" error={fail('longitude')}>{(p) => <Input {...p} inputMode="decimal" {...form.register('longitude')} />}</Field>
          <Field label="Bomdod angle" error={fail('fajr_angle')}>{(p) => <Input {...p} inputMode="decimal" {...form.register('fajr_angle')} />}</Field>
          <Field label="Xufton angle" error={fail('isha_angle')}>{(p) => <Input {...p} inputMode="decimal" {...form.register('isha_angle')} />}</Field>
        </>
      )}
      <fieldset className="sm:col-span-2">
        <legend className="mb-2 text-sm font-medium">{calculated ? 'Corrections in minutes, to match your local timetable' : 'Prayer times'}</legend>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {TIME_KEYS.map((k) => calculated
            ? <Field key={k} label={TIMES[k]} error={fail(`offsets.${k}`)}>{(p) => <Input {...p} type="number" min={-120} max={120} {...form.register(`offsets.${k}`)} />}</Field>
            : <Field key={k} label={TIMES[k]}>{(p) => <Input {...p} type="time" {...form.register(`manual_times.${k}`)} />}</Field>)}
        </div>
      </fieldset>
      <div className="sm:col-span-2"><FormFooter saving={saving} error={rootError} /></div>
    </form>
  )
}

function PrayerTimes() {
  const query = useQuery({ queryKey: ['prayers', 'settings'], queryFn: () => call(api.GET('/api/v1/prayers/settings/')) })
  return <Panel title="Prayer times" note="Compare them with your mosque’s timetable before you rely on reminders."><Loaded query={query}>{(data) => <PrayerTimesForm settings={data} />}</Loaded></Panel>
}

const BACKUP: Record<Schema<'Backup'>['status'], [string, Tone]> = { running: ['Running', 'info'], completed: ['Completed', 'good'], failed: ['Failed', 'bad'] }

function Backups() {
  const { timezone } = useUser()
  const [page, setPage] = useState(1)
  const config = useQuery({ queryKey: ['backups', 'configuration'], queryFn: () => call(api.GET('/api/v1/backups/configuration/')) })
  const backups = useQuery({
    queryKey: ['backups', page], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/backups/', { params: { query: { page } } })),
    refetchInterval: (q) => (q.state.data?.results.some((b) => b.status === 'running') ? 2500 : 15_000),
  })
  const run = useAction(() => call(api.POST('/api/v1/backups/run/')), { success: 'Backup started' })
  const download = useAction((b: Schema<'Backup'>) => downloadFile(`/api/v1/backups/${b.id}/download/`, b.filename))
  return (
    <>
      {config.data?.offsite_enabled === false && (
        <Panel title="Backups are only on this server"><p className="max-w-prose text-sm">If the server is lost, these backups are lost with it. Set up the BACKUP_S3 values in the server’s .env file, or download a copy regularly. Restoring is described in docs/backups.md.</p></Panel>
      )}
      <Panel title="Database backups" note="Every day at 12:00, Tashkent time. Saved files are not included." actions={<Button size="sm" loading={run.isPending} onClick={() => run.mutate()}>Back up now</Button>}>
        <Loaded query={backups}>
          {(data) => data.count === 0 ? <Empty title="No backups yet">The first one is made at 12:00, or now if you start it.</Empty> : (
            <>
              <ul className="divide-y">
                {data.results.map((b) => (
                  <li key={b.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5 text-sm">
                    <div className="min-w-0 flex-1 basis-60">
                      <p className="flex flex-wrap items-center gap-2"><span className="break-all">{b.filename}</span><Badge tone={BACKUP[b.status][1]}>{BACKUP[b.status][0]}</Badge>{b.offsite === 'uploaded' && <Badge tone="good">Copied off the server</Badge>}{b.offsite === 'failed' && <Badge tone="bad">Copy failed</Badge>}</p>
                      <p className="text-muted-foreground">{formatInstant(b.created_at, timezone)}{b.size !== null && `, ${fileSize(b.size)}`}{b.trigger === 'pre_restore' && ', made before a restore'}</p>
                      {b.error && <p className="break-words text-destructive">{b.error}</p>}
                    </div>
                    {b.is_available ? <Button size="sm" variant="outline" loading={download.isPending && download.variables?.id === b.id} onClick={() => download.mutate(b)}><Download />Download</Button> : b.status === 'completed' && <span className="text-muted-foreground">Deleted by retention</span>}
                  </li>
                ))}
              </ul>
              <Pager page={page} count={data.count} onChange={setPage} />
            </>
          )}
        </Loaded>
      </Panel>
    </>
  )
}

const RUN: Record<Schema<'TaskRun'>['status'], [string, Tone]> = { running: ['Running', 'info'], retrying: ['Trying again', 'warning'], succeeded: ['Succeeded', 'good'], failed: ['Failed', 'bad'] }

function Log() {
  const { timezone } = useUser()
  const [page, setPage] = useState(1)
  const [failed, setFailed] = useState(true)
  const audit = useQuery({ queryKey: ['audit', page], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/audit/logs/', { params: { query: { page } } })) })
  const tasks = useQuery({ queryKey: ['task-runs', failed], queryFn: () => call(api.GET('/api/v1/system/task-runs/', { params: { query: { page_size: 20, ...(failed && { status: 'failed' as const }) } } })) })
  return (
    <div className="grid items-start gap-6 lg:grid-cols-2">
      <Panel title="Important actions" note="Sign-ins, changes and deletions">
        <Loaded query={audit}>
          {(data) => data.count === 0 ? <Empty title="Nothing recorded yet" /> : (
            <>
              <ul className="divide-y">{data.results.map((a) => <li key={a.id} className="py-2 text-sm"><p className="break-words">{a.action} {a.object_label && <span className="text-muted-foreground">{a.object_label}</span>}</p><p className="text-muted-foreground">{[formatInstant(a.created_at, timezone), a.channel, a.ip_address].filter(Boolean).join(', ')}</p></li>)}</ul>
              <Pager page={page} count={data.count} onChange={setPage} />
            </>
          )}
        </Loaded>
      </Panel>
      <Panel title="Background jobs" actions={<Select aria-label="Jobs" className="w-auto" value={failed ? 'failed' : 'all'} onChange={(e) => setFailed(e.target.value === 'failed')}><option value="failed">Only failed</option><option value="all">Latest</option></Select>}>
        <Loaded query={tasks}>
          {(data) => data.count === 0 ? <Empty title={failed ? 'No failed jobs' : 'No jobs yet'} /> : (
            <ul className="divide-y">{data.results.map((t) => <li key={t.task_id} className="py-2 text-sm"><p className="flex flex-wrap items-center gap-2"><span className="break-all">{t.name}</span><Badge tone={RUN[t.status][1]}>{RUN[t.status][0]}</Badge></p><p className="text-muted-foreground">{formatInstant(t.started_at, timezone)}</p>{t.error && <p className="break-words text-destructive">{t.error}</p>}</li>)}</ul>
          )}
        </Loaded>
      </Panel>
    </div>
  )
}

export function SettingsPage() {
  const { tab = 'profile' } = useParams()
  const navigate = useNavigate()
  return (
    <Page title="Settings">
      <Tabs value={tab in TABS ? tab : 'profile'} onValueChange={(next) => navigate(`/settings/${next}`)}>
        <TabsList>{Object.entries(TABS).map(([key, label]) => <TabsTrigger key={key} value={key}>{label}</TabsTrigger>)}</TabsList>
        <TabsContent value="profile"><div className="grid items-start gap-6 lg:grid-cols-2"><Profile /><Password /><Appearance /></div></TabsContent>
        <TabsContent value="notifications" className="max-w-3xl"><Notifications /></TabsContent>
        <TabsContent value="prayers" className="max-w-3xl"><PrayerTimes /></TabsContent>
        <TabsContent value="system"><div className="grid gap-6"><SystemStatus /></div></TabsContent>
        <TabsContent value="backups"><div className="grid gap-6"><Backups /></div></TabsContent>
        <TabsContent value="log"><Log /></TabsContent>
      </Tabs>
    </Page>
  )
}
