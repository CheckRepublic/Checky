import { redirect } from "next/navigation";

// The Ask page is gone: questions are asked in Checky's chat, and their answers open on the board of his
// desk over the current page (docs/adr/0320). Old links still work. With ?answer=<id> they open the desk
// with that answer on the start page of the repository; without one, the desk with the history. The
// persona of the link stays.

const single = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

export default async function AskPage(props: PageProps<"/[repo]/ask">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const params = new URLSearchParams();
  const answer = single(searchParams.answer);
  if (answer) params.set("answer", answer);
  else params.set("desk", "history");
  const persona = single(searchParams.persona);
  if (persona) params.set("persona", persona);
  redirect(`/${encodeURIComponent(repo)}?${params.toString()}`);
}
