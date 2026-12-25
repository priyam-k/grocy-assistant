# Pantry: a family chat assistant for Grocy

A mobile-first chat page where someone types, talks or sends a receipt photo, and Claude reads and
updates a self-hosted [Grocy](https://grocy.info) for them.

## How it works

- `app/main.py`: FastAPI. Serves the page and streams each assistant turn over SSE.
- `app/agent.py`: manual tool-use loop on the Anthropic Messages API (streaming, prompt caching).
- `app/tools/`: the tools, thin wrappers over Grocy's REST API, one module per area (`products`,
  `stock`, `shopping`, `recipes`, `household`, `widgets`) on top of `base.py`. A tool is a `Tool(...)`
  entry in its area's `TOOLS` list plus methods on that area's class: `r_<name>` for a read, or
  `p_<name>` (plan) and the `x_<op>` its actions name (execute).
- `app/extras.py`: tools read from `data/tools.yaml` (see "Adding your own tools").
- `app/grocy_guide.md`: reference text about Grocy's own features, returned by the `grocy_help`
  tool so the assistant can answer "can Grocy do X" and "where do I find Y".
- `app/grocy.py`: Grocy client and a cached copy of products, units, locations and stores.
- `app/db.py`: SQLite in `data/` for conversations, what the UI shows, and usage counts.
- `static/`: plain HTML/CSS/JS, no build step. The script is split into browser modules: `app.js`
  starts the page and imports `core`, `render`, `widgets`, `net`, `photos`, `voice`, `composer`,
  `menu`, `chats` and `look`.

Things worth knowing before changing it:

- **Stock changes need a tap.** Tools marked `gated` are turned into a list of readable actions and
  held until the user confirms the card. Shopping list, meal plan, chore and task tools run
  immediately. This is enforced in `agent.py`, not left to the model.
- **History is append-only and the system prompt is frozen per conversation.** Current Claude models
  reject a conversation whose earlier turns, tools or system prompt changed. The product catalog is
  therefore snapshotted when a conversation starts. After a deploy that changes the prompt or tools,
  old conversations drop their thinking blocks once and carry on.
- **No deletes of master data.** The assistant can create and edit products, units, locations and
  stores, but cannot delete them.
- **Shopping lists page.** `/lists` (in the menu) shows every shopping list as a tile with rows that
  can be ticked. A search box finds items or lists, a switch shows what is still to buy, everything
  or what is ticked, and one chip per list narrows the page to the lists picked. The choices are
  remembered on the device. Each list has an "Add an item" box ("milk" or "2 milk": a product when
  the name matches one exactly, otherwise free text) and each row a ✕ that removes it.
- **The overview stays.** Home's panels are not replaced by a conversation: they sit above it, one
  scroll up, and refresh after every reply.
- **Addresses.** `/` is home (the overview, and where a new chat starts); every chat has its own
  address, `/c/<id>`, so a refresh stays on the same chat and the back button works. A chat only
  opens for the person it belongs to.

## Configuration

Copy `.env.example` to `.env` and fill in `ANTHROPIC_API_KEY` and `GROCY_API_KEY` (Grocy: wrench
menu, Manage API keys).

Voice has four engines, picked by which key is set (the first one set wins):

- `SONIOX_API_KEY`: live transcription through Soniox (`stt-rt-v6`), relayed the same way as
  Deepgram below. `SONIOX_LANGUAGES=en,hi` says which languages to expect; they can be mixed in
  one sentence. Product names are sent as context terms.

- `DEEPGRAM_API_KEY`: live transcription. The page streams 16 kHz audio over `/api/listen`, the
  server relays it to Deepgram, and words appear while the person speaks. `DEEPGRAM_LANGUAGE=multi`
  handles Hindi and English in one sentence. Product names are sent as key terms.
- `STT_API_KEY`: any OpenAI-compatible `/audio/transcriptions` endpoint. Words appear after ✓.

While listening, words fade into the message box and the row underneath shows the sound level
between three buttons: ✕ discards, ■ stops and leaves the words in the box to check, ↑ stops and sends.
- Neither: the phone's built-in speech recognition.

