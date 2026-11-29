import type { Metadata } from "next";

import { EmptyState } from "@/components/EmptyState";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { QuarterChart, type QuarterPoint } from "@/components/QuarterChart";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatNumber } from "@/components/views/values";
import { getManifest, getNotes } from "@/lib/board";
import { formatDate, formatInt } from "@/lib/format";
import { ThemePill } from "@/components/briefing/HarmonyCard";
import {
  coverageSentence,
  formatSignal,
  GROUP_TITLE,
  JUDGEMENT_LINE,
  MOVEMENT_WORD,
  movementPhrase,
  pickHarmony,
  signalScale,
  themeSignals,
  toHarmony,
  toneLine,
  unthemedSignals,
  type Harmony,
  type HarmonySignal,
  type HarmonyTheme,
  type SignalGroup,
} from "@/lib/harmony";
import { formatMinutes, formatQuarter } from "@/lib/reviewDepth";

export const metadata: Metadata = { title: "Team" };

const TITLE = "Teamwork";
const DESCRIPTION = "Signals of review collaboration and of the tone of the discussion, for the team as a whole, per calendar quarter.";

// Grid lines of a small share fall between whole percents (2.5%), which the rounded value format would misstate.
const percentTick = (value: number) => `${Number((value * 100).toFixed(1)).toLocaleString("en-US")}%`;

const TICKS = { share: percentTick, minutes: formatMinutes, number: formatNumber } as const;

const points = (harmony: Harmony, id: string): QuarterPoint[] =>
  harmony.quarters.map((quarter) => ({ quarter: quarter.quarter, from: quarter.from, to: quarter.to, partial: quarter.partial, value: quarter.values[id] ?? null }));

const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

function SignalChart({ harmony, signal }: { harmony: Harmony; signal: HarmonySignal }) {
  const latest = signal.latest;
  const figure = latest && latest.value !== null ? { value: formatSignal(signal, latest.value), at: formatQuarter(latest.quarter), change: movementPhrase(signal) } : undefined;
  return (
    <div className="flex min-w-0 flex-col gap-1" data-harmony-signal={signal.id}>
      <QuarterChart
        title={signal.label}
        mark="line"
        points={points(harmony, signal.id)}
        format={(value) => formatSignal(signal, value)}
        tickFormat={TICKS[signalScale(signal)]}
        unit={lower(signal.label)}
        labelled={latest ? [latest.quarter] : []}
        figure={figure}
      />
      <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        {/* Neutral for every direction: a signal alone has no agreed good way to move, only a theme judges. */}
        <Badge variant={signal.movement === "not_enough_data" ? "outline" : "neutral"}>{MOVEMENT_WORD[signal.movement]}</Badge>
        {signal.movement === "not_enough_data" && signal.reason ? <span>{signal.reason}</span> : null}
        {latest?.n !== null && latest?.n !== undefined && latest.value !== null ? <span>from {formatInt(latest.n)} in {formatQuarter(latest.quarter)}</span> : null}
      </p>
    </div>
  );
}

function Charts({ harmony, signals }: { harmony: Harmony; signals: readonly HarmonySignal[] }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,16rem),1fr))] gap-x-8 gap-y-5 pt-1">
      {signals.map((signal) => (
        <SignalChart key={signal.id} harmony={harmony} signal={signal} />
      ))}
    </div>
  );
}

const toneSource = (harmony: Harmony) => (harmony.toneModel ? `tone of sampled comments read by ${harmony.toneModel}; reactions and emoji counted` : "reactions and emoji counted");

/** The page of a note without themes (an older export): the signals under their two groups, as before. */
function GroupPanel({ harmony, group }: { harmony: Harmony; group: SignalGroup }) {
  const signals = harmony.signals.filter((signal) => signal.group === group);
  const quiet = group === "tone" ? toneLine(harmony) : "";
  return (
    <Panel title={GROUP_TITLE[group]} description={group === "tone" ? toneSource(harmony) : "counted from the review records of merged pull requests"} id={group}>
      {quiet ? <p className="text-sm text-muted-foreground">{quiet}</p> : null}
      <Charts harmony={harmony} signals={signals} />
    </Panel>
  );
}

