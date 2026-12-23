import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { type Schema, api, call } from '@/api/client'
import { Badge, Loaded, Panel, Stat } from '@/components/layout'
import { formatInstant, ticking } from '@/lib/dates'
import { useUser } from '@/lib/session'
import { cn } from '@/lib/utils'

type Status = Schema<'SystemStatus'>

/** Seconds since this data arrived. Based on elapsed time and not on the browser's clock, which
 *  may be wrong. */
function useElapsed(since: number) {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    const update = () => setElapsed(Math.max(0, (Date.now() - since) / 1000))
    update()
    const timer = setInterval(update, 1000)
    return () => clearInterval(timer)
  }, [since])
  return elapsed
}

function Services({ status, receivedAt }: { status: Status; receivedAt: number }) {
  const { timezone } = useUser()
  const elapsed = useElapsed(receivedAt)
  const running = (seconds: number | null) => (seconds === null ? '–' : ticking(seconds + elapsed))
  const bot = status.services.find((s) => s.service === 'telegram-bot')
  return (
    <>
      <Panel>
        <dl className="grid gap-x-6 gap-y-5 tabular-nums sm:grid-cols-3">
          <Stat label="Bot running time" value={bot?.online ? running(bot.uptime_seconds) : 'Offline'} note={bot?.online ? `Started ${formatInstant(bot.started_at, timezone)}` : bot?.last_seen_at ? `Last seen ${formatInstant(bot.last_seen_at, timezone)}` : 'It has never connected'} />
          <Stat label="Bot on this server for" value={running(bot?.age_seconds ?? null)} note={bot?.first_deployed_at ? `Since ${formatInstant(bot.first_deployed_at, timezone)}` : undefined} />
          <Stat label="MyLife OS deployed for" value={running(status.platform_age_seconds)} note={`Since ${formatInstant(status.platform_first_deployed_at, timezone)}, version ${status.version}`} />
        </dl>
      </Panel>
      <Panel title="Services" note="Running time restarts with the service. Deployed is when it first ran on this server.">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-sm">
            <thead><tr className="border-b text-left text-muted-foreground">{['Service', 'State', 'Running time', 'Deployed', 'This version since', 'Starts', 'Version'].map((h) => <th key={h} className="py-2 pr-4 font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y tabular-nums">
              {status.services.map((s) => (
                <tr key={s.service} className={cn(!s.online && 'text-muted-foreground')}>
                  <td className="py-2.5 pr-4 font-medium text-foreground">{s.label}</td>
                  <td className="pr-4"><Badge tone={s.online ? 'good' : 'bad'}>{s.online ? 'Running' : 'Offline'}</Badge></td>
                  <td className="pr-4 whitespace-nowrap">{running(s.uptime_seconds)}</td>
                  <td className="pr-4">{s.first_deployed_at ? formatInstant(s.first_deployed_at, timezone) : '–'}</td>
                  <td className="pr-4">{s.version_deployed_at ? formatInstant(s.version_deployed_at, timezone) : '–'}</td>
                  <td className="pr-4">{s.start_count ?? '–'}</td>
                  <td>{s.version || '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  )
}

export function SystemStatus() {
  const status = useQuery({ queryKey: ['system', 'status'], refetchInterval: 30_000, queryFn: () => call(api.GET('/api/v1/system/status/')) })
  return <Loaded query={status} skeleton="h-64">{(data) => <Services status={data} receivedAt={status.dataUpdatedAt} />}</Loaded>
}