The microphone is opened on tap and released as soon as listening ends, including when the page is
hidden or the phone is locked.

## Links and web search

The assistant can open a link from a message and search the web, using the web tools Anthropic runs
(`app/web.py`); nothing is fetched from this server. Opening a page costs only its tokens (capped at
15,000 a page), a search about 1 cent. The pages used are shown as links under the reply. Pages that need
JavaScript or a sign-in, or that refuse robots, cannot be read. `WEB_ACCESS=0` turns both off.

## Adding your own tools

The Grocy tools live in `app/tools/` because they carry logic (finding the right product,
converting units, building confirmation cards). Anything that is one HTTP call to another service
needs no code: copy `tools.example.yaml` to `data/tools.yaml`, describe the call (name, description,
method, url, parameters) and restart the container. The assistant then uses the tool whenever its
description fits.

- `GET` tools run straight away. Everything else shows a confirmation card first, unless the
  entry says `confirm: false`. `DELETE` always asks.
- `${NAME}` in a url or header is read from the environment, so keys stay in `.env`.
- An entry with a mistake is skipped and reported in the log (`docker compose logs`); the rest load.
- The file is trusted like the code: whoever can edit it decides what the assistant can reach.
  Replies from these services are passed to the model, so only point it at services you trust.

## The page

- **A dropped connection does not lose a turn.** The server finishes a turn on its own; if the
  stream is cut (locked phone, weak signal) the page polls `/api/conversations/{id}` until `busy`
  is false and redraws from the server. A message that never reached the server goes back in the
  box.
- On phones the menu follows a sideways swipe on the chat. "Sign out" (two taps) goes to
  Cloudflare Access's `/cdn-cgi/access/logout` and only shows for people who came in through Access.
- **Widgets.** `Toolbox.widget()` builds live panels (a shopping list, tasks, what needs attention,
  the meal plan). The model puts one in the chat with the `show_widget` tool; the home screen
  (`/api/overview`, reached by clicking the Pantry name) shows the same panels. Ticking a row calls
  `/api/widget/tick`, which reuses the tools' plan and execute steps and is written to the audit log.
- Chats can be renamed and deleted from the ⋯ button in the menu (`PATCH` / `DELETE
  /api/conversations/{id}`). Deleting removes the chat and its photos; the audit log is kept.
- Appearance (theme, background tone, accent colour, text size) is stored per device in
  `localStorage` and applied as `data-*` attributes on `<html>`; all colours are CSS variables in
  `app.css`.
- The page is sized to `visualViewport` so the message box sits on top of the iOS keyboard.

Set `CF_ACCESS_TEAM_DOMAIN` (e.g. `yourteam.cloudflareaccess.com`) and `CF_ACCESS_AUD` (the
Application Audience tag of the Access app) so every request's Access token is verified. Without
them the app trusts the `Cf-Access-Authenticated-User-Email` header as sent.

## Run

```sh
# on the VM, in ~/stacks/grocy-assistant
docker compose up -d --build
```

The container listens on `127.0.0.1:8484`. Point the Cloudflare Tunnel route for
`pantry.priyamkabra.com` at `http://localhost:8484`.

Local development:

```sh
uv venv --python 3.13 .venv && uv pip install -p .venv -r requirements.txt pytest
set -a; . ./.env; set +a
GROCY_URL=http://docker:9283 .venv/bin/uvicorn app.main:app --port 8484 --reload
.venv/bin/python -m pytest -q
```

Token usage per day, user and model: `GET /api/usage`.

## Who changed what

Grocy books every API change under the owner of the API key, so by default its journal shows one
user for everything. Three things identify the real person:

- `GET /api/activity` lists every change the assistant made with the signed-in email.
- Purchases and stock corrections carry a note on the stock entry: `via Pantry: <email>`.
  (Grocy's consume and open calls accept no note.)
- Optionally set `GROCY_USER_KEYS=email=key,...` with an API key created by each person's own
  Grocy user. Their changes then appear under their name in Grocy's own journal.

`GROCY_PUBLIC_URL` adds an "Open Grocy" link to the menu.