function Reading({ theme }: { theme: HarmonyTheme }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <span className="font-semibold text-foreground">{theme.reading}</span>
      <ThemePill theme={theme} />
    </span>
  );
}

function ThemeOverview({ harmony }: { harmony: Harmony }) {
  return (
    <Panel title={harmony.headline || "Themes"} description="four themes, each read from several signals by a fixed rule" id="themes">
      <ul className="m-0 grid list-none gap-x-8 gap-y-4 p-0 sm:grid-cols-2">
        {harmony.themes.map((theme) => (
          <li key={theme.id} data-harmony-theme={theme.id} data-harmony-flag={theme.flag} className="flex min-w-0 flex-col gap-1">
            <a href={`#theme-${theme.id}`} className="text-xs font-medium text-muted-foreground no-underline hover:text-primary hover:underline">
              {theme.label}
            </a>
            <Reading theme={theme} />
            {theme.sentence ? <p className="text-sm leading-snug">{theme.sentence}</p> : null}
            {theme.question ? <p className="text-sm leading-snug text-muted-foreground italic">{theme.question}</p> : null}
          </li>
        ))}
      </ul>
      <p className="border-t border-dashed border-border pt-2.5 text-xs text-faint">{JUDGEMENT_LINE}</p>
    </Panel>
  );
}

function ThemePanel({ harmony, theme }: { harmony: Harmony; theme: HarmonyTheme }) {
  const quiet = theme.id === "tone" ? toneLine(harmony) : "";
  return (
    <Panel title={theme.label} description={theme.id === "tone" ? toneSource(harmony) : "counted from the review records of merged pull requests"} id={`theme-${theme.id}`}>
      <div className="flex flex-col gap-1 text-sm">
        <Reading theme={theme} />
        {theme.sentence ? <p className="leading-snug">{theme.sentence}</p> : null}
        {quiet && quiet !== theme.sentence ? <p className="text-muted-foreground">{quiet}</p> : null}
      </div>
      <Charts harmony={harmony} signals={themeSignals(harmony, theme)} />
    </Panel>
  );
}

const cell = (signal: HarmonySignal, value: number | null | undefined) => (value === null || value === undefined ? <span className="text-faint">none</span> : formatSignal(signal, value));

