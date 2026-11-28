import { AppLink } from "@/components/AppLink";
import { Button } from "@/components/ui/button";
import { Pagination, PaginationContent, PaginationEllipsis, PaginationItem } from "@/components/ui/pagination";

/** Page numbers to show: the first, the last and two around the current one, with null for a gap. */
function pageWindow(page: number, pages: number): (number | null)[] {
  const wanted = [...new Set([1, page - 1, page, page + 1, pages])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const out: (number | null)[] = [];
  for (const n of wanted) {
    const last = out.at(-1);
    if (typeof last === "number" && n - last > 1) out.push(n - last === 2 ? last + 1 : null);
    out.push(n);
  }
  return out;
}

interface PagingProps {
  page: number;
  pages: number;
  /** First and last rank of this page, and the length of the whole list. */
  from: number;
  to: number;
  total: number;
  hrefFor: (page: number) => string;
}

/** Pages of the ranked list. Hidden when everything fits on one page. */
export function Paging({ page, pages, from, to, total, hrefFor }: PagingProps) {
  if (pages <= 1) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <span className="text-sm text-muted-foreground tabular-nums">
        Ranks {from} to {to} of {total}
      </span>
      <Pagination aria-label="Pages of the ranked findings" className="mx-0 w-auto">
        <PaginationContent>
          {page > 1 ? (
            <PaginationItem>
              <Button asChild variant="ghost" size="sm">
                <AppLink href={hrefFor(page - 1)} scroll={false} aria-label="Previous page">
                  Previous
                </AppLink>
              </Button>
            </PaginationItem>
          ) : null}
          {pageWindow(page, pages).map((number, index) =>
            number === null ? (
              <PaginationItem key={`gap-${index}`}>
                <PaginationEllipsis />
              </PaginationItem>
            ) : (
              <PaginationItem key={number}>
                <Button asChild variant={number === page ? "outline" : "ghost"} size="icon-sm">
                  <AppLink href={hrefFor(number)} scroll={false} aria-current={number === page ? "page" : undefined} className="tabular-nums">
                    {number}
                  </AppLink>
                </Button>
              </PaginationItem>
            ),
          )}
          {page < pages ? (
            <PaginationItem>
              <Button asChild variant="ghost" size="sm">
                <AppLink href={hrefFor(page + 1)} scroll={false} aria-label="Next page">
                  Next
                </AppLink>
              </Button>
            </PaginationItem>
          ) : null}
        </PaginationContent>
      </Pagination>
    </div>
  );
}
