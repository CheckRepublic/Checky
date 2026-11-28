import type { Metadata } from "next";

import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { FindingList } from "@/components/views/FindingList";
import { ParamSelect } from "@/components/views/ParamSelect";
import { SnapshotSwitch } from "@/components/views/SnapshotSwitch";
import { getManifest } from "@/lib/board";
import { compareFindings, findingsAnalysed, getFindings, type Finding } from "@/lib/findings";
import { formatDate, shortCommit } from "@/lib/format";
import { findingHref, findingsHref } from "@/lib/links";
import { parsePersona } from "@/lib/persona";
import { SNAPSHOT_PARAM, firstParam } from "@/lib/snapshots";

import styles from "./page.module.css";

export const metadata: Metadata = { title: "Findings" };

/** Rows of one page. A large repo has several hundred findings, and a page sends only the rows it shows. */
const PAGE = 50;
/** Findings that are gone, shown as full rows. The rest is one line each. */
const GONE_OPEN = 10;

function countBy(findings: readonly Finding[], key: (finding: Finding) => string[]): { value: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const finding of findings) {
    for (const value of key(finding)) {
      if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
    }
  }
  return [...counts.entries()].map(([value, count]) => ({ value, count })).sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
}

export default async function FindingsPage(props: PageProps<"/[repo]/findings">) {
  const [{ repo }, search] = await Promise.all([props.params, props.searchParams]);
  const [manifest, findings, comparison] = await Promise.all([
    getManifest(repo),
    getFindings(repo, firstParam(search[SNAPSHOT_PARAM])),
    compareFindings(repo, firstParam(search[SNAPSHOT_PARAM])),
  ]);
  const snapshot = findings.snapshot;
  const persona = parsePersona(search.persona);
  const detector = firstParam(search.detector) ?? "";
  const category = firstParam(search.category) ?? "";
  const moduleFilter = firstParam(search.module) ?? "";
  const pageParam = Number(firstParam(search.page));

  const total = findings.ranked.length + findings.notAnalysed.length + findings.unranked.length;
  const snapshotParam = firstParam(search[SNAPSHOT_PARAM]) ? snapshot?.label : undefined;
  const base = { snapshot: snapshotParam };
  const hrefFor = (label: string) => findingsHref(repo, { snapshot: label, detector: detector || undefined, category: category || undefined });

  const matches = (finding: Finding) =>
    (detector === "" || finding.detector === detector) && (category === "" || finding.category === category) && (moduleFilter === "" || finding.modules.includes(moduleFilter));
  const ranked = findings.ranked.filter(matches);
  const unranked = findings.unranked.filter(matches);
  const notAnalysed = findings.notAnalysed.filter(matches);
  const pages = Math.max(1, Math.ceil(ranked.length / PAGE));
  const page = Number.isInteger(pageParam) && pageParam >= 1 ? Math.min(pageParam, pages) : 1;
  const shown = ranked.slice((page - 1) * PAGE, page * PAGE);
  const pageHref = (number: number) =>
    findingsHref(repo, {
      ...base,
      detector: detector || undefined,
      category: category || undefined,
      module: moduleFilter || undefined,
      page: number > 1 ? String(number) : undefined,
    });
  const filtered = detector !== "" || category !== "" || moduleFilter !== "";
  // The same filters apply to what changed against the earlier snapshot of the comparison.
  const fresh = comparison ? comparison.fresh.filter(matches) : [];
  const gone = comparison ? comparison.gone.filter(matches) : [];

  const analysed = [...findings.ranked, ...findings.unranked];
  const filterFindings = total > 0 ? analysed : comparison?.gone ?? [];
  const detectors = countBy(filterFindings, (finding) => [finding.detector]);
  const categories = countBy(filterFindings, (finding) => [finding.category]);
  const modules = countBy([...filterFindings, ...findings.notAnalysed], (finding) => finding.modules).sort((a, b) => a.value.localeCompare(b.value));

  const filterHref = (change: { detector?: string; category?: string }) =>
    findingsHref(repo, {
      ...base,
      detector: ("detector" in change ? change.detector : detector) || undefined,
      category: ("category" in change ? change.category : category) || undefined,
      module: moduleFilter || undefined,
    });

  return (
    <div className="stack">
      <PageHeader
        eyebrow="Findings"
        title="Findings in rank order"
        meta={
          <>
            <span>{findings.ranked.length} ranked</span>
            {findings.notAnalysed.length > 0 ? <span>{findings.notAnalysed.length} not analysed</span> : null}
            {total > 0 ? <span>{detectors.length} detectors</span> : null}
            {snapshot ? (
              <span>
                {snapshot.label} {shortCommit(snapshot.commit)} {formatDate(snapshot.date)}
              </span>
            ) : null}
          </>
        }
      >
        <SnapshotSwitch snapshots={manifest?.snapshots ?? []} current={snapshot?.label} hrefFor={hrefFor} />
      </PageHeader>

      {total > 0 || comparison?.gone.length ? (
        <section className={styles.filters} aria-label="Filters">
          <div className={styles.filterRow}>
            <span className={styles.filterLabel}>Detector</span>
            <div className={styles.options}>
              <AppLink href={filterHref({ detector: "" })} className={styles.option} aria-current={detector === "" ? "true" : undefined} scroll={false}>
                all <span className={styles.optionCount}>{filterFindings.length}</span>
              </AppLink>
              {detectors.map((entry) => (
                <AppLink
                  key={entry.value}
                  href={filterHref({ detector: entry.value === detector ? "" : entry.value })}
                  className={styles.option}
                  aria-current={entry.value === detector ? "true" : undefined}
                  scroll={false}
                >
                  {entry.value} <span className={styles.optionCount}>{entry.count}</span>
                </AppLink>
              ))}
            </div>
          </div>
          <div className={styles.filterRow}>
            <span className={styles.filterLabel}>Category</span>
            <div className={styles.options}>
              <AppLink href={filterHref({ category: "" })} className={styles.option} aria-current={category === "" ? "true" : undefined} scroll={false}>
                all
              </AppLink>
              {categories.map((entry) => (
                <AppLink
                  key={entry.value}
                  href={filterHref({ category: entry.value === category ? "" : entry.value })}
                  className={styles.option}
                  aria-current={entry.value === category ? "true" : undefined}
                  scroll={false}
                >
                  {entry.value.replace(/_/g, " ")} <span className={styles.optionCount}>{entry.count}</span>
                </AppLink>
              ))}
            </div>
            <div className={styles.moduleFilter}>
              <ParamSelect
                param="module"
                label="Module"
                value={moduleFilter}
                allLabel="all modules"
                options={modules.map((entry) => ({ value: entry.value, label: `${entry.value} (${entry.count})` }))}
                reset={["page"]}
              />
            </div>
          </div>
        </section>
      ) : null}

      {comparison ? (
        <p className={styles.compare}>
          <span className={styles.compareLabel}>Against {comparison.earlier.label}</span>
          <span>
            <b>{fresh.length}</b> new
          </span>
          {gone.length > 0 ? (
            <a href="#gone">
              <b>{gone.length}</b> gone
            </a>
          ) : (
            <span>
              <b>0</b> gone
            </span>
          )}
          <span className="faint">
            {filtered ? "with these filters. " : ""}A finding counts as the same when its detector and its subjects are the same.
          </span>
          <AppLink href={hrefFor(comparison.earlier.label)} scroll={false}>
            Show {comparison.earlier.label}
          </AppLink>
        </p>
      ) : null}

      <div className="grid">
        {total === 0 ? (
          findingsAnalysed(manifest, snapshot) ? (
            <EmptyState title="No findings for this snapshot" mood="calm">
              <p>Completed detector runs reported no findings.</p>
            </EmptyState>
          ) : (
            <EmptyState title="Findings analysis unavailable" command="checky run">
              <p>The export has no completed detector run for this snapshot.</p>
            </EmptyState>
          )
        ) : (
          <Panel
            title="Ranked"
            tag={`${filtered ? `${ranked.length} of ${findings.ranked.length}` : findings.ranked.length}, score = severity x reach x activity x confidence`}
            actions={
              filtered ? (
                <AppLink href={findingsHref(repo, base)} className={styles.clear} scroll={false}>
                  Clear filters
                </AppLink>
              ) : undefined
            }
            flush
          >
            {ranked.length === 0 ? (
              <p className={styles.nothing}>
                No ranked finding matches the filters. {findings.ranked.length} ranked findings exist for this snapshot.
              </p>
            ) : (
              <FindingList repo={repo} notes={shown.map((finding) => finding.id)} persona={persona} />
            )}
            {pages > 1 ? (
              <nav className={styles.more} aria-label="Pages of the ranked findings">
                <span>
                  Rank places {(page - 1) * PAGE + 1} to {(page - 1) * PAGE + shown.length} of {ranked.length}.
                </span>
                {page > 1 ? (
                  <AppLink href={pageHref(page - 1)} scroll={false}>
                    Previous {PAGE}
                  </AppLink>
                ) : null}
                {page < pages ? (
                  <AppLink href={pageHref(page + 1)} scroll={false}>
                    Next {Math.min(PAGE, ranked.length - page * PAGE)}
                  </AppLink>
                ) : null}
              </nav>
            ) : null}
          </Panel>
        )}

        {comparison && gone.length > 0 ? (
          <Panel
            id="gone"
            title={`Gone since ${comparison.earlier.label}`}
            tag={`${gone.length} ${gone.length === 1 ? "finding" : "findings"} of ${comparison.earlier.label} that ${snapshot?.label ?? "this snapshot"} no longer has, with the rank at ${comparison.earlier.label}`}
            flush
          >
            <FindingList repo={repo} notes={gone.slice(0, GONE_OPEN).map((finding) => finding.id)} persona={persona} />
            {gone.length > GONE_OPEN ? (
              <details className={styles.fold}>
                <summary>Show {gone.length - GONE_OPEN} more, one line each</summary>
                <ol className={styles.goneLines}>
                  {gone.slice(GONE_OPEN).map((finding) => (
                    <li key={finding.id}>
                      <span className={styles.goneRank}>{finding.rank ?? "n/a"}</span>
                      <AppLink href={findingHref(repo, finding.id)}>{finding.title}</AppLink>
                      <span className={styles.goneDetector}>{finding.detector}</span>
                    </li>
                  ))}
                </ol>
              </details>
            ) : null}
            <p className="muted">
              A finding counts as gone only when its detector checked this snapshot in full. A detector at its limit of findings per snapshot may still have it, so its findings are not listed here.
            </p>
          </Panel>
        ) : null}

        {unranked.length > 0 ? (
          <Panel title="Without rank" tag={`${unranked.length} candidates that the ranking did not place`} flush>
            <FindingList repo={repo} notes={unranked.map((finding) => finding.id)} persona={persona} />
          </Panel>
        ) : null}

        {notAnalysed.length > 0 ? (
          <Panel title="Not analysed" tag={`${notAnalysed.length}, a source was missing`} flush>
            <p className={styles.warning}>
              These entries say that something could not be analysed. They are not findings about the code, and they do not mean that there is no problem.
            </p>
            <FindingList repo={repo} notes={notAnalysed.map((finding) => finding.id)} persona={persona} />
          </Panel>
        ) : null}
      </div>
    </div>
  );
}
