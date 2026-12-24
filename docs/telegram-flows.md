# Telegram bot

The bot is a client of the API and holds no rules of its own. Conversation state is in Redis for 24 hours. It answers only in private chats and only linked people.

## Linking

```mermaid
sequenceDiagram
  participant W as Web
  participant A as API
  participant T as Bot
  W->>A: Link Telegram
  A-->>W: one-time code and t.me link
  W->>T: /start CODE
  T->>A: code and Telegram id
  A-->>T: linked
```

The code works once and expires after a few minutes. Anyone else who writes to the bot is told how to link and sees no data.

## Commands

| Command | Shows |
|---|---|
| `/dashboard` | The day in numbers, deadlines |
| `/today` | Plan and tasks, tap to complete |
| `/plan` | Today, tomorrow, this week, next week |
| `/habits` | Checklist with +1, +5, +10 for quantities |
| `/prayers` | Times, on time, late, missed, qazo, month statistics |
| `/github` | Contributions, streak, repositories; all accounts together or one of them |
| `/projects` | Progress and notes |
| `/activity` | Timeline, add an entry |
| `/reports` | Create and receive PDFs |
| `/save` | Save photos, videos and files, see below |
| `/files` | Saved files. `/files word` searches |
| `/accounts` | Connected accounts, their last sync and problems, sync all |
| `/settings` | **Uptime**, notifications and their times, test message |
| `/cancel` | Leave the current step |

## Planning

```mermaid
stateDiagram-v2
  [*] --> Plan: /plan or the evening message
  Plan --> Items: Add items
  Items --> Items: one line per item, "09:00-10:30 Write tests"
  Items --> Plan: Finished
  Plan --> Guided: Step by step
  Guided --> Guided: answer or skip each section
  Guided --> Plan: Finish
  Plan --> Sections: add, edit, reorder, delete
  Sections --> Plan
  Plan --> Templates: use or save
  Templates --> Plan
```

No section is mandatory. A new plan already holds the tasks that are due on that day.

## Saving files

Three ways, for photos, videos, voice and video messages, music, stickers and documents:

- `/save`, then any number of files, then **Done**.
- A file or an album with `/save` as its caption. Text after the command becomes the note.
- `/save` as a reply to a file that is already in the chat.

A file that comes without `/save` is not stored; the bot asks first.

```mermaid
sequenceDiagram
  participant Y as You
  participant T as Bot
  participant A as API
  participant W as Worker
  Y->>T: /save and a video
  T-->>Y: ⏳ Saving…
  T->>A: file id, name, size, note
  A->>W: job
  W->>W: fetches the file from Telegram
  W-->>Y: edits the message: ✅ Saved, or ⚠️ Not saved and why
```

The same file sent twice is stored once. `/files` opens a file, sends it back, renames, moves and deletes it. The web page has the same files.

## Files over 20 MB

Telegram's own server gives bots files up to [20 MB](https://core.telegram.org/bots/api#getfile). The bot says so at once when a file is larger. Such files can be uploaded on the Files page, or you can run [your own Bot API server](https://core.telegram.org/bots/api#using-a-local-bot-api-server), which has no such limit. `FILES_MAX_MB` still applies.

1. Create an application at https://my.telegram.org, "API development tools". Put its values into `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` in `.env`.
2. Append `:docker-compose.telegram-api.yml` to `COMPOSE_FILE` in `.env`.
3. Stop the bot and sign it out of Telegram's server. It cannot sign in there again for 10 minutes.
   ```sh
   docker compose stop telegram-bot celery-worker
   curl "https://api.telegram.org/bot<TOKEN>/logOut"
   ```
4. `make up`

To go back, call `logOut` on the own server, remove the two changes and run `make up`:
`docker compose exec telegram-bot python -c "import os, urllib.request as r; print(r.urlopen('http://telegram-api:8081/bot' + os.environ['TELEGRAM_BOT_TOKEN'] + '/logOut').read())"`

## Messages the bot starts

| Message | Default | Buttons |
|---|---|---|
| Morning plan | 07:00 | Today |
| Plan tomorrow | 21:00 | Plan |
| Daily review | 22:00 | Review: done, tomorrow or missed for each item, a rating, a note |
| Habit reminder | The time of the habit | Done |
| Prayer reminder | Off. At the time or up to 60 minutes before | Completed |
| Report ready, backup result, broken connection | On | Download for reports |

Times are in your timezone. Each message goes out once. The Celery worker sends them, so they do not depend on the bot process.

## Polling and webhook

`BOT_MODE=polling` needs no public address and is the default. `BOT_MODE=webhook` needs an `https://` `PUBLIC_URL`; Telegram then calls `/telegram/webhook`, and requests without the secret are refused. With HTTPS the menu also gets a button that opens the dashboard inside Telegram and signs you in.
