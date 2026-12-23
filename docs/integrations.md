# Integrations

Nothing is collected before you connect it on the Integrations page. You choose permissions there, can turn off automatic sync, and can disconnect with or without deleting what was collected.

## Several accounts

Every service can be connected any number of times, once per account. Each account has its own name, permissions, schedule, errors and disconnect button. Activity, Tasks, GitHub and the sync history can be filtered by account.

- **Adding a second GitHub or Google account:** the provider uses the account that your browser is signed in to. Google lets you choose. For GitHub, switch to the other account on github.com first.
- **Nothing counts twice.** A repository, commit or meeting that two accounts see is stored once and shows both names.
- **Disconnecting** deletes the stored access and keeps the history. Connecting the same account again continues it. *Delete history* removes everything that no other account reported.
- **GitHub streak:** a contribution from any account keeps the combined streak, and each account also shows its own. GitHub gives only a number per day, so a commit that GitHub itself credits to two of your accounts, for example through `Co-authored-by`, counts in both.

## Connecting with OAuth

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as django-api
  participant P as Provider
  participant W as celery-worker
  B->>A: authorize (chosen permissions)
  A->>A: store hashed one-time state, PKCE verifier
  A-->>B: provider address
  B->>P: you approve
  P-->>B: back to /integrations/callback/… with a code
  B->>A: code and state
  A->>P: exchange code, using the client secret
  A->>A: encrypt and store tokens
  A->>W: first sync
  W->>P: read data, refresh tokens when needed
```

## GitHub

1. Open https://github.com/settings/developers → OAuth Apps → New OAuth App.
2. Homepage: your `PUBLIC_URL`. Callback: `PUBLIC_URL/integrations/callback/github`.
3. Put the id and a new secret into `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`, then run `make up`.

Read: profile, repositories, commits, issues, pull requests, stars and the contribution calendar.

- GitHub has **no read-only permission for private repositories**. The `repo` permission also allows writing. MyLife OS never writes, but the permission is optional and off by default. Without it, private work still counts in the calendar if your GitHub profile shows private contributions.
- The calendar and streak are GitHub's own numbers by GitHub's own rules, for example commits count on the default branch only.

## Google: Calendar, Gmail and Tasks

1. In https://console.cloud.google.com create a project and enable the **Google Calendar API**, the **Gmail API** and the **Google Tasks API**.
2. Under Google Auth Platform → Audience choose the user type. It decides how many accounts you can connect:

   | User type | Accounts | Note |
   |---|---|---|
   | **External**, published (*In production*) | Any, up to 100 | Google shows an "unverified app" warning once per account; continue through *Advanced*. **Choose this for several accounts** |
   | External, *Testing* | Only listed test users | Access expires after 7 days |
   | **Personal** | Only the one that owns the project | No warning. The type cannot be changed later, so several accounts then need a new project |

3. Create an OAuth client of type *Web application*. Redirect URI: `PUBLIC_URL/integrations/callback/google`. Google accepts `http://` only for localhost.
4. Put the values into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, then run `make up`.

Calendar and Tasks are read-only. Gmail uses the metadata permission: sender, recipient, subject and time. The text of messages cannot be read with it. An account that was connected before Google Tasks existed here needs *Change access* once to allow it. Google keeps only a date for a task, never a time.

Reference: https://support.google.com/cloud/answer/15549945

## Email over IMAP

For any other mailbox, as many as you like: server, user name and an **app password**. Headers only, folders are opened read-only, and the password is stored encrypted.

## Tasks from Google Tasks and Notion

Imported tasks appear under Tasks and in the plan of their day, with a link to the original. They are copied one way: MyLife OS never writes to Google or Notion.

- The newer change wins. A task you complete here stays completed here until it is edited there.
- A task you delete here does not come back. An open task deleted there disappears here; completed ones stay.
- The first sync brings open tasks and those completed in the last 30 days.

## Notion

