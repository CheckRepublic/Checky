import type { Metadata } from "next";

import { Chip } from "@/components/Chip";
import { ModuleList } from "@/components/DriftMarks";
import { EmptyState } from "@/components/EmptyState";
import { LevelChip } from "@/components/LevelChip";
import { ModelText } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { NoteRef } from "@/components/NoteRef";
import { PageHeader } from "@/components/PageHeader";
import { Tiles } from "@/components/Tiles";
import { getManifest, getNoteIndex, getNotes } from "@/lib/board";
import { formatDate, formatInt, thinkerTypes } from "@/lib/format";
import { str, strList } from "@/lib/payload";
import type { Note } from "@/lib/types";

import styles from "./page.module.css";

export const metadata: Metadata = { title: "Topics" };

/** What a member note is called in the list: decisions by id, judgments by their verdict. */
function memberLabel(note: Note): string {
  if (note.kind === "adr") return `${str(note.payload.adr_id)}: ${str(note.payload.title, note.summary)}`;
  if (note.kind === "judgment") return str(note.payload.claim, note.summary);
  return note.summary || note.id;
}

const MEMBER_GROUP: Record<string, string> = { judgment: "Judgments", adr: "Decisions" };

export default async function TopicsPage(props: PageProps<"/[repo]/topics">) {
  const { repo } = await props.params;
  const [manifest, topics, index] = await Promise.all([getManifest(repo), getNotes(repo, "topic"), getNoteIndex(repo)]);
  const name = manifest?.display_name ?? repo;

  if (topics.length === 0) {
    return (
      <div className="stack">
        <PageHeader eyebrow="Topics" title={name} />
        <EmptyState title="No topic yet" command="checky run">
          <p>A topic gathers several judgments and decisions under one heading. A model writes topics in the last build stage, and the export holds none.</p>
        </EmptyState>
      </div>
    );
  }

  const types = thinkerTypes(manifest);
  const sorted = [...topics].sort((a, b) => strList(b.payload.members).length - strList(a.payload.members).length || a.id.localeCompare(b.id));
  const memberCount = new Set(sorted.flatMap((topic) => strList(topic.payload.members))).size;
  const dimensions = [...new Set(sorted.map((topic) => str(topic.payload.dimension)).filter(Boolean))].sort();

  return (
    <div className="stack">
      <PageHeader eyebrow="Topics" title={`Topics in ${name}`} meta={<span>{dimensions.length > 0 ? dimensions.join(", ") : "no dimension stated"}</span>} />

      <Tiles
        items={[
          { label: "Topics", value: formatInt(sorted.length), hint: "written by a model" },
          { label: "Member notes", value: formatInt(memberCount), hint: "judgments and decisions" },
        ]}
      />

      <ol className={styles.topics}>
        {sorted.map((topic) => {
          const ids = strList(topic.payload.members);
          const members = ids.map((id) => ({ id, note: index.get(id) ?? null }));
          const groups = new Map<string, { id: string; note: Note | null }[]>();
          for (const member of members) {
            const group = member.note ? (MEMBER_GROUP[member.note.kind] ?? "Other notes") : "Not in the export";
            const entries = groups.get(group);
            if (entries) entries.push(member);
            else groups.set(group, [member]);
          }
          const modules = topic.subject.filter((subject) => subject.type === "module").map((subject) => subject.ref);
          const isModel = types[topic.thinker] !== "deterministic";
          const description = <p className={styles.description}>{str(topic.payload.description) || "No description."}</p>;
          return (
            <li key={topic.id} className={styles.topic}>
              <header className={styles.head}>
                <span className={styles.chips}>
                  <LevelChip level={topic.level} />
                  {str(topic.payload.dimension) ? <Chip>{str(topic.payload.dimension)}</Chip> : null}
                  <span className={styles.when}>{formatDate(topic.valid_from)}</span>
                </span>
                <NoteLink repo={repo} id={topic.id} className={styles.title}>
                  {str(topic.payload.title) || topic.summary || topic.id}
                </NoteLink>
              </header>

              {isModel ? (
                <ModelText type="llm" model={str(topic.payload.model)} note="title and description">
                  {description}
                </ModelText>
              ) : (
                description
              )}

              {modules.length > 0 ? <ModuleList modules={modules} max={8} /> : null}

              <div className={styles.members}>
                {members.length === 0 ? (
                  <p className="muted">This topic names no member note.</p>
                ) : (
                  [...groups.entries()].map(([group, entries]) => (
                    <section key={group} className={styles.group}>
                      <h3 className={styles.groupTitle}>
                        {group} <span>{entries.length}</span>
                      </h3>
                      <ul>
                        {entries.map((member) => (
                          <li key={member.id}>
                            <NoteRef repo={repo} note={member.note} id={member.id} label={member.note ? memberLabel(member.note) : undefined} bare />
                          </li>
                        ))}
                      </ul>
                    </section>
                  ))
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
