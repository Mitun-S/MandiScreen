# Running MandiScreen on a Hugging Face Space

The dynamic website (`server/site.py` with the built app, today's price and the vote endpoint) can run as a
Hugging Face **Docker Space**, built from the same `deploy/site.Dockerfile` as the Render web service.

**Cost:** as of 21 December 2026 Hugging Face answers `402 Payment Required` for a Docker Space on a free account
("hosting Gradio and Docker Spaces on free cpu-basic requires a PRO subscription"); only static Spaces are free.
Without PRO, use the free hosting in `docs/DEPLOY_FREE.md` (Hugging Face static Space, Cloudflare Pages), which also shows today's price.

What goes up: only the website, from the last commit (`web/`, `server/`, the four saved models, the six pipeline files the
server uses, the two requirements files, `.dockerignore`, the Dockerfile and a short Space README). The training code, raw
data, `.env` and any uncommitted work stay on your computer. `tests/test_hf_space.py` checks this.

## One-time setup

1. **Token.** On https://huggingface.co/settings/tokens create a token with **Write** access. Put it in `.env`
   (never in git; `.env` is ignored):
   ```
   HUGGING_FACE_ACCESS_TOKEN=hf_...
   ```
   `HF_TOKEN` works too. The script never prints it.
2. **Library.** In the project's Python environment:
   ```powershell
   .venv\Scripts\python.exe -m pip install huggingface_hub
   ```

## Deploy

From the project folder:

```powershell
.venv\Scripts\python.exe deploy\hf_space.py
```

This creates the Space `<your account>/mandiscreen` as **private** if it does not exist, uploads the website and prints
its address, `https://<your-account>-mandiscreen.hf.space`. Hugging Face then builds the image (about 3 to 5 minutes).
Follow the build on the Space page under **Logs**, or run:

```powershell
.venv\Scripts\python.exe deploy\hf_space.py --status
```

`RUNNING` means it is up. Run the deploy command again after each new commit you want online; the Space then matches
the last commit exactly (files deleted from the project are deleted there too).

## Let everyone open it

A private Space can only be opened by you while signed in to Hugging Face. To make the website open to everyone,
either run:

```powershell
.venv\Scripts\python.exe deploy\hf_space.py --public
```

or open the Space → **Settings** → **Change Space visibility** → **Public**. A public Space also shows its files
(the website code above) to anyone; the rest of the project stays on GitHub only.

## Today's price (optional)

Today's price from data.gov.in needs your own key. Either open the Space → **Settings** → **Variables and secrets** →
**New secret**, name `DATA_GOV_KEY`, paste the key, **Save**; or let the script copy it from `.env`:

```powershell
.venv\Scripts\python.exe deploy\hf_space.py --set-data-gov-key
```

The Space restarts. `https://<your-account>-mandiscreen.hf.space/api/health` then shows `"livePrices":true`.
Without the key the pages work from the saved prices.

## Good to know

- A free Space sleeps after a while without visitors; the first visit after that wakes it, which takes a little time.
- A free Space keeps no files between restarts, so the "Was this useful?" votes stay off and the app hides the
  buttons (`FEEDBACK_DB` is not set). That needs lasting storage; see `docs/PHASE4_PLAN.md`.
- `/healthz` and `/api/health` report what is switched on: `livePrices`, `votes`, the number of markets.
