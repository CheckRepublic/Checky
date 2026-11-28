"use client";

import { useParams } from "next/navigation";

import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { orgHref } from "@/lib/links";

// not-found files get no params prop, so the org comes from the route.
export default function OrgNotFound() {
  const { org } = useParams<{ org?: string }>();
  return (
    <EmptyState
      title="Nothing here"
      mood="confused"
      action={
        <Button asChild>
          <AppLink href={org ? orgHref(org) : "/"}>{org ? "Back to the overview" : "Back to the repositories"}</AppLink>
        </Button>
      }
    >
      <p>The summary of this organisation holds no view for this address.</p>
    </EmptyState>
  );
}
