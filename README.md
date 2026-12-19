![Glass Compost](header.png)

# Glass Compost · elle.gls

![Drive it with Grok!](https://img.shields.io/badge/%E2%9C%A6-Drive%20it%20with%20Grok%21-6d28d9?style=for-the-badge&labelColor=b45309)

**Early-stage production — runs.**

A local workbench for reading, cutting, searching, and faxing your own AI chat logs, by Dani and Grok · ALICE_BOX ([alicebox.io](https://alicebox.io), [dani@alicebox.io](mailto:dani@alicebox.io)), shared as part of [me & grok](https://github.com/meandgrok).

![Glass Compost with the three demo logs and the balcony garden log open in the reader](screenshot.png)

![FIND searching all demo logs for "balcony"](screenshot-2.png)

Glass Compost is a cut room for a pile of chat logs. Each conversation is a
**log**. You place cuts on a log to split it into **trunks**. Each message is a
**branch** with a stable cite such as `OT-001.T02.B014`, and a long message can be
split into **leaves**. **FIND** searches every log by keyword, and the hits you
pick can be sealed as a **CXR** report (a markdown file) and **faxed** (copied)
to an out folder for other tools to pick up.

## Drive it with Grok!

Glass Compost can be driven by an AI agent. This started as an early
"Auto-Jack" workflow: an agent searches the logs, reads the turns around a hit,
cuts logs into trunks, and seals and faxes reports, while you do the reading
and deciding. Talk to your agent in chat ("find every place we talked about the
balcony garden", "cut that log where the topic changes", "fax me a report of
those hits") and it can do the work through the bench's local HTTP API and
command-line tools.

Grok is the agent this was built with, but it isn't tied to Grok: any AI agent
that can run commands or make HTTP requests on your computer can drive it the
same way. Unlike GTD, DATBOX and REPREQ, this bench does not yet have a Follow
button that moves your open page to what the agent touched. Reload the page to
see cuts and reports an agent made.

Start the bench first (`python run-standalone.py --no-open`). It listens on
`http://127.0.0.1:43182/`.

| What | How |
|---|---|
| Import chat logs | `python prod/import-logs.py conversations.json` |
| List logs | `GET /api/logs` (optional `?q=` filter) |
| Read one log | `GET /api/logs/<face_id>` |
| Search | `GET /api/find?q=garden` (`scope=forest` or `scope=log` with `face_id`, `turn=all` / `user` / `assistant`, `limit`, `offset`) |
| Read one hit | `GET /api/hit?face_id=<face_id>&seq=<n>` |
| Read around a hit | `GET /api/around?face_id=<face_id>&seq=<n>&before=2&after=2` |
| Cut a trunk | `POST /api/cut` with JSON `{"face_id": "...", "start_seq": 12, "title": "..."}` |
| Seal a CXR report | `POST /api/reports/seal` (see below) |
| List / read reports | `GET /api/reports`, `GET /api/reports/CXR-001` |
| Fax a report | `POST /api/reports/fax` with JSON `{"cxr": "CXR-001"}` |
| Look up a cite | `python prod/fetch-zip.py OT-001.T02.B014` (add `--json`) |

Seal examples:

```
# selected FIND hits
curl -X POST http://127.0.0.1:43182/api/reports/seal -H "Content-Type: application/json" \
  -d '{"kind":"find","keyword":"garden","units":[{"face_id":"<face_id>","seq":3}]}'

# one trunk, and fax it straight away
curl -X POST http://127.0.0.1:43182/api/reports/seal -H "Content-Type: application/json" \
  -d '{"kind":"trunk","face_id":"<face_id>","trunk_n":2,"fax":true}'

# a whole log
curl -X POST http://127.0.0.1:43182/api/reports/seal -H "Content-Type: application/json" \
  -d '{"kind":"log","face_id":"<face_id>"}'
```

Sealed reports are markdown files in `data/store/reports/`. Faxing copies a report
into `data/fax/`.

## How to import your own chat logs

Glass Compost reads logs from one SQLite database, `data/yard.db`. A fresh copy has
no logs, so the log list starts empty. The importer builds that database from a
ChatGPT data export.

1. **Get your export.** In ChatGPT, open **Settings → Data controls → Export
   data** and wait for the email. Download the `.zip` file. You do not need to unzip
   it. If you already unzipped it, look for `conversations.json`, or for split files
   named `conversations-000.json`, `conversations-001.json`, and so on.
2. **Import it** from the repository root. Any of these work:

   ```
   python prod/import-logs.py ~/Downloads/chatgpt-export.zip
   python prod/import-logs.py ~/Downloads/chatgpt-export/conversations.json
   python prod/import-logs.py ~/Downloads/chatgpt-export/
   ```

   A folder is read for `.json` and `.zip` files, including subfolders. You can pass
   several sources at once.
3. **Start the bench** with `python run-standalone.py`. Your logs appear in the
   **LOGS** list in lived order, numbered `OT-001`, `OT-002`, and so on.

To try it without your own logs, import the included demo (three made-up chats):

```
python prod/import-logs.py samples/demo-conversations.json --testament DEMO
```

Importer options:

- `--testament TAG` sets the log-code prefix. The default is `OT`.
- `--replace` re-imports logs that are already in the database, refreshing their
  messages. Without it, logs already imported are skipped, so you can import a
  newer export later and only new conversations are added.
- `--db PATH` writes a different database file.

What the importer reads:

- ChatGPT exports: each conversation's `mapping` tree, with its `title`,
  `conversation_id`, and `create_time`.
- One conversation per `.json` file in the same ChatGPT shape.
- A simple shape: `{"title": "...", "messages": [{"role": "user", "text": "...", "create_time": 1767225600}]}`.

Only user and assistant turns that contain text are kept, in time order. System
and tool turns, and messages that are only images or files, are left out. Other
chat services' export formats are not supported yet unless you convert them to
one of the shapes above. Zip files are only read, never unpacked to disk, and
zip entries with absolute or parent (`..`) paths are ignored.

Your chat logs and cuts stay on your computer. `data/` is ignored by git.

## Using the cut room

- **LOGS**: pick a log, then use **Cut** on a message to start a new trunk there.
  Click a chip such as `OT-001.T02.B014` to copy it.
- **✂** splits a message into leaves on blank-line paragraphs. **↺** undoes leaf
  cuts.
- Mark messages or leaves as important, moderate, or don't-care, tag them, and
  mark turns as parsed. **hide ↓** hides don't-care rows.
- **cut done** marks a log as finished.
- Give a log a working title and note by clicking its title.
- **FIND**: search every log or just the open one, filter by user or assistant
  turns, check hits, and **seal CXR**. Tick **fax to shards after seal** to fax
  it too.
- **CXR**: open sealed reports, copy their chips, or **fax to shards**.
- **export** on a log seals the whole log as a CXR.
- Looks: **classic** (dark or light) or **terminal** phosphor, with **BIOS**,
  **GRN**, **RED**, and **AMB** house colors in terminal mode.

## Quick start

Python 3.9 or newer. Everything uses the Python standard library, so nothing
needs to be installed.

```
python prod/import-logs.py samples/demo-conversations.json --testament DEMO
python run-standalone.py
```

This starts the server and opens [http://127.0.0.1:43182/](http://127.0.0.1:43182/)
in your browser. Use `python run-standalone.py --no-open` to start it without a
browser, and press Ctrl+C to stop. On Windows, `run.bat` does the same thing.

- `GLASS_COMPOST_PORT` sets a port other than 43182.
- The server listens on `127.0.0.1` only. Set `GLASS_COMPOST_HOST=0.0.0.0` to share
  it on your local network. If you do, set `GLASS_COMPOST_LAN_PASS` (or put it in
  `data-root.local`) so other devices must enter a passphrase.

## Where data lives

| Path | What it is |
|---|---|
| `data/yard.db` | your imported chat logs (made by `prod/import-logs.py`) |
| `data/store/bench.db` | your cuts, leaves, tags, marks, and titles |
| `data/store/reports/` | sealed CXR reports (markdown) |
| `data/fax/` | faxed copies of reports |

Each of these can be pointed elsewhere with an environment variable or a
`data-root.local` file in the repository root: `GLASS_COMPOST_YARD_DB`,
`GLASS_COMPOST_STORE`, and `GLASS_COMPOST_FAX_DIR`.

The shared theme loader is looked up in a parent `.mypi/skins` folder first if one
exists, then in the bundled `prod/bench_sys/vendor/skins` copy. A standalone clone
does not create a `.mypi/` folder.

## Current condition

Early-stage production — runs. Importing ChatGPT exports, browsing logs, cutting
trunks and leaves, FIND, sealing and faxing CXR reports, and cite lookup all
work. There is no Follow mode for agents yet, and only ChatGPT-style exports can
be imported. The scene-pass proposals that suggest trunk cuts are part of the
bench, but this copy ships with none, so none appear unless they are added to
the database.

## Layout

| Path | What it is |
|---|---|
| `header.png` | README header banner |
| `run-standalone.py` | starts the server and opens it in the browser |
| `run.bat` | Windows launcher that calls `run-standalone.py` |
| `rom.manifest` | Pocket ROM manifest (port 43182) |
| `samples/demo-conversations.json` | three made-up demo chats |
| `prod/import-logs.py` | imports chat exports into `data/yard.db` |
| `prod/fetch-zip.py` | looks up a cite such as `OT-001.T02.B014` |
| `prod/run-in-deck-host.py` | launcher for use inside a ROM deck host |
| `prod/run-bench.bat` | Windows launcher that runs the server directly |
| `prod/bench_sys/server.py` | local HTTP server and cut-room API |
| `prod/bench_sys/fax_mouth.py` | FIND search, CXR sealing, and faxing |
| `prod/bench_sys/data_root.py` | data folder settings |
| `prod/bench_sys/lan_gate.py` | optional passphrase gate for local-network visitors |
| `prod/bench_sys/index.html`, `app.js`, `app.css` | the cut-room page |
| `prod/bench_sys/vendor/skins/` | bundled shared theme loader |
