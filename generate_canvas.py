#!/usr/bin/env python3
"""Write the classified-tools canvas with embedded item data."""

from __future__ import annotations

import json
from pathlib import Path

items = json.loads(Path("/home/ojoseph/ai-news/classified_ai_tools.json").read_text())
compact = []
for row in items:
    compact.append(
        {
            "i": row["i"],
            "name": row["name"],
            "url": row["url"],
            "category": row["category"],
            "description": row["description"],
            "repo": row.get("repo"),
            "license": row.get("license"),
            "updated": row.get("updated"),
            "active": bool(row.get("active")),
            "mit": bool(row.get("mit_or_apache")),
        }
    )

data_literal = json.dumps(compact, ensure_ascii=False, indent=2)

canvas = r'''import {
  BarChart,
  Callout,
  Divider,
  Grid,
  H1,
  H2,
  H3,
  Link,
  PieChart,
  Pill,
  Row,
  Select,
  Stack,
  Stat,
  Table,
  Text,
  TextInput,
  useCanvasState,
  useHostTheme,
  useMemo,
} from "cursor/canvas";

type Category = "research" | "closed" | "open";
type View = "all" | "research" | "closed" | "open" | "mit" | "active";

type Item = {
  i: number;
  name: string;
  url: string;
  category: Category;
  description: string;
  repo: string | null;
  license: string | null;
  updated: string | null;
  active: boolean;
  mit: boolean;
};

const ITEMS: Item[] = ''' + data_literal + r''';

const CATEGORY_LABEL: Record<Category, string> = {
  research: "Research",
  closed: "Closed-source",
  open: "Open-source",
};

function matchesView(item: Item, view: View): boolean {
  if (view === "all") return true;
  if (view === "mit") return item.mit;
  if (view === "active") return item.category === "open" && item.active;
  return item.category === view;
}

function matchesQuery(item: Item, query: string): boolean {
  if (!query.trim()) return true;
  const hay = [item.name, item.description, item.repo ?? "", item.license ?? "", item.category]
    .join(" ")
    .toLowerCase();
  return hay.includes(query.trim().toLowerCase());
}

export default function ClassifiedAiTools() {
  const theme = useHostTheme();
  const [view, setView] = useCanvasState<View>("view", "all");
  const [query, setQuery] = useCanvasState("query", "");
  const [selected, setSelected] = useCanvasState<number>("selected", 1);

  const research = ITEMS.filter((item) => item.category === "research").length;
  const closed = ITEMS.filter((item) => item.category === "closed").length;
  const open = ITEMS.filter((item) => item.category === "open").length;
  const mit = ITEMS.filter((item) => item.mit).length;
  const activeOpen = ITEMS.filter((item) => item.category === "open" && item.active).length;
  const mitOpen = ITEMS.filter((item) => item.mit && item.category === "open").length;
  const mitResearch = ITEMS.filter((item) => item.mit && item.category === "research").length;

  const visible = useMemo(
    () => ITEMS.filter((item) => matchesView(item, view) && matchesQuery(item, query)),
    [view, query],
  );
  const current = visible.find((item) => item.i === selected) ?? visible[0] ?? ITEMS[0];

  return (
    <Stack gap={20}>
      <Stack gap={8}>
        <H1>AI New Isolation: classified tools</H1>
        <Text tone="secondary">
          366 items from the source list, split into research, closed-source applications, and
          open-source applications. Each entry has a three-sentence description. MIT or Apache 2.0
          means an unmodified MIT or Apache-2.0 license. Active means a public repo or model card
          updated on or after 20 June 2026.
        </Text>
      </Stack>

      <Grid columns={3} gap={12}>
        <Stat value={String(research)} label="Research items" />
        <Stat value={String(closed)} label="Closed-source applications" />
        <Stat value={String(open)} label="Open-source applications" />
      </Grid>
      <Grid columns={3} gap={12}>
        <Stat value={String(mit)} label="MIT or Apache 2.0" tone="info" />
        <Stat value={String(activeOpen)} label="Active open-source apps" tone="success" />
        <Stat value={`${mitOpen} / ${mitResearch}`} label="MIT/Apache open vs research" />
      </Grid>

      <Grid columns="1.2fr 1fr" gap={16}>
        <Stack gap={8}>
          <H2>Items by category</H2>
          <BarChart
            categories={["Research", "Closed-source", "Open-source"]}
            series={[{ name: "Items", data: [research, closed, open] }]}
            height={220}
            showValues
          />
          <Text size="small" tone="tertiary">
            Horizontal axis: category. Vertical axis: item count. Source: AI New Isolation list,
            classified 20 December 2026.
          </Text>
        </Stack>
        <Stack gap={8}>
          <H2>Share of items by category</H2>
          <PieChart
            donut
            size={200}
            data={[
              { label: "Research", value: research, tone: "info" },
              { label: "Closed-source", value: closed, tone: "neutral" },
              { label: "Open-source", value: open, tone: "success" },
            ]}
          />
          <Text size="small" tone="tertiary">
            Share of the 366 source-list items by primary category. Source: AI New Isolation list,
            classified 20 December 2026.
          </Text>
        </Stack>
      </Grid>

      <Callout tone="info" title="How the lists were separated">
        Research covers papers, methods, scientific results, and academic project pages.
        Closed-source covers commercial products, hosted models, hardware, and APIs without public
        weights. Open-source covers usable public tools, models, or apps with downloadable code or
        weights. Modified MIT, community licenses, CC-BY, GPL, and noncommercial terms are listed
        with the open projects but are not counted as MIT or Apache 2.0.
      </Callout>

      <Divider />

      <Stack gap={10}>
        <H2>Browse the classified list</H2>
        <Row gap={8} wrap>
          <Pill active={view === "all"} onClick={() => setView("all")}>All 366</Pill>
          <Pill active={view === "research"} onClick={() => setView("research")}>Research</Pill>
          <Pill active={view === "closed"} onClick={() => setView("closed")}>Closed-source</Pill>
          <Pill active={view === "open"} onClick={() => setView("open")}>Open-source</Pill>
          <Pill active={view === "mit"} onClick={() => setView("mit")}>MIT or Apache 2.0</Pill>
          <Pill active={view === "active"} onClick={() => setView("active")}>Active open-source</Pill>
        </Row>
        <TextInput
          value={query}
          onChange={setQuery}
          placeholder="Search name, description, repo, or license"
        />
        {visible.length > 0 ? (
          <Select
            value={String(current?.i ?? visible[0].i)}
            onChange={(value) => setSelected(Number(value))}
            options={visible.map((item) => ({
              value: String(item.i),
              label: `${item.i}. ${item.name}`,
            }))}
          />
        ) : null}
        <Text size="small" tone="secondary">
          Showing {visible.length} item{visible.length === 1 ? "" : "s"}.
        </Text>
      </Stack>

      {current ? (
        <Stack gap={8}>
          <H3>{current.name}</H3>
          <Row gap={8} wrap>
            <Pill active>{CATEGORY_LABEL[current.category]}</Pill>
            {current.mit ? <Pill>MIT or Apache 2.0</Pill> : null}
            {current.category === "open" && current.active ? <Pill>Active</Pill> : null}
          </Row>
          <Text>{current.description}</Text>
          <Text size="small" tone="secondary">
            <Link href={current.url}>Source page</Link>
            {current.repo ? ` · ${current.repo}` : ""}
            {current.license ? ` · ${current.license}` : ""}
            {current.updated ? ` · updated ${current.updated}` : ""}
          </Text>
        </Stack>
      ) : null}

      <Table
        headers={["#", "Name", "Category", "License", "Active"]}
        columnAlign={["right", "left", "left", "left", "left"]}
        striped
        stickyHeader
        rows={visible.map((item) => [
          String(item.i),
          item.name,
          CATEGORY_LABEL[item.category],
          item.license ?? "—",
          item.category === "open" ? (item.active ? "Yes" : "No") : item.active ? "Code active" : "—",
        ])}
        rowTone={visible.map((item) =>
          item.i === current?.i ? "info" : item.mit ? "success" : undefined,
        )}
      />
      <Text size="small" tone="tertiary">
        Select a row by searching or filtering, then read the three-sentence description above.
        Green row markers indicate MIT or Apache 2.0.
      </Text>

      <Divider />

      <Stack gap={8}>
        <H2>MIT or Apache 2.0</H2>
        <Text tone="secondary">
          {mit} tools and research projects with an unmodified MIT or Apache-2.0 license.
        </Text>
        <Table
          headers={["Name", "Category", "License", "Repo or model"]}
          striped
          stickyHeader
          rows={ITEMS.filter((item) => item.mit).map((item) => [
            item.name,
            CATEGORY_LABEL[item.category],
            item.license ?? "—",
            item.repo ?? "—",
          ])}
        />
      </Stack>

      <Stack gap={8}>
        <H2>Still-active open-source applications</H2>
        <Text tone="secondary">
          {activeOpen} open-source applications with a public repo or model card updated on or after
          20 June 2026. Aikido Altar is open-weight in the source materials, but no dated public repo
          was confirmed, so it is omitted from this active list.
        </Text>
        <Table
          headers={["Name", "License", "Last update", "Repo or model"]}
          striped
          stickyHeader
          rows={ITEMS.filter((item) => item.category === "open" && item.active).map((item) => [
            item.name,
            item.license ?? "—",
            item.updated ?? "—",
            item.repo ?? "—",
          ])}
        />
      </Stack>

      <Text size="small" tone="quaternary" style={{ color: theme.text.quaternary }}>
        Source: /home/ojoseph/Downloads/AI New Isolation.docx and linked project pages, GitHub, and
        Hugging Face records checked on 20 December 2026.
      </Text>
    </Stack>
  );
}
'''

out = Path("/home/ojoseph/ai-news/ai-tools-classified.canvas.tsx")
out.write_text(canvas)
print("wrote", out, "bytes", out.stat().st_size)
