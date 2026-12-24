# Running MandiScreen with its server

The public site is plain files. With the server you also get today's price, votes, a PDF report, your own prices judged by the API, notifications
and backups. Everything below is off until you set it.

```bash
docker build -f deploy/site.Dockerfile -t mandiscreen .
docker run --rm -p 10000:10000 --env-file .env -v mandiscreen:/var/data mandiscreen
```

| Setting | What it switches on |
|---|---|
| `DATA_GOV_KEY` | Today's price from data.gov.in, with your own free key |
| `FEEDBACK_DB` | Votes and case reviews, kept in this SQLite file, for example `/var/data/votes.sqlite`. It needs a disk that lasts |
| `PUSH_CONTACT` | Notifications for followed markets. Your address as `mailto:...` or `https://...`; the push services of the browsers ask for it and will see it. Needs `FEEDBACK_DB`, and https outside your own computer |
| `REVIEW_TOKEN` | Closing a case and reading the log through the API. A secret of at least 16 characters, sent as `Authorization: Bearer ...` |
| `BACKUP_TO` | A copy of the database each day, the newest 14 kept: `file:/backups`, `azure:https://<account>.blob.core.windows.net/<container>` or `s3://<bucket>/<folder>` |
| `PAGES_URL` | Where newer prices and verdicts come from, once an hour. The image is set to this project's own daily job; empty means stay as built |
| `SECRETS_FROM` | Read `DATA_GOV_KEY` and `REVIEW_TOKEN` from Azure Key Vault or AWS SSM instead (`server/cloud.py`) |
| `PROXY_HOPS` | How many proxies stand in front, so that visitors are told apart correctly. 1 in the image |

The Azure and AWS parts need `pip install -r requirements-extra.txt -c requirements-v3.txt`, which the image does not have. They are tested against
stand-ins only (`tests/test_cloud.py`), never on a real account. `deploy/azure/` and `deploy/aws_lambda.py` copy the daily job's files to your own storage.

## Notifications and privacy

The message sent to a phone is empty. It wakes the app, which reads the published alerts and shows the ones about your markets, in your language. So the
push service learns that something was sent, not which market. The server keeps the browser's message address and the list of markets until they are
turned off. **Backups hold them too, for up to 14 days longer**, together with the key that signs the messages, so keep backups private. The hashes that
stop double votes are left out of backups.

## Backups

```bash
python -m server.backup make
python -m server.backup list
python -m server.backup restore <name> <new file>
```

A restore never overwrites a file. Point `FEEDBACK_DB` at the new one afterwards.

## Cases

`GET /api/v1/cases` lists every flagged market with the checks made and the next step. `POST /api/v1/cases/<market>/review` closes one, and
`GET /api/v1/audit` shows who decided what; both need `REVIEW_TOKEN`.

The text of a case comes from a template. To have it written by Claude instead, for the owner's eyes only (the app shows its own translated texts):

```bash
pip install -r requirements-extra.txt -c requirements-v3.txt
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
AGENT_WRITER=claude python pipeline/agent.py
```

This costs money per case. The model is Claude Opus 5.6, which needs 30-day data retention at Anthropic; if it declines, the request falls back to another Claude
model. Text with a number that is not in the data, or that blames anyone, is refused, and after three tries the template is used. This was tested with a stand-in, not with
the real service.
