---
name: update-ai-news-site
description: Harvests description sections from the top 50 AI news YouTube channels, validates GitHub links in a headless browser, and rebuilds the AI News Desk site. Use when the user asks to update the AI news site, scan channel descriptions, refresh project cards, check GitHub links, or run the 24-hour site update.
---

# Update AI News Site

Refresh `/home/ojoseph/ai-news` from the description sections of the top 50 AI news YouTube channels, then rebuild the site.

## Site card rules

Every project card must include:

- a short 3 sentence paragraph explaining what it is doing
- a hyperlink to its GitHub or Hugging Face page when one exists
- GitHub links only after a headless browser confirms the repository page is live
- a Download button when the project is an open-source model, saving a zip file by default into a new folder with a `summary.txt` copy of the card summary

Keep a rolling six-month news window. Keep downloadable models for up to two years. Accumulate RSS videos for two years so both windows can move forward.

## Workflow

1. Confirm the channel list in `data/channels.json`. If it is missing or a handle fails, run:

```bash
python3 /home/ojoseph/ai-news/scripts/resolve_channels.py
```

Use `externalId` or `browseId` from the channel page. Do not take the first `channelId` match.

2. Harvest recent video descriptions from RSS:

```bash
python3 /home/ojoseph/ai-news/scripts/harvest_descriptions.py
```

Read the description section of each recent video. Extract GitHub and Hugging Face links from those descriptions.

3. Validate every candidate GitHub URL with a headless browser before adding it to the catalog or site:

```bash
python3 /home/ojoseph/ai-news/scripts/validate_github_links.py
```

Open each GitHub page in headless Firefox. Keep the link only when the rendered page is a live repository. Drop pages whose title or body is a GitHub 404, including `Page not found`. Do not add a GitHub URL that has not passed this check. Results are cached in `data/github_link_status.json`.

4. Merge new projects into the catalog and rebuild site data:

```bash
python3 /home/ojoseph/ai-news/scripts/update_catalog.py
python3 /home/ojoseph/ai-news/scripts/enrich_links.py
```

Or run the full refresh:

```bash
python3 /home/ojoseph/ai-news/scripts/update_site.py
```

5. Check `site/data.json`:
   - every item has a 3-sentence `description`
   - open-source items have `github_url` or `huggingface_url`
   - every `github_url` is marked live in `data/github_link_status.json`
   - open-source models have `download_url`, preferring a zip URL when one is available
   - Download saves a zip into a new folder with `summary.txt` and does not clone unless Pull repo is used
   - Download, Pull repo, and Recover enter a queue and stay paused until the queue is started, then run one job at a time
   - Download recovery resumes interrupted zip and Hugging Face downloads and repairs missing `summary.txt` files

6. Serve and verify the site:

```bash
make -C /home/ojoseph/ai-news start
```

Open `http://127.0.0.1:8765` and confirm cards show the paragraph, source links, and Download buttons. Confirm the Local tokens form can save GitHub and Hugging Face tokens, that the clone directory can be changed, that Download saves a zip into a new folder with `summary.txt`, that Download recovery lists interrupted downloads, that Pull repo clones only when requested, that Download adds a job to the queue without starting it, and that Start queue runs one job at a time.

## 24-hour updates

The machine refresh is `scripts/update_site.py`. Keep the user timer or cron job installed so the site updates every 24 hours. If the timer is missing, run:

```bash
bash /home/ojoseph/ai-news/scripts/install_daily_update.sh
```

## Notes

- YouTube RSS can return 503 under burst traffic. Retry with backoff.
- Prefer Hugging Face for model downloads and GitHub for source-only projects.
- Prefer zip downloads for models: published `.zip` files first, then the GitHub source archive zip. Hugging Face models without a published zip are packed into a zip locally. Do not clone a repo directory unless the user clicks Pull repo.
- Keep partial zip files and Hugging Face staging directories after an interrupted download. Recover resumes those files instead of starting over.
- Queue downloads so they wait until Start queue is pressed. Then only one zip, pack, clone, or recovery job runs at a time. Hugging Face file downloads also use one worker.
- Keep existing classified catalog items in `data/catalog.json`; add newly mentioned GitHub or Hugging Face projects from descriptions.
- Validate GitHub links with the headless browser before they are written to `data/catalog.json` or `site/data.json`. Strip any GitHub URL that fails the check.
- Write `site/data.json` from the rolling six-month news window, and keep downloadable models for up to two years.
- Read GitHub and Hugging Face tokens from `data/tokens.json` when refreshing metadata.
