import { useQuery } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link } from 'react-router'
import { type Schema, api, call } from '@/api/client'
import { CalendarHeatmap, RankedBars } from '@/components/charts'
import { Badge, Empty, Loaded, Page, Pager, Panel, Stat, Stats, type Tone } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/form'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { AccountSelect } from '@/features/accounts'
import { useSync } from '@/features/sync'
import { addDays, formatDay, formatInstant } from '@/lib/dates'
import { useUser } from '@/lib/session'
import { plural } from '@/lib/utils'

function Calendar({ years, account }: { years: number[]; account: string }) {
  const { today } = useUser()
  const [year, setYear] = useState('')
  const range = year ? { start: `${year}-01-01`, end: `${year}-12-31` > today ? today : `${year}-12-31` } : { start: addDays(today, -364), end: today }
  const days = useQuery({ queryKey: ['github', 'contributions', range, account], queryFn: () => call(api.GET('/api/v1/github/contributions/', { params: { query: { ...range, ...(account && { account }) } } })) })
  const total = days.data?.reduce((sum, d) => sum + d.count, 0) ?? 0
  return (
    <Panel title="Contribution calendar" note={`${total} contributions ${year ? `in ${year}` : 'in the last year'}`} actions={
      <Select aria-label="Year" className="w-auto" value={year} onChange={(e) => setYear(e.target.value)}><option value="">Last 12 months</option>{years.map((y) => <option key={y}>{y}</option>)}</Select>
    }>
      <Loaded query={days} skeleton="h-36">
        {(rows) => <CalendarHeatmap {...range} cells={new Map(rows.map((d) => [d.date, { level: d.level, value: d.count }]))} describe={(n) => `${n} contribution${n === 1 ? '' : 's'}`} />}
      </Loaded>
    </Panel>
  )
}

const Row = ({ href, title, meta, badge }: { href: string; title: string; meta: ReactNode; badge?: ReactNode }) => (
  <li className="flex items-start justify-between gap-3 py-2.5 text-sm">
    <div className="min-w-0"><a href={href} target="_blank" rel="noreferrer" className="block break-words hover:underline">{title}</a><p className="text-muted-foreground">{meta}</p></div>
    {badge}
  </li>
)

const STATE: Record<Schema<'WorkItem'>['state'], Tone> = { open: 'info', merged: 'good', closed: 'neutral' }

function Lists({ account }: { account: string }) {
  const { timezone } = useUser()
  const [tab, setTab] = useState('commits')
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const query = { page, ...(search && { search }), ...(account && { account }) }
  const key = ['github', tab, query]
  const keep = <T,>(previous: T) => previous
  const commits = useQuery({ queryKey: key, enabled: tab === 'commits', placeholderData: keep, queryFn: () => call(api.GET('/api/v1/github/commits/', { params: { query } })) })
  const repositories = useQuery({ queryKey: key, enabled: tab === 'repositories', placeholderData: keep, queryFn: () => call(api.GET('/api/v1/github/repositories/', { params: { query } })) })
  const kind = tab === 'issues' ? 'issue' as const : 'pull_request' as const
  const items = useQuery({ queryKey: key, enabled: tab === 'pulls' || tab === 'issues', queryFn: () => call(api.GET('/api/v1/github/work-items/', { params: { query: { ...query, kind } } })) })
  const stars = useQuery({ queryKey: key, enabled: tab === 'stars', placeholderData: keep, queryFn: () => call(api.GET('/api/v1/github/stars/', { params: { query } })) })
  const list = (count: number, rows: ReactNode) => count === 0 ? <Empty title={search ? 'Nothing matches' : 'Nothing synced yet'} /> : <><ul className="divide-y">{rows}</ul><Pager page={page} count={count} onChange={setPage} /></>
  return (
    <Panel>
      <Tabs value={tab} onValueChange={(next) => { setTab(next); setPage(1) }}>
        <TabsList>
          {Object.entries({ commits: 'Commits', repositories: 'Repositories', pulls: 'Pull requests', issues: 'Issues', stars: 'Stars' }).map(([k, v]) => <TabsTrigger key={k} value={k}>{v}</TabsTrigger>)}
        </TabsList>
        <Input type="search" aria-label="Search" placeholder="Search" className="mt-4" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1) }} />
        <TabsContent value="commits" className="pt-2"><Loaded query={commits}>{(d) => list(d.count, d.results.map((c) => <Row key={c.id} href={c.html_url} title={c.message.split('\n')[0]} meta={`${c.repository_name}, ${formatInstant(c.authored_at, timezone)}`} />))}</Loaded></TabsContent>
        <TabsContent value="repositories" className="pt-2"><Loaded query={repositories}>{(d) => list(d.count, d.results.map((r) => (
          <Row key={r.id} href={r.html_url} title={r.full_name} badge={<span className="flex gap-1">{r.is_private && <Badge>Private</Badge>}{r.is_archived && <Badge>Archived</Badge>}{r.is_fork && <Badge>Fork</Badge>}</span>}
            meta={[r.language, `${r.stars} stars`, `${r.open_issues} open issues`, `pushed ${formatInstant(r.pushed_at, timezone)}`].filter(Boolean).join(' · ')} />
        )))}</Loaded></TabsContent>
        {['pulls', 'issues'].map((value) => (
          <TabsContent key={value} value={value} className="pt-2"><Loaded query={items}>{(d) => list(d.count, d.results.map((i) => <Row key={i.id} href={i.html_url} title={i.title} meta={`${i.repository_name} #${i.number}, ${formatInstant(i.opened_at, timezone)}`} badge={<Badge tone={STATE[i.state]}>{i.state}</Badge>} />))}</Loaded></TabsContent>
        ))}
        <TabsContent value="stars" className="pt-2"><Loaded query={stars}>{(d) => list(d.count, d.results.map((s) => <Row key={s.id} href={s.html_url} title={s.repository_name} meta={[s.language, `starred ${formatInstant(s.starred_at, timezone)}`].filter(Boolean).join(' · ')} />))}</Loaded></TabsContent>
      </Tabs>
    </Panel>
  )
}

