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
