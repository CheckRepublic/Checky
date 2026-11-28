import { shellContainer } from "@/components/shell";
import { cn } from "@/lib/utils";
import { BookOpenCheckIcon, CalculatorIcon, CodeXmlIcon, GitCompareIcon, type LucideIcon } from "lucide-react";

const CLAIMS: readonly { icon: LucideIcon; title: string; text: string }[] = [
  {
    icon: CodeXmlIcon,
    title: "Traceable",
    text: "Every statement Checky makes leads back to the lines of code behind it. A click on any finding walks down to the code.",
  },
  {
    icon: BookOpenCheckIcon,
    title: "Deterministic",
    text: "Most thinkers are deterministic. A model is used only where a deterministic approach cannot do the job, and it never decides the order of the findings.",
  },
  {
    icon: CalculatorIcon,
    title: "Ranked",
    text: "Findings are ranked by score: severity, reach, activity and confidence multiplied together.",
  },
  {
    icon: GitCompareIcon,
    title: "Compared",
    text: "Two snapshots of a repository are compared, so you see what drifted between them.",
  },
];

export function HowItWorks() {
  return (
    <section className={cn(shellContainer, "mt-14 flex flex-col gap-6")} aria-labelledby="how-heading">
      <h2 id="how-heading" className="text-[22px] leading-tight font-semibold sm:text-2xl">
        How Checky works
      </h2>
      <div className="grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
        {CLAIMS.map(({ icon: Icon, title, text }) => (
          <div key={title} className="flex min-w-0 flex-col gap-3">
            <Icon className="size-10 stroke-[1.5] text-foreground" aria-hidden="true" />
            <h3 className="text-lg leading-tight font-normal">{title}</h3>
            <p className="text-sm leading-relaxed text-muted-foreground">{text}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
