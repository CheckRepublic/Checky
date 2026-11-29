import { AppLink } from "@/components/AppLink";
import { ModelTag } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { RESULT_LINK } from "@/components/ResultCard";
import { surface, surfacePad } from "@/components/surface";
import { cardTitle } from "@/components/type";
import { Badge } from "@/components/ui/badge";
import { getNotes } from "@/lib/board";
import { joinClauses } from "@/lib/chartSummary";
import { countSentence, FLAG_WORD, headQuarter, JUDGEMENT_LINE, pickHarmony, themeSummary, toHarmony, toneMeasured, type HarmonyTheme } from "@/lib/harmony";
import { formatQuarter } from "@/lib/reviewDepth";
import { cn } from "@/lib/utils";

/** The pill colours of the verdict ledger, so a concern and a positive read the same across the briefing. */
const PILL = { look: "warning", good: "success" } as const;
/** The tone Checky reads from a pill (docs/adr/0302). */
const CHECKY_TONE = { look: "worse", good: "better" } as const;

export function ThemePill({ theme }: { theme: Pick<HarmonyTheme, "flag"> }) {
  if (theme.flag === "none") return null;
  return (
    <Badge variant={PILL[theme.flag]} data-checky-tone={CHECKY_TONE[theme.flag]}>
      {FLAG_WORD[theme.flag]}
    </Badge>
  );
}

function Theme({ theme }: { theme: HarmonyTheme }) {
  return (
    <li data-harmony-theme={theme.id} data-harmony-flag={theme.flag} className="flex min-w-0 flex-col gap-1 border-t border-border py-2.5 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span className="text-xs font-medium text-muted-foreground">{theme.label}</span>
        <span className="text-sm leading-snug font-semibold">{theme.reading}</span>
        <ThemePill theme={theme} />
      </div>
      {theme.sentence ? <p className="text-sm leading-snug text-foreground">{theme.sentence}</p> : null}
      {theme.question ? <p className="text-sm leading-snug text-muted-foreground">{theme.question}</p> : null}
    </li>
  );
}

/**
 * "Teamwork" in one card: the headline and the four themes of the team.harmony note,
 * each a reading the thinker drew from several signals by fixed rules. The numbers sit behind the link. The card
 * words the note and computes nothing; a note without themes (an older export) shows the movement count instead.
 * Team-level only. Without the note it renders nothing. The top right corner stays free of links for Checky.
 */
export async function HarmonyCard({ repo, className }: { repo: string; className?: string }) {
  const harmony = toHarmony(pickHarmony(await getNotes(repo, "team.harmony")));
  if (!harmony) return null;
  const head = headQuarter(harmony.signals);
  const themed = harmony.themes.length > 0;
  const caveat = harmony.caveats[0] ?? "These signals describe recorded review and comment activity, not how the team feels.";
  const since = head ? `${formatQuarter(head)} against the median of up to four earlier quarters.` : "";
  const data = joinClauses(themed ? themeSummary(harmony) : [countSentence(harmony.signals)]);

  return (
    <section
      data-checky-target="harmony"
      data-checky-data={data}
      aria-labelledby="harmony-title"
      className={cn("briefing-in grid min-w-0 gap-x-8 gap-y-4 lg:grid-cols-12", surface, surfacePad, className)}
    >
      <header className="flex min-w-0 flex-col gap-1.5 pr-[70px] lg:col-span-4 lg:pr-0">
        <h2 id="harmony-title" className="flex flex-col gap-1">
          <span className={cardTitle}>Teamwork</span>
          {themed && harmony.headline ? <span className="text-base leading-snug font-normal">{harmony.headline}</span> : null}
        </h2>
        <p className="text-sm text-muted-foreground">{[since, themed ? "" : countSentence(harmony.signals)].filter(Boolean).join(" ")}</p>
        <p className="text-xs text-muted-foreground">{caveat}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <AppLink href={`/${encodeURIComponent(repo)}/team`} className={RESULT_LINK}>
            Every signal per quarter
          </AppLink>
          <NoteLink repo={repo} id={harmony.note.id} className={RESULT_LINK} title="Open the team.harmony note with its trace">
            Source note
          </NoteLink>
          <Badge variant="det" title="The program counted every signal, set every movement and read every theme by a fixed rule">
            deterministic
          </Badge>
          {harmony.toneModel && toneMeasured(harmony) ? (
            <ModelTag
              type="decision_model"
              note="tone of comments"
              title="The tone of each sampled comment is the decision model's reading of it alone, without context. Reactions and emoji are counted"
            />
          ) : null}
        </div>
      </header>

      <div className="flex min-w-0 flex-col gap-2.5 lg:col-span-8">
        {themed ? (
          <ul aria-label="Themes" className="m-0 grid list-none gap-x-6 p-0 sm:grid-cols-2 sm:[&>li:nth-child(2)]:border-t-0 sm:[&>li:nth-child(2)]:pt-0">
            {harmony.themes.map((theme) => (
              <Theme key={theme.id} theme={theme} />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">This export has no themes yet. The signals are on the page behind the link.</p>
        )}
        <p className="border-t border-dashed border-border pt-2.5 text-xs text-faint">{JUDGEMENT_LINE}</p>
      </div>
    </section>
  );
}