function Accounts({ accounts, onOpen }: { accounts: Schema<'Overview'>['accounts']; onOpen: (id: string) => void }) {
  const columns = [['Today', 'contributions_today'], ['This week', 'contributions_week'], ['This year', 'contributions_year'], ['In total', 'contributions_total']] as const
  return (
    <Panel title="By account" note="The numbers above cover all of them. A contribution from any account keeps the streak.">
      <div className="overflow-x-auto">
        <table className="w-full text-sm tabular-nums">
          <thead><tr className="border-b text-left text-muted-foreground"><th className="py-2 pr-4 font-medium">Account</th>{columns.map(([label]) => <th key={label} className="py-2 pr-4 text-right font-medium whitespace-nowrap">{label}</th>)}<th className="py-2 text-right font-medium whitespace-nowrap">Streak</th></tr></thead>
          <tbody className="divide-y">
            {accounts.map((a) => (
              <tr key={a.id}>
                <th scope="row" className="py-2 pr-4 text-left font-medium"><button type="button" className="text-left hover:underline" onClick={() => onOpen(a.id)}>{a.name}</button>{a.status === 'disconnected' && <span className="block font-normal text-muted-foreground">Disconnected</span>}</th>
                {columns.map(([label, key]) => <td key={key} className="py-2 pr-4 text-right" aria-label={label}>{a[key]}</td>)}
                <td className="py-2 text-right whitespace-nowrap">{plural(a.streak.current, 'days')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  )
}

export function GitHubPage() {
  const { timezone } = useUser()
  const [account, setAccount] = useState('')
  const overview = useQuery({ queryKey: ['github', 'overview', account], placeholderData: (p) => p, queryFn: () => call(api.GET('/api/v1/github/overview/', { params: { query: account ? { account } : {} } })) })
  const { connections, sync, syncing } = useSync('github', account)
  const data = overview.data
  const connect = <Button asChild><Link to="/integrations">Connect GitHub</Link></Button>
  return (
    <Page title="GitHub" description={data?.profile ? <a href={data.profile.html_url} target="_blank" rel="noreferrer" className="hover:underline">{data.profile.login}</a> : data && data.accounts.length > 1 ? `${data.accounts.length} accounts together` : undefined}
      actions={<>
        <AccountSelect provider="github" atLeast={2} className="w-auto max-w-60" value={account} onChange={(e) => setAccount(e.target.value)} />
        {connections.length > 0 ? <><span className="text-sm text-muted-foreground">Synced {formatInstant(connections.map((c) => c.last_synced_at).sort()[0] ?? null, timezone)}</span><Button variant="outline" loading={syncing} onClick={() => sync.mutate()}>{!syncing && <RefreshCw />}Sync now</Button></> : data && !account && connect}
      </>}>
      <Loaded query={overview} skeleton="h-64">
        {(d) => !d.is_connected && !d.years.length ? <Panel><Empty title="GitHub is not connected" action={connect}>Connect your account to see commits, contributions and your streak. All numbers come from GitHub itself.</Empty></Panel> : (
          <>
            <Panel>
              <Stats>
                <Stat label="Commits today" value={d.commits_today} note={`${d.contributions_today} contributions`} />
                <Stat label="This week" value={d.contributions_week} note="contributions" />
                <Stat label="This month" value={d.contributions_month} note="contributions" />
                <Stat label="This year" value={d.contributions_year} note={`${d.contributions_total} in total`} />
                <Stat label="Current streak" value={plural(d.streak.current, 'days')} note={`Longest: ${plural(d.streak.longest, 'days')}`} />
                <Stat label="Best day" value={d.best_day ? d.best_day.count : '–'} note={d.best_day && formatDay(d.best_day.date)} />
                <Stat label="Open pull requests" value={d.open_pull_requests} />
                <Stat label="Open issues" value={d.open_issues} />
              </Stats>
            </Panel>
            {!account && d.accounts.length > 1 && <Accounts accounts={d.accounts} onOpen={setAccount} />}
            <Calendar years={d.years} account={account} />
            <div className="grid items-start gap-6 lg:grid-cols-2">
              <Panel title="Most active weekdays" note="Contributions in the last 12 months"><RankedBars rows={d.weekdays.map((w) => ({ key: w.weekday, label: w.weekday, value: w.count }))} /></Panel>
              <Panel title="Active repositories" note="Your commits in the last 30 days">
                {d.active_repositories.length ? <RankedBars rows={d.active_repositories.map((r) => ({ key: r.id, value: r.recent_commits, note: r.language || undefined, label: <a href={r.html_url} target="_blank" rel="noreferrer" className="hover:underline">{r.full_name}</a> }))} /> : <Empty title="No commits in the last 30 days" />}
              </Panel>
            </div>
            <Lists key={account} account={account} />
          </>
        )}
      </Loaded>
    </Page>
  )
}
