import { advance, markSent, matchSite, pending, prune } from './tracker.js'

const IDLE_AFTER = 120 // seconds without keyboard or mouse
const BATCH = 500

// The browser wakes this worker for each event, sometimes for several at once. One at a time, so that
// no event overwrites the time another one just stored.
let queue = Promise.resolve()
const inTurn = (run) => (queue = queue.then(run).catch((error) => console.error(error)))

async function openSite(sites) {
  if (!sites.length) return null
  const window = await chrome.windows.getLastFocused().catch(() => null)
  if (!window?.focused || window.incognito) return null
  const [tab] = await chrome.tabs.query({ active: true, windowId: window.id })
  const state = await chrome.idle.queryState(IDLE_AFTER)
  // A video plays without keyboard or mouse. A locked screen never counts.
  if (state === 'locked' || (state === 'idle' && !tab?.audible)) return null
  return matchSite(tab?.url, sites) // the address is hidden from us unless the site was allowed
}

async function tick() {
  const { sites = [], current, totals } = await chrome.storage.local.get(['sites', 'current', 'totals'])
  await chrome.storage.local.set(advance({ current, totals }, await openSite(sites), Date.now()))
}

async function send() {
  await tick()
  const { server, key, installation, totals = {} } = await chrome.storage.local.get(['server', 'key', 'installation', 'totals'])
  if (!server || !key) return
  let left = totals
  let problem = ''
  const items = pending(totals, installation)
  for (let i = 0; i < items.length && !problem; i += BATCH) {
    const batch = items.slice(i, i + BATCH)
    problem = await post(server, key, batch.map((item) => item.activity))
    if (!problem) left = markSent(left, batch)
  }
  await chrome.storage.local.set({ totals: prune(left, Date.now()), problem, ...(!problem && { sentAt: Date.now() }) })
  await chrome.action.setBadgeText({ text: problem ? '!' : '' })
}

async function post(server, key, activities) {
  try {
    const response = await fetch(`${server}/api/v1/integrations/incoming/`, {
      method: 'POST', credentials: 'omit', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${key}` }, body: JSON.stringify(activities),
    })
    if (response.ok) return ''
    if (response.status === 401) return 'The server does not accept the key. Create a new one under Integrations.'
    return `The server answered ${response.status}. The time is kept and sent again later.`
  } catch {
    return 'The server cannot be reached. The time is kept and sent again later.'
  }
}

async function start() {
  const { installation } = await chrome.storage.local.get('installation')
  // Two browsers may share a key; this keeps their totals apart.
  await chrome.storage.local.set({ current: null, installation: installation ?? crypto.randomUUID().slice(0, 8) })
  await chrome.alarms.create('tick', { periodInMinutes: 0.5 })
  await chrome.alarms.create('send', { periodInMinutes: 5 })
}

chrome.runtime.onInstalled.addListener(({ reason }) => {
  inTurn(start)
  if (reason === 'install') chrome.runtime.openOptionsPage()
})
chrome.runtime.onStartup.addListener(() => inTurn(start))
chrome.alarms.onAlarm.addListener(({ name }) => inTurn(name === 'send' ? send : tick))
chrome.tabs.onActivated.addListener(() => inTurn(tick))
chrome.tabs.onUpdated.addListener((_id, change) => { if (change.url || change.status === 'complete') inTurn(tick) })
chrome.windows.onFocusChanged.addListener(() => inTurn(tick))
chrome.idle.setDetectionInterval(IDLE_AFTER)
chrome.idle.onStateChanged.addListener(() => inTurn(tick))
chrome.action.onClicked.addListener(() => chrome.runtime.openOptionsPage())
chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message !== 'send') return false
  inTurn(send).then(() => reply(true))
  return true
})
