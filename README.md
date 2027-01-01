# GST bill reminder agent

Reminds clients on WhatsApp to send last month's bills, so GSTR-1 and GSTR-3B are filed on time.
No third-party Python packages.

## How it decides
1. **Code** blocks: no opt-in, bills already received, already tried today, too soon, over 4 reminders.
2. **LLM** (Groq, with OpenRouter as backup) chooses `send`/`wait` and `gentle`/`urgent`.
3. **Safety net**: within 3 days of a due date it always sends. If the model is down, a fixed schedule runs.

The model never sees names or phone numbers.

## Files
| Path | What it does | Edit when |
|---|---|---|
| `src/gst_reminder/config.py` | reads `.env` | adding a setting |
| `src/gst_reminder/calendar_rules.py` | periods and due dates | a due date is extended |
| `src/gst_reminder/db.py` | SQLite storage, CSV import | adding client fields |
| `src/gst_reminder/llm.py` | prompt, main and backup model | changing how it decides |
| `src/gst_reminder/whatsapp.py` | Cloud API call | changing message format |
| `src/gst_reminder/agent.py` | rules and main loop | changing limits |
| `src/gst_reminder/dashboard.py` | web page | changing the dashboard |
| `src/gst_reminder/cli.py` | commands | adding a command |
| `tests/` | checks | every new rule |
| `scripts/preview-message.ps1` | preview the wording on a test phone | the template wording changes |
| `start-dashboard.bat` / `.command` | open the dashboard | rarely |
| `data/` | your CSV and database (not in git) | back it up weekly |
| `.env` | secrets (not in git) | never share |
| `.cursor/rules/project.mdc` | instructions for Cursor's AI | your conventions change |

## 1. Set up in Cursor
1. Install uv: https://docs.astral.sh/uv/getting-started/installation/
2. Unzip, then in Cursor: **File > Open Folder > gst-reminder** (open this folder, not its parent).
3. Open the terminal (Ctrl+` ) and run:

```bash
uv sync
git init
```

4. Press Ctrl+Shift+P, choose **Python: Select Interpreter**, pick `.venv`.
5. Copy the settings file: `cp .env.example .env` (same command in PowerShell).

Do not run `uv init`; the project already exists. Commit `uv.lock`. Never create `requirements.txt` or use `pip`.

## 2. Try it safely (nothing is sent)
```bash
uv run python -m unittest discover -s tests
uv run gst-reminder import data/clients.example.csv
uv run gst-reminder run --date 2027-01-05
uv run gst-reminder dashboard --date 2027-01-05
```
Open http://127.0.0.1:8000 (drop `--date` for real use). For real clients, copy the example to `data/clients.csv`, edit, and import it.
Phone format is `91` + 10 digits. The CSV columns are `code,name,contact,phone,filing,opt_in` (`name` is the company). Set `opt_in` to `yes` only if the client agreed to get WhatsApp messages.
Import adds or updates clients; it does not delete them.

## 3. Connect the models
No extra software needs to run. Get a free key from https://console.groq.com/keys and one from
https://openrouter.ai/keys, then set in `.env`:

```
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=
LLM_MODEL=openai/gpt-oss-20b
LLM_BACKUP_BASE_URL=https://openrouter.ai/api/v1
LLM_BACKUP_API_KEY=
LLM_BACKUP_MODEL=openrouter/free
```

Test with `uv run gst-reminder test-llm`. A `main model failed` line means the backup was used.
`401` means a wrong key; `429` means a free limit was reached. If both fail, a fixed schedule runs.

## 4. Connect WhatsApp
1. At https://developers.facebook.com create a Business app, add WhatsApp and add your business number.
2. Put the permanent system-user token and phone number ID in `.env`, with `FIRM_NAME`.
3. Register the number once (`POST /<phone number id>/register` with a 6-digit PIN) and add a payment method.
4. In WhatsApp Manager create two **Utility** templates, language **English** (`en`):

`gst_bills_reminder`
```
Dear {{1}},

This is a gentle reminder to share your GST bills and invoices for {{2}}. We need them to prepare and file your {{3}}, which is due on {{4}}.

Kindly send the documents at your earliest convenience. If you have already shared them, please ignore this message.

Regards,
{{5}} Accounts Team
```

`gst_bills_urgent`
```
Dear {{1}},

Your GST bills and invoices for {{2}} are still pending. To file your {{3}} on time, by {{4}}, we request you to send them today and avoid late fees.

If you have already shared them, please ignore this message.

Regards,
{{5}} Accounts Team
```

`{{1}}` is the client's name and `{{2}}` is the company with the month. Replies to the API number are not
read by this project, so add a line to both templates telling clients where to send bills.

## Testing, in this order
| Step | Command | Sends a message? | Use it when |
|---|---|---|---|
| Code | `uv run python -m unittest discover -s tests` | No | after any code change |
| Models | `uv run gst-reminder test-llm` | No | after changing model keys |
| Rules | `uv run gst-reminder run --date 2027-01-05` (`DRY_RUN=true`) | No | to see who would be reminded |
| Wording | `powershell -ExecutionPolicy Bypass -File .\scripts\preview-message.ps1 -To 91XXXXXXXXXX` | Yes, plain text | templates still in review, or trying new wording |
| Template | `uv run gst-reminder test-send 91XXXXXXXXXX` | Yes, real template | once templates are approved |

For the wording preview (Windows), your test phone must first send "Hi" to the business number. It is only
a preview: it does not show the template's buttons and is not recorded on the dashboard. Keep its wording
in step with your templates.

Then set `DRY_RUN=false`, keep only your own number as a client, and run `uv run gst-reminder run`
between 10:00 and 19:00 in a month when a return is due.
`sent` means WhatsApp accepted the message, not that it was delivered or read.

## New Windows computer (quick setup)
Copy the project folder (without `.venv`), add `.env` (and `data/gst.db` for existing clients),
then double-click `setup.bat`. Answer `y` on **one computer only**: each computer has its own
database, so two senders would remind clients twice or after their bills were received.
This does the steps in section 5 for you.

## 5. Run it daily (11:00)
The computer must be on and connected to the internet.

- **Windows:** Task Scheduler > Create Basic Task > Daily 11:00 > Start a program.
  Program: full path to `uv.exe` (`where.exe uv`). Arguments: `run gst-reminder run`. Start in: the project folder.
- **Mac/Linux:** `crontab -e`, then
  `0 11 * * * cd /full/path/gst-reminder && /full/path/uv run gst-reminder run >> data/run.log 2>&1`
  (find the path with `which uv`; this assumes the computer is on India time).

## Daily routine
Double-click `start-dashboard.bat` (Windows) or `start-dashboard.command` (Mac).
Choose the bills month and year, tick **Bills received**, and add, edit or delete clients.
**Send now** and **Send to all pending** send without asking the model or waiting for the gap between
reminders. They still skip received bills and anyone already messaged today, work only while that
month's return is due, and send real messages only between 10:00 and 19:00.
Click an underlined heading to sort. Use one row per company; one person can have several rows.
Only add clients who agreed to receive WhatsApp messages.

Quarterly means the GST (QRMP) quarters: Apr-Jun, Jul-Sep, Oct-Dec and Jan-Mar. Reminders for them run
automatically in the month after the quarter ends.

## Not included yet
Delivery/read receipts and auto-detecting received bills (both need a public webhook), IFF reminders,
and state-wise 24th due date for quarterly GSTR-3B.
