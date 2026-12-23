# AI News Desk

A local site of AI projects, refreshed from the description sections of the top 50 AI news YouTube channels.

Each project card includes a three-sentence summary. When a GitHub or Hugging Face page exists, the card links to it. GitHub links are opened in a headless browser first, and dead repository pages are left off the site. Open-source models also get a Download button that saves a zip file into a new folder, along with a `summary.txt` copy of the card summary. Hugging Face models use a published zip when one exists, otherwise the repo is packed into a zip. Interrupted downloads can be recovered from the Download recovery panel, which resumes partial files and repairs missing summaries. Pull repo clones the directory only when you ask for it, which keeps the default download smaller. News stays in a rolling six-month window. Downloadable models stay for up to two years.

## Update

```bash
python3 scripts/update_site.py
make start
```

Open `http://127.0.0.1:8765`. Save GitHub and Hugging Face tokens in the Local tokens form. Those tokens stay in `data/tokens.json` and are used for metadata refreshes, zip downloads, and repo pulls. Set the clone directory on the same panel; zip files and pulled repos go there.

The Cursor skill `update-ai-news-site` runs the same refresh, including headless GitHub link checks. A daily timer keeps the site current every 24 hours.