function DataFold({ harmony }: { harmony: Harmony }) {
  return (
    <Fold summary="Show the data" count={harmony.quarters.length} className="text-[13px]" contentClassName="mt-2">
      <Table className="text-[13px]">
        <TableHeader>
          <TableRow>
            <TableHead scope="col" className="pl-0">
              Quarter
            </TableHead>
            <TableHead scope="col" className="text-right">
              Pull requests merged
            </TableHead>
            {harmony.signals.map((signal) => (
              <TableHead key={signal.id} scope="col" className="text-right last:pr-0">
                {signal.label}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {harmony.quarters.map((quarter) => (
            <TableRow key={quarter.quarter}>
              <TableCell className="pl-0 tabular-nums">
                {formatQuarter(quarter.quarter)}
                {quarter.partial ? <span className="text-faint"> · partial</span> : null}
                {quarter.enoughPeople ? null : <span className="text-faint"> · too few people</span>}
              </TableCell>
              <TableCell className="text-right tabular-nums">{quarter.merged === null ? <span className="text-faint">none</span> : formatInt(quarter.merged)}</TableCell>
              {harmony.signals.map((signal) => (
                <TableCell key={signal.id} className="text-right tabular-nums last:pr-0">
                  {cell(signal, quarter.values[signal.id])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Fold>
  );
}

export default async function TeamPage(props: PageProps<"/[repo]/team">) {
  const { repo } = await props.params;
  const [manifest, notes] = await Promise.all([getManifest(repo), getNotes(repo, "team.harmony")]);
  const name = manifest?.display_name ?? repo;
  const harmony = toHarmony(pickHarmony(notes));

  if (!harmony) {
    return (
      <PageGrid>
        <PageHeader title={TITLE} description={DESCRIPTION} meta={name} />
        <EmptyState title="No team signals in this export" command="checky run">
          <p>This page shows how the team reviews and talks, per quarter, from the team.harmony note. The export holds none.</p>
        </EmptyState>
      </PageGrid>
    );
  }

  const quiet = harmony.quarters.filter((quarter) => !quarter.enoughPeople);
  const partial = harmony.quarters.filter((quarter) => quarter.partial);
  const coverage = coverageSentence(harmony.coverage);
  const themed = harmony.themes.length > 0;
  const others = themed ? unthemedSignals(harmony) : [];

  return (
    <PageGrid>
      <PageHeader
        title={TITLE}
        description={DESCRIPTION}
        meta={
          <>
            <span>
              history {formatDate(harmony.windowFrom) || "?"} to {formatDate(harmony.windowTo) || "?"}
            </span>
            <NoteLink repo={repo} id={harmony.note.id} title="Open the team.harmony note with its trace">
              <span className="font-mono">team.harmony {harmony.note.id}</span>
            </NoteLink>
          </>
        }
      />
      <Fold summary="How to read this page">
        <p className="m-0 max-w-[80ch] text-sm text-muted-foreground">
          Each one is set against the median of up to four earlier quarters. Only the themes judge: they read several signals together by fixed rules. A single signal moves up, down or level, which says nothing about good or bad.
        </p>
      </Fold>

      {themed ? <ThemeOverview harmony={harmony} /> : null}

      {themed ? (
        <>
          {harmony.themes.map((theme) => (
            <ThemePanel key={theme.id} harmony={harmony} theme={theme} />
          ))}
          {others.length > 0 ? (
            <Panel title="Other signals" description="named by no theme" id="other-signals">
              <Charts harmony={harmony} signals={others} />
            </Panel>
          ) : null}
        </>
      ) : (
        <>
          <GroupPanel harmony={harmony} group="collaboration" />
          <GroupPanel harmony={harmony} group="tone" />
        </>
      )}

      <Panel title="Limits of these signals" description={coverage || "team-level aggregates only"} id="caveats">
        <div className="flex flex-col gap-2 text-sm">
          {harmony.caveats.length > 0 ? (
            <ul className="m-0 flex list-disc flex-col gap-1 pl-5">
              {harmony.caveats.map((caveat) => (
                <li key={caveat}>{caveat}</li>
              ))}
            </ul>
          ) : (
            <p>These signals describe recorded review and comment activity, not how the team feels.</p>
          )}
          {harmony.rule ? <p className="text-[13px] text-muted-foreground">{harmony.rule}</p> : null}
          {quiet.length > 0 ? (
            <p className="text-[13px] text-muted-foreground">
              {quiet.map((quarter) => formatQuarter(quarter.quarter)).join(", ")} had too few active people to state anything, so {quiet.length === 1 ? "it shows" : "they show"} no value.
            </p>
          ) : null}
          {partial.length > 0 ? (
            <p className="text-[13px] text-muted-foreground">
              Partial: {partial.map((quarter) => `${formatQuarter(quarter.quarter)} from ${formatDate(quarter.from)} to ${formatDate(quarter.to)}`).join(", ")}. A partial quarter is drawn hollow.
            </p>
          ) : null}
        </div>
      </Panel>

      {harmony.quarters.length > 0 ? (
        <Panel title="Per quarter" description={`${formatInt(harmony.quarters.length)} calendar quarters`} id="quarters">
          <DataFold harmony={harmony} />
        </Panel>
      ) : null}
    </PageGrid>
  );
}
