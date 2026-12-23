import { localDay, siteName } from './tracker.js'

const $ = (id) => document.getElementById(id)
const pattern = (site) => `*://*.${site}/*`

const readable = (ms) => {
  const minutes = Math.round(ms / 60_000)
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

function show(id, text, isProblem = false) {
  $(id).textContent = text
  $(id).className = isProblem ? 'problem' : ''
}

async function render() {
  const { sites = [], totals = {}, problem, sentAt } = await chrome.storage.local.get(['sites', 'totals', 'problem', 'sentAt'])
  const today = localDay(Date.now())
  $('sites').replaceChildren(...sites.map((site) => {
    const row = document.createElement('li')
    const name = Object.assign(document.createElement('span'), { textContent: site })
    const spent = Object.assign(document.createElement('span'), { textContent: `${readable(totals[`${today}:${site}`]?.spent ?? 0)} today` })
    const remove = Object.assign(document.createElement('button'), { textContent: 'Remove', ariaLabel: `Remove ${site}` })
    remove.addEventListener('click', () => removeSite(site))
    row.append(name, spent, remove)
    return row
  }))
  if (problem) show('connection-status', problem, true)
  else if (sentAt) show('connection-status', `Connected. Last sent ${new Date(sentAt).toLocaleString()}.`)
}

async function removeSite(site) {
  const { sites = [] } = await chrome.storage.local.get('sites')
  await chrome.storage.local.set({ sites: sites.filter((s) => s !== site) })
  await chrome.permissions.remove({ origins: [pattern(site)] }).catch(() => {}) // refused when the server needs it
}

$('add').addEventListener('submit', async (event) => {
  event.preventDefault()
  const site = siteName($('site').value)
  if (!site) return show('site-status', 'Enter a site such as github.com.', true)
  // The browser itself asks, and hides every other site from this extension.
  if (!(await chrome.permissions.request({ origins: [pattern(site)] }))) return show('site-status', `${site} was not allowed.`, true)
  const { sites = [] } = await chrome.storage.local.get('sites')
  await chrome.storage.local.set({ sites: [...new Set([...sites, site])].sort() })
  $('site').value = ''
  show('site-status', '')
})

$('connection').addEventListener('submit', async (event) => {
  event.preventDefault()
  const { origin, protocol, hostname } = new URL($('server').value)
  if (protocol !== 'https:' && !['localhost', '127.0.0.1'].includes(hostname)) return show('connection-status', 'Use an https:// address, or the key could be read on the way.', true)
  if (!(await chrome.permissions.request({ origins: [`${protocol}//${hostname}/*`] }))) return show('connection-status', 'Without this permission nothing can be sent.', true)
  const key = $('key').value.trim()
  show('connection-status', 'Testing…')
  try {
    const response = await fetch(`${origin}/api/v1/integrations/incoming/`, {
      method: 'POST', credentials: 'omit', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${key}` }, body: '[]',
    })
    if (!response.ok) return show('connection-status', response.status === 401 ? 'The server does not accept this key.' : `The server answered ${response.status}. Is the address right?`, true)
  } catch {
    return show('connection-status', 'The server cannot be reached.', true)
  }
  await chrome.storage.local.set({ server: origin, key, problem: '' })
  show('connection-status', 'Connected.')
  await chrome.runtime.sendMessage('send')
})

const { server = '', key = '' } = await chrome.storage.local.get(['server', 'key'])
$('server').value = server
$('key').value = key
chrome.storage.onChanged.addListener(render)
await render()
