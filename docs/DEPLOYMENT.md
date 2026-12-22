# Deployment

## Replay on GitHub Pages (free, no server)

`docs/index.html` replays recorded runs. In the repository open **Settings > Pages**, choose **Deploy from a branch**, then
`main` and `/docs`. The page appears at `https://digvijay-data.github.io/browser-ops-agent/`.

## Live console with Docker

```bash
docker build -t browser-ops-agent .
docker run -p 8800:8800 -e OPSAGENT_CONSOLE_PASSWORD=choose-one browser-ops-agent
```

Open http://localhost:8800 and sign in with any user name and that password. The console refuses to listen beyond
localhost without a password. Chromium needs about 1 GB of memory. Put the console behind HTTPS if others use it, because
the password is sent with each request.

State (learned wording, ledger, audit trail, pictures) is in `OPSAGENT_HOME`. Mount a volume there to keep it.
Pictures show the data on the portal, so treat that folder as confidential.
