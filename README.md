# GST bill reminder agent

Reminds clients on WhatsApp to send last month's bills, so GSTR-1 and GSTR-3B are filed on time.
No third-party Python packages.

## How it decides
1. **Code** blocks: no opt-in, bills already received, already tried today, too soon, over 4 reminders.
2. **LLM** (through OmniRoute) chooses `send`/`wait` and `gentle`/`urgent`.
3. **Safety net**: within 3 days of a due date it always sends. If the model is down, a fixed schedule runs.

The model never sees names or phone numbers.

## Files
| Path | What it does | Edit when |
|---|---|---|
| `src/gst_reminder/config.py` | reads `.env` | adding a setting |
| `src/gst_reminder/calendar_rules.py` | periods and due dates | a due date is extended |
| `src/gst_reminder/db.py` | SQLite storage, CSV import | adding client fields |
| `src/gst_reminder/llm.py` | prompt and model call | changing how it decides |
| `src/gst_reminder/whatsapp.py` | Cloud API call | changing message format |
| `src/gst_reminder/agent.py` | rules and main loop | changing limits |
| `src/gst_reminder/dashboard.py` | web page | changing the dashboard |
| `src/gst_reminder/cli.py` | commands | adding a command |
| `tests/` | checks | every new rule |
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
Phone format is `91` + 10 digits. Set `opt_in` to `yes` only if the client agreed to get WhatsApp messages.
Import adds or updates clients; it does not delete them.

## 3. Connect OmniRoute
OmniRoute needs Node.js. In a second terminal:
```bash
npm install -g omniroute
omniroute
```
Open http://localhost:20128, connect at least two providers, and copy an API key into `LLM_API_KEY` if it asks for one.
OmniRoute is a router, not a model: the model is local only if you connect a local one (for example Ollama).
If you see `model unavailable`, the agent is using the fixed schedule.

## 4. Connect WhatsApp
1. At https://developers.facebook.com create a Business app and add WhatsApp.
2. Meta gives a free test number that can message up to 5 verified recipients.
3. In WhatsApp Manager create two templates, category **Utility**, language **English** (`en`):

`gst_bills_reminder`
> Hello {{1}}, please share your GST bills for {{2}}. We need them to file your {{3}} by {{4}}. Thank you from {{5}} accounts team.

`gst_bills_urgent`
> Hello {{1}}, your GST bills for {{2}} are still pending. Please send them today so we can file {{3}} by {{4}}. Regards from {{5}} accounts team.

4. After approval, fill the `WHATSAPP_*` values and `FIRM_NAME` in `.env`.
5. Import only your own verified number, run a dry run, then set `DRY_RUN=false` and `uv run gst-reminder run`.

The temporary token expires quickly; create a permanent system-user token for daily use.
`sent` means WhatsApp accepted the message, not that it was delivered or read.

## 5. Run it daily (11:00)
The computer must be on, with OmniRoute running.

- **Windows:** Task Scheduler > Create Basic Task > Daily 11:00 > Start a program.
  Program: full path to `uv.exe` (`where.exe uv`). Arguments: `run gst-reminder run`. Start in: the project folder.
- **Mac/Linux:** `crontab -e`, then
  `0 11 * * * cd /full/path/gst-reminder && /full/path/uv run gst-reminder run >> data/run.log 2>&1`
  (find the path with `which uv`; this assumes the computer is on India time).

## Daily routine
Double-click `start-dashboard.bat` (Windows) or `start-dashboard.command` (Mac). Pick the bills month,
tick **Bills received**, add or delete clients. Keep the black window open while using it.

Send yourself a real test message with `uv run gst-reminder test-send 91XXXXXXXXXX`.

## Not included yet
Delivery/read receipts and auto-detecting received bills (both need a public webhook), IFF reminders,
and state-wise 24th due date for quarterly GSTR-3B.
