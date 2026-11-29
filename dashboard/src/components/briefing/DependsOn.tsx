import { AppLink } from "@/components/AppLink";
import { NoteLink } from "@/components/NoteLink";
import { Panel, type PanelSpan } from "@/components/Panel";
import { RESULT_LINK } from "@/components/ResultCard";
import { subTitle } from "@/components/type";
import { getManifest, getNoteIndex, getNotes } from "@/lib/board";
import { formatInt } from "@/lib/format";
import { getModuleGraph } from "@/lib/graph";
import { moduleHref } from "@/lib/links";
import { withParams } from "@/lib/snapshots";
import { comparisonPhrase, withAllStructure, type Facts } from "@/lib/today";

// "Who depends on <module>": the modules that reference the chosen module at the newest snapshot, as bars,
// and under it every change of the dependencies around the module in the chosen comparison.

/** The page shows the modules with the most references by name and counts the rest. */
const NAMED = 5;

interface DependsOnProps {
  repo: string;
  /** The facts of the chosen comparison. The entries of their candidates of the type "structure" are the changes, completed from the drift items of the pair. */
  facts: Facts;
  /** The chosen module. */
  module: string;
  span?: PanelSpan;
}

export async function DependsOn({ repo, facts, module, span = 12 }: DependsOnProps) {
  const [graph, index, manifest, drift] = await Promise.all([getModuleGraph(repo), getNoteIndex(repo), getManifest(repo), getNotes(repo, "drift.item")]);
  if (!graph) return null;

  const users = graph.edges.filter((edge) => edge.dst === module).sort((a, b) => b.weight - a.weight || a.src.localeCompare(b.src));
  const named = users.slice(0, NAMED);
  const more = users.length - named.length;
  const largest = named[0]?.weight ?? 0;

  const phrase = comparisonPhrase(facts);
  const since = phrase.startsWith("the ") ? `in ${phrase}` : phrase;
  // The facts keep the largest changes of each candidate. The drift items of the pair are the rest of them.
  const structure = withAllStructure(facts.candidates.filter((candidate) => candidate.type === "structure"), drift, facts.note.frame);
  const changes = structure.flatMap((candidate) => candidate.entries).filter((entry) => entry.modules.includes(module));
  // What the export does not hold: it keeps the 100 largest drift items of a type.
  const notHeld = structure.reduce((sum, candidate) => sum + candidate.more, 0);
  const others = structure.reduce((sum, candidate) => sum + candidate.entries.length, 0) + notHeld - changes.length;
  const driftHref = withParams(`/${repo}/drift`, { pair: manifest?.all_pairs.find((entry) => entry.frame === facts.note.frame)?.label });

  return (
    <Panel
      title={<span className="[overflow-wrap:anywhere]">Who depends on {module}</span>}
      description={users.length === 0 ? undefined : `References from each module into ${module}`}
      span={span}
    >
      {users.length === 0 ? (
        <p className="text-sm text-muted-foreground">No other module references {module}.</p>
      ) : (
        <>
          <ul className="grid list-none grid-cols-[minmax(0,auto)_minmax(72px,1fr)_auto] items-center gap-x-3 gap-y-2.5 p-0 text-sm">
            {named.map((edge) => (
              <li key={edge.src} className="contents">
                <span className="truncate" title={edge.src}>
                  {edge.src}
                </span>
                <span className="block h-2 rounded-full bg-muted" aria-hidden="true">
                  <span className="block h-full min-w-0.5 rounded-full bg-chart-1" style={{ width: `${largest > 0 ? (edge.weight / largest) * 100 : 0}%` }} />
                </span>
                <span className="text-right tabular-nums" title={`${edge.src} references ${module} at ${formatInt(edge.weight)} places`}>
                  {formatInt(edge.weight)}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-[13px] text-muted-foreground">
            {more > 0 ? `${formatInt(more)} more ${more === 1 ? "module" : "modules"} · ` : ""}
            <AppLink href={moduleHref(repo, module)} className={RESULT_LINK}>
              Open {module} on the map
            </AppLink>
          </p>
        </>
      )}

      <section className="flex flex-col gap-2 border-t border-border pt-3">
        <h3 className={subTitle}>Changes around you {since}</h3>
        {changes.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {notHeld > 0 ? `None of the changes the export holds is around ${module}.` : `No new or removed dependency around ${module}.`}
          </p>
        ) : (
          <ul className="flex list-none flex-col divide-y divide-border p-0 text-sm">
            {changes.map((entry) => {
              // The title names the modules, the detail is the measured sentence. Some entries carry only one of them.
              const text = entry.title || entry.detail;
              return (
                <li key={`${entry.ref}|${entry.note ?? text}`} className="flex flex-col gap-0.5 py-2 first:pt-0 last:pb-0 [overflow-wrap:anywhere]">
                  {entry.note && index.has(entry.note) ? (
                    <NoteLink repo={repo} id={entry.note} className="text-foreground hover:text-primary">
                      {text}
                      <span className="text-primary" aria-hidden="true">
                        {" ›"}
                      </span>
                    </NoteLink>
                  ) : (
                    <span>{text}</span>
                  )}
                  {entry.detail && entry.detail !== text ? <span className="text-[13px] text-muted-foreground">{entry.detail}</span> : null}
                </li>
              );
            })}
          </ul>
        )}
        {others > 0 ? (
          <p className="text-[13px] text-muted-foreground">
            {notHeld > 0
              ? `${formatInt(others)} more ${others === 1 ? "change is" : "changes are"} in this comparison, and the export does not hold ${formatInt(notHeld)} of them. `
              : `${formatInt(others)} more ${others === 1 ? "change does" : "changes do"} not touch ${module}. `}
            <AppLink href={driftHref} className={RESULT_LINK}>
              Open the Drift page
            </AppLink>
          </p>
        ) : null}
      </section>
    </Panel>
  );
}
