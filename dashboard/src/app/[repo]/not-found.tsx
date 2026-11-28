"use client";

import { useParams } from "next/navigation";

import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";

// not-found files get no params prop, so the repo comes from the route.
export default function RepoNotFound() {
  const { repo } = useParams<{ repo?: string }>();
  return (
    <EmptyState
      title="Nothing here"
      mood="confused"
      action={
        <Button asChild>
          <AppLink href={repo ? `/${repo}` : "/"}>{repo ? "Back to the overview" : "Back to the repositories"}</AppLink>
        </Button>
      }
    >
      <p>This repository export holds no note or view for this address. It may belong to an older export.</p>
    </EmptyState>
  );
}
