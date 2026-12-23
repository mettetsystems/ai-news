# AI News Desk

A local site of AI projects, refreshed from the description sections of the top 50 AI news YouTube channels.

Each project card includes a three-sentence summary. When a GitHub or Hugging Face page exists, the card links to it. GitHub links are opened in a headless browser first, and dead repository pages are left off the site. Open-source models also get a Download button that saves a zip file into a new folder, along with a `summary.txt` copy of the card summary. Hugging Face models use a published zip when one exists, otherwise the repo is packed into a zip. Download, Pull repo, and Recover add jobs to a queue. The queue stays paused until you start it, then the site runs one job at a time. Interrupted downloads can be recovered from the Download recovery panel, which resumes partial files and repairs missing summaries. Pull repo clones the directory only when you ask for it, which keeps the default download smaller. News stays in a rolling six-month window. Downloadable models stay for up to two years.

## Update

```bash
python3 scripts/update_site.py
make start
```

Open `http://127.0.0.1:8765`. Save GitHub and Hugging Face tokens in the Local tokens form. Those tokens stay in `data/tokens.json` and are used for metadata refreshes, zip downloads, and repo pulls. Set the clone directory on the same panel; zip files and pulled repos go there.

The Cursor skill `update-ai-news-site` runs the same refresh, including headless GitHub link checks. A daily timer keeps the site current every 24 hours.

## Using the skill

The project skill lives at `.cursor/skills/update-ai-news-site/SKILL.md`. Cursor loads it automatically when this folder is the workspace.

1. Open `/home/ojoseph/ai-news` in Cursor.
2. Start an Agent chat.
3. Ask for a site refresh. Any of these requests invoke the skill:
   - `Update the AI news site`
   - `Scan the channel descriptions and refresh the project cards`
   - `Check the GitHub links and rebuild the site`
   - `Run the 24-hour site update`
   - `Use the update-ai-news-site skill`

The agent then:

1. Confirms `data/channels.json`, and runs `python3 scripts/resolve_channels.py` if a channel handle fails.
2. Harvests recent video descriptions with `python3 scripts/harvest_descriptions.py`.
3. Validates every candidate GitHub URL in headless Firefox with `python3 scripts/validate_github_links.py`. Dead repository pages stay off the site.
4. Merges new projects and rebuilds site data with `python3 scripts/update_site.py`.
5. Serves the site with `make start` and checks cards at `http://127.0.0.1:8765`.

To keep the daily refresh installed:

```bash
bash scripts/install_daily_update.sh
```

That installs a systemd user timer, or a cron job if systemd is unavailable. Logs go to `logs/update.log`.
