import { redirect } from "next/navigation";

// The before/after comparison became a tab of the drift page; old links land there.
export default async function BonusPage(props: PageProps<"/[repo]/bonus">) {
  const { repo } = await props.params;
  redirect(`/${repo}/drift#change-habits`);
}