1. At https://app.notion.com/developers/connections create a **personal access token** with the Notion API capability. It sees what you see and works for at most a year. An internal connection also works, but sees only the pages you add it to.
2. Enter it on the Integrations page, then press *Choose tasks* and select the databases that hold tasks. Any database with a status or a checkbox can.

Pages you create or edit go to the timeline, 30 days back at first. Notion reports only the last edit, so a page has at most one edit per day. In a shared database, tasks assigned to somebody else are left out; this needs a personal token, because an internal connection does not know who you are.

## WakaTime

Install the plugin in your editor as WakaTime describes. Then create an **OAuth token** for your own account at https://wakatime.com/api#authentication with the `read_heartbeats` scope. The plugin's API key (`waka_…`) can only send data.

The timeline gets one entry per project and day with the time WakaTime measured. A WakaTime project with the name of one of your projects, or of its linked repository, is assigned to it. The first sync asks for 30 days and stops where your WakaTime plan ends, which is one week on the free plan.

## Webhook and API keys

Anything that can send an HTTP request can add to the timeline: iPhone Shortcuts, Tasker, a script, another service. Create a key per device on the Integrations page. It is shown once, only its hash is stored, and it can do nothing except add activities.

```bash
curl https://life.example.com/api/v1/integrations/incoming/ \
  -H "Authorization: Bearer mlo_…" -H "Content-Type: application/json" \
  -d '{"title": "Gym", "duration_seconds": 3600, "category": "Sport"}'
```

| Field | |
|---|---|
| `title` | Required |
| `description`, `category`, `tags`, `url` | Optional |
| `type` | `general` (default), `work`, `study`, `meeting`, `note`, `coding`, `document`, `page_visit` |
| `occurred_at` | ISO 8601. Now when left out; your timezone when it has no offset |
| `duration_seconds` | Only when it was measured |
| `project` | Name of a project or of its linked repository |
| `id` | Your own id. Sending it again updates that activity instead of adding one |

Send a list to add up to 500 at once. Tools that cannot set `Authorization` can use `X-Api-Key`. Keys are not accepted in the address, because addresses end up in log files.

**iPhone Shortcuts:** *Get Contents of URL* with the address, method POST, the header `Authorization` with `Bearer mlo_…`, and a JSON body with `title`.

## Browser extension

It measures the time on sites **you** allow, in Chrome, Edge, Brave and other Chromium browsers from version 120. Download it on the Integrations page, unpack it, and load the folder at `chrome://extensions` with Developer mode on. Then enter your server address and a key, and add sites.

- The browser asks for each site and hides all others from the extension. Your server receives the site's name and the seconds, never the page or its address.
- Time counts while the site is in the front window and you use the computer. After two minutes without keyboard or mouse it stops, unless the tab plays sound. Sleep, a locked screen and incognito windows never count.
- Without a connection the time is kept for 14 days and sent later. Nothing counts twice.
- Loaded this way, it does not update by itself: download it again after an update of MyLife OS that changes it.

Times from different sources can overlap: an hour of coding on GitHub in the browser during a calendar event appears in each. They are shown as measured and not subtracted from each other.

## Google searches and browser history

Normal Google OAuth gives **no access to search or Chrome history**. Google's Data Portability API can export My Activity, but only for accounts in the European Economic Area, Switzerland and the United Kingdom, so it does not work for an account from Uzbekistan ([supported regions](https://support.google.com/accounts/answer/14452558)).

What works everywhere is exporting it yourself: https://takeout.google.com → My Activity (**JSON** format) or Chrome → upload the file on the Integrations page. Importing the same period again adds nothing twice. The uploaded file is deleted after reading. A visit has a time but no duration, and none is invented.

Google can also repeat an export every two months, but you still upload it by hand.

## Adding a provider

Add a file in `backend/apps/integrations/providers/`, subclass `Provider`, choose how it connects (`oauth`, `credentials`, `token` or `generated`), list its permissions and sync steps, and register it. The Integrations page, several accounts, scheduling, history, token refresh and disconnecting work without further changes. Pass the `connection` to `ingest`, so that every record knows its account. A service with tasks hands them to `remote_tasks.apply`.
