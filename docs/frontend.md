# Web dashboard

| Address | Page |
|---|---|
| `/` | Overview: the day on a time line, numbers, tasks, habits, streaks, deadlines, trends |
| `/planning` | Day and week plans, sections, templates, review, daily summaries |
| `/tasks` | Lists by due date, recurring rules |
| `/habits` | Checklist, history calendar, goals |
| `/prayers` | Times, records, streaks, statistics, qazo |
| `/projects`, `/projects/:id` | Progress, tasks, milestones, repositories, notes |
| `/github` | Numbers together and per account, contribution calendar, commits, pull requests, issues, stars |
| `/activity` | Timeline with filters |
| `/reports` | PDF reports and schedule |
| `/files` | File manager: folders, search, preview, upload, move, delete |
| `/integrations`, `/integrations/callback/:provider` | Accounts, permissions, imports, sync history |
| `/settings/:tab` | `profile`, `notifications`, `prayers`, `system` (running time), `backups`, `log` |

## Structure

```
src/api/         typed client; schema.d.ts is generated from docs/openapi.yml
src/components/  building blocks: ui/ controls, layout, charts, shell
src/features/    parts that several pages share, by domain
src/lib/         session, dates, forms, theme
src/pages/       one file per page, loaded when opened
extension/       the browser extension: plain JavaScript, no build step
```

- **Server state** lives in TanStack Query. After any write, `useAction` refreshes what is on screen, because domains feed each other: a finished task changes the plan, the timeline and the charts.
- **Forms** use React Hook Form and Zod through `useApiForm`. Field errors from the API appear next to their fields.
- **Every list** goes through `Loaded`, which shows loading, error with retry, and data. Empty lists say what to do next. Deleting always asks first.
- **Colours** are CSS variables in `src/index.css` with separate light and dark values. Charts use one hue, offer a table view and never rely on colour alone.
- **Dates** from the API are plain days in your timezone. Use `src/lib/dates.ts`, never `new Date('2026-01-01')`, which shifts with the browser's timezone.
- **The browser extension** is packed into `/mylifeos-extension.zip` by `extension-zip.ts`, in development and in the build. Its time keeping is in `tracker.js`, without browser APIs, and has tests.
- **No secrets** reach the browser. The only environment variable is the development proxy address.
