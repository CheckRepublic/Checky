import { redirect } from "next/navigation";

// Topics became a tab of the findings page; old links land there.
export default async function TopicsPage(props: PageProps<"/[repo]/topics">) {
  const { repo } = await props.params;
  redirect(`/${repo}/findings#topics`);
}
