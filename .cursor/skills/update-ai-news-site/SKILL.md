---
name: update-ai-news-site
description: Harvests description sections from the latest 100 videos on the top 50 AI news YouTube channels, flags any new arrival since the last update, looks through arXiv for the 50 latest AI research papers using SEO as a filter if possible, validates GitHub links in a headless browser, and rebuilds the AI News Desk site. Use when the user asks to update the AI news site, scan channel descriptions, refresh project cards, check GitHub links, look through arXiv, harvest AI research papers, expand the research side, flag new arrivals, or run the 24-hour site update.
---

# Update AI News Site

Refresh `/home/ojoseph/ai-news` from the description sections of the latest 100 videos on the top 50 AI news YouTube channels and from arXiv research papers, then rebuild the site. Flag any new arrival since the last update so new videos and new cards are visible. Leave a running local site process in place; rebuild `site/data.json` without stopping the server.

## Site card rules

Every project card must include:

- a short 3 sentence paragraph explaining what it is doing
- a hyperlink to its GitHub or Hugging Face page when one exists
- GitHub links only after a headless browser confirms the repository page is live
- a Download button when the project is an open-source model, saving a zip file by default into a new folder with a `summary.txt` copy of the card summary
- a New badge when the card is a new arrival since the last update

Research cards from arXiv also link to the arXiv abstract page. Keep a rolling six-month news window. Keep downloadable models for up to two years. Accumulate harvested videos for two years so both windows can move forward.

## Workflow

1. Confirm the channel list in `data/channels.json`. If it is missing or a handle fails, run:

```bash
python3 /home/ojoseph/ai-news/scripts/resolve_channels.py
```

Use `externalId` or `browseId` from the channel page. Do not take the first `channelId` match.

2. Snapshot the previous update, then harvest the latest 100 videos from each channel:

```bash
python3 /home/ojoseph/ai-news/scripts/update_site.py
```

Or harvest videos alone after the baseline snapshot exists:

```bash
python3 /home/ojoseph/ai-news/scripts/harvest_descriptions.py
```

Read the description section of each of the latest 100 videos on every channel. Harvest accuracy is more important than speed. YouTube RSS only lists about 15 recent videos, so continue from the channel videos page until 100 videos are collected or the channel has no more videos. The first retrieval of a video must fetch the current description. Cross-check the player response, the watch page, and RSS, and keep the longest complete description. After that first complete retrieval, reuse the cached description for older videos to save time. Always refresh the latest RSS videos, because creators often add URLs after publishing. Always re-extract GitHub and Hugging Face links from the description text. Keep the exact owner and repository names. Unwrap YouTube redirect URLs. Do not guess or shorten a repo name. Retry incomplete listings and missing descriptions. Compare video IDs with `data/update_snapshot.json` and mark any video that was not in the last update as a new arrival.

3. Look through arXiv for the 50 latest AI research papers. Use SEO as a filter if possible:

```bash
python3 /home/ojoseph/ai-news/scripts/harvest_arxiv.py
```

Fetch a larger pool of the latest papers in AI-related arXiv categories (`cs.AI`, `cs.LG`, `cs.CL`, `cs.CV`, `cs.NE`, `cs.IR`, `cs.RO`, `cs.MA`, `stat.ML`). Rank that pool with an SEO filter: match titles and abstracts against high-intent AI search terms, and boost terms from current search-trend feeds when those feeds are available. Keep 50 papers. If search-trend data is unavailable, fall back to the keyword SEO filter. If fewer than 50 papers pass, fill the rest from the latest remaining AI papers. Write the result to `data/arxiv.json`. Extract GitHub and Hugging Face links from each paper abstract, comment, and arXiv page.

4. Validate every candidate GitHub URL with a headless browser before adding it to the catalog or site:

```bash
python3 /home/ojoseph/ai-news/scripts/validate_github_links.py
```

Open each GitHub page in headless Firefox. Keep the link only when the rendered page is a live repository. Drop pages whose title or body is a GitHub 404, including `Page not found`. Do not add a GitHub URL that has not passed this check. Results are cached in `data/github_link_status.json`.

5. Merge new projects and arXiv papers into the catalog and rebuild site data:

```bash
python3 /home/ojoseph/ai-news/scripts/update_catalog.py
python3 /home/ojoseph/ai-news/scripts/enrich_links.py
```

Or run the full refresh:

```bash
python3 /home/ojoseph/ai-news/scripts/update_site.py
```

Compare rebuilt cards with `data/update_snapshot.json`. Flag any card that was not on the site after the last update. Keep those New flags until the next successful rebuild, then write the new snapshot.

