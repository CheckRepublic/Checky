import { EmptyState } from "@/components/EmptyState";

export default function RepoNotFound() {
  return (
    <EmptyState title="Nothing here" mood="attentive">
      <p>The export of this repository holds no note or view for this address. It may belong to an older export.</p>
    </EmptyState>
  );
}
