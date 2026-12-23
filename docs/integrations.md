# Integrations

Nothing is collected before you connect it on the Integrations page. You choose permissions there, can turn off automatic sync, and can disconnect with or without deleting what was collected.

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

## Google: Calendar and Gmail

1. In https://console.cloud.google.com create a project and enable the **Google Calendar API** and the **Gmail API**.
2. Under Google Auth Platform → Audience choose the **Personal** user type if it is offered. It works only for the Google account that owns the project, which is exactly this case, and needs no verification. With **External** in testing mode, access expires after 7 days and you would have to connect again every week.
3. Create an OAuth client of type *Web application*. Redirect URI: `PUBLIC_URL/integrations/callback/google`. Google accepts `http://` only for localhost.
4. Put the values into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, then run `make up`.

Calendar is read-only. Gmail uses the metadata permission: sender, recipient, subject and time. The text of messages cannot be read with it.

Reference: https://support.google.com/cloud/answer/15549945

## Email over IMAP

For any other mailbox: server, user name and an **app password**. Headers only, folders are opened read-only, and the password is stored encrypted.

## Google searches and browser history

Normal Google OAuth gives **no access to search or Chrome history**. Google's Data Portability API can export My Activity, but only for accounts in the European Economic Area, Switzerland and the United Kingdom, so it does not work for an account from Uzbekistan ([supported regions](https://support.google.com/accounts/answer/14452558)).

What works everywhere is exporting it yourself: https://takeout.google.com → My Activity (**JSON** format) or Chrome → upload the file on the Integrations page. Importing the same period again adds nothing twice. The uploaded file is deleted after reading. A visit has a time but no duration, and none is invented.

Google can also repeat an export every two months, but you still upload it by hand.

## Adding a provider

Add a file in `backend/apps/integrations/providers/`, subclass `Provider`, list its permissions and sync steps, and register it. The Integrations page, scheduling, history, token refresh and disconnecting work without further changes.
