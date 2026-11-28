import { Chip } from "@/components/Chip";
import { ModuleList } from "@/components/DriftMarks";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { NoteRef } from "@/components/NoteRef";
import { getManifest, getNoteIndex, getNotes } from "@/lib/board";
import { formatDate, thinkerTypes } from "@/lib/format";
import { str, strList } from "@/lib/payload";
import type { Note } from "@/lib/types";
import { CodeSpans } from "@/components/CodeSpans";

/** What a member note is called in the list: decisions by id, judgments by their verdict. */
function memberLabel(note: Note): string {
  if (note.kind === "adr") return `${str(note.payload.adr_id)}: ${str(note.payload.title, note.summary)}`;
  // a link text shows no code marks: the back-ticks around names of code are dropped
  if (note.kind === "judgment") return str(note.payload.claim, note.summary).replace(/`([^`\n]+)`/g, "$1");
  return note.summary || note.id;
}

/** Members shown before the rest fold away, so a card stays short. */
const MEMBER_PREVIEW = 5;

const MEMBER_GROUP: Record<string, string> = { judgment: "Judgments", adr: "Decisions" };

/** The topics of a repo as cards, for a tab of the findings page. Null when the export holds none. */
export async function TopicList({ repo }: { repo: string }) {
  const [manifest, topics, index] = await Promise.all([getManifest(repo), getNotes(repo, "topic"), getNoteIndex(repo)]);
  if (topics.length === 0) return null;

  const types = thinkerTypes(manifest);
  const sorted = [...topics].sort((a, b) => strList(b.payload.members).length - strList(a.payload.members).length || a.id.localeCompare(b.id));

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Judgments and decisions that belong together, grouped by a model under one heading. Topics cover the latest analysis, so the filters and the snapshot do not apply.
      </p>
      <ol className="grid list-none grid-cols-1 items-start gap-4 sm:grid-cols-2 xl:grid-cols-3">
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
          const dimension = str(topic.payload.dimension);
          const model = str(topic.payload.model);
          const memberLink = (member: { id: string; note: Note | null }) => (
            <li key={member.id}>
              <NoteRef repo={repo} note={member.note} id={member.id} label={member.note ? memberLabel(member.note) : undefined} bare />
            </li>
          );
          return (
            <li key={topic.id} className="flex min-w-0 flex-col gap-3 rounded-lg bg-card p-5 shadow-card">
              <header className="flex flex-col gap-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  {dimension ? <Chip>{dimension}</Chip> : null}
                  {isModel ? (
                    <Chip tone="llm" title={`Title and description written by a model${model ? `: ${model}` : ""}, not measured`}>
                      llm
                    </Chip>
                  ) : null}
                  <span className="ml-auto text-xs text-faint tabular-nums">{formatDate(topic.valid_from)}</span>
                </div>
                <h2 className="text-base leading-snug font-semibold">
                  <NoteLink repo={repo} id={topic.id}>
                    {str(topic.payload.title) || topic.summary || topic.id}
                  </NoteLink>
                </h2>
              </header>

              <p className="text-[13px] leading-relaxed text-muted-foreground">{str(topic.payload.description) ? <CodeSpans text={str(topic.payload.description)} /> : "No description."}</p>

              {modules.length > 0 ? <ModuleList modules={modules} max={6} /> : null}

              <div className="flex flex-col gap-3 border-t pt-3">
                {members.length === 0 ? (
                  <p className="text-[13px] text-muted-foreground">This topic names no member note.</p>
                ) : (
                  [...groups.entries()].map(([group, entries]) => (
                    <section key={group} className="flex flex-col gap-1.5">
                      <h3 className="text-[13px] font-semibold">
                        {group} <span className="font-normal text-faint tabular-nums">{entries.length}</span>
                      </h3>
                      <ul className="flex list-disc flex-col gap-1.5 pl-5 text-[13px] leading-snug marker:text-faint">
                        {entries.slice(0, MEMBER_PREVIEW).map(memberLink)}
                      </ul>
                      {entries.length > MEMBER_PREVIEW ? (
                        <Fold summary={`Show ${entries.length - MEMBER_PREVIEW} more`} contentClassName="mt-1.5">
                          <ul className="flex list-disc flex-col gap-1.5 pl-5 text-[13px] leading-snug marker:text-faint">{entries.slice(MEMBER_PREVIEW).map(memberLink)}</ul>
                        </Fold>
                      ) : null}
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
