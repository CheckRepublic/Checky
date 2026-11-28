import { cn } from "@/lib/utils";

/*
  The CHECKY wordmark. The artwork is the team's own file (public/checky/logo.svg,
  one navy fill), used as a mask so the mark takes `currentColor`: white on the
  brand bar, and any other colour wherever else it is placed. Inlining the
  50 KB of paths in every page's HTML would cost more than one cached request.
*/
export function Logo({ className, title = "Checky" }: { className?: string; title?: string }) {
  return (
    <span
      role="img"
      aria-label={title}
      className={cn("block aspect-[4148/1004] h-8 bg-current [mask:url(/checky/logo.svg)_center/contain_no-repeat]", className)}
    />
  );
}