6. Check `site/data.json`:
   - every item has a 3-sentence `description`
   - open-source items have `github_url` or `huggingface_url`
   - every `github_url` is marked live in `data/github_link_status.json`
   - arXiv research items have `source` set to `arxiv` and an arXiv `url`
   - `data/arxiv.json` keeps 50 latest papers after the SEO filter
   - `data/harvest.json` records the latest 100 videos per channel when the channel has that many
   - harvested videos have a complete description from the first retrieval, with later runs allowed to reuse that cache
   - GitHub and Hugging Face URLs keep the exact owner and repository names from the source description
   - new videos and new cards since the last update are marked `"new": true`
   - open-source models have `download_url`, preferring a zip URL when one is available
   - Download saves a zip into a new folder with `summary.txt` and does not clone unless Pull repo is used
   - Download, Pull repo, and Recover enter a queue and stay paused until the queue is started, then run one job at a time
   - The queue runs smaller remaining downloads first, sets a large download aside when a quicker job is waiting, and later resumes the same zip or staging files
   - Skip a running or broken download to keep partial files and continue with the next job
   - Skipped downloads return to Download recovery, where they can be recovered or deleted
   - Skip does not delete download files
   - Download recovery resumes interrupted zip and Hugging Face downloads and repairs missing `summary.txt` files

7. Verify the site without stopping it:

If `http://127.0.0.1:8765` is already serving, leave that process running. Open the existing site and confirm cards show the paragraph, source links, arXiv links, and Download buttons. Confirm the Research filter lists the latest arXiv papers. Confirm the New filter lists cards flagged since the last update, and that those cards show a New badge. Confirm Play reads the New summaries aloud, one card after another, using the local Piper voice. Confirm Skip moves to the next New summary. Confirm the Local tokens form can save GitHub and Hugging Face tokens, that the clone directory can be changed, that Download saves a zip into a new folder with `summary.txt`, that Download recovery lists interrupted downloads, that Pull repo clones only when requested, that Download adds a job to the queue without starting it, that Start queue runs one job at a time, and that the queue lists smaller remaining downloads first.

Start the site only when nothing is listening on port 8765:

```bash
make -C /home/ojoseph/ai-news start
```

## 24-hour updates

The machine refresh is `scripts/update_site.py`. Keep the user timer or cron job installed so the site updates every 24 hours. If the timer is missing, run:

```bash
bash /home/ojoseph/ai-news/scripts/install_daily_update.sh
```

## Notes

- Harvest accuracy is more important than speed on the first retrieval of each video. After that, cache older descriptions to reduce time, but always refresh RSS videos and re-extract URLs.
- URL, repo-name, and source accuracy is extremely important. Keep the exact owner/repository, unwrap redirects, and confirm GitHub pages in the headless browser before treating a source as live.
- YouTube RSS can return 503 under burst traffic. Retry with backoff.
- Query the latest 100 videos on each channel. Do not stop at the RSS page of about 15 videos.
- Flag any new arrival since the last update. Compare against `data/update_snapshot.json`, mark new videos and new cards, and show the New filter and New badges on the site.
- Play on the page reads every summary marked New, one after another, using the local Piper voice. Skip moves to the next New summary. Install the voice with `python3 scripts/install_tts.py` if it is missing.
- arXiv API requests should stay modest: one candidate query, then one abstract-page fetch per kept paper, with a short delay between page fetches.
- Prefer Hugging Face for model downloads and GitHub for source-only projects.
- Prefer zip downloads for models: published `.zip` files first, then the GitHub source archive zip. Hugging Face models without a published zip are packed into a zip locally. Do not clone a repo directory unless the user clicks Pull repo.
- Keep partial zip files and Hugging Face staging directories after an interrupted download. Recover resumes those files instead of starting over.
- Queue downloads so they wait until Start queue is pressed. Then only one zip, pack, clone, or recovery job runs at a time. Hugging Face file downloads also use one worker.
- Run smaller remaining downloads first. If a large zip or Hugging Face pack is running and a much smaller job is waiting, set the large job aside and resume the same `.part` file or staging directory later. Keep each download in one sequential file. Do not split a zip into chunk files.
- Skip a running or broken download to keep partial files and continue with the next queued job. Skipped downloads go back into Download recovery. Do not delete skipped files unless the user clicks Delete.
- Keep existing classified catalog items in `data/catalog.json`; add newly mentioned GitHub or Hugging Face projects from descriptions, and add arXiv papers as research cards.
- Keep arXiv paper cards separate from open-source project cards even when both point at the same GitHub repository.
- Validate GitHub links with the headless browser before they are written to `data/catalog.json` or `site/data.json`. Strip any GitHub URL that fails the check.
- Write `site/data.json` from the rolling six-month news window, and keep downloadable models for up to two years.
- Read GitHub and Hugging Face tokens from `data/tokens.json` when refreshing metadata.
- Do not stop or restart a running AI News Desk server just to publish refreshed `site/data.json`.
