// Class strings shared by the header pieces and the layouts.

/**
 * Page width and side padding. Header rows and <main> use the same box so their edges line up.
 * The cap is the 1280px content column of Check24 plus the side padding, so the content itself is 1280 wide.
 */
export const shellContainer = "mx-auto w-full max-w-[1328px] px-4 sm:px-6";

/**
 * The content area. A page that needs the full window width (the map canvas)
 * puts `data-shell-wide` on any element it renders, and :has() lifts the cap,
 * so the layout needs no knowledge of the page.
 */
export const shellMain = `${shellContainer} min-w-0 pt-6 pb-12 has-[[data-shell-wide]]:max-w-none`;

/*
  The global focus outline uses --ring, a blue that vanishes on the brand bar.
  Every control on the bar swaps it for a white outline; the Button ring is
  switched off so the two do not stack.
*/
export const brandFocus =
  "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-brand-foreground focus-visible:ring-0";

/** Quiet control on the brand bar: white text, translucent white on hover and while its menu is open. */
export const brandGhost =
  "text-brand-foreground no-underline transition-colors hover:bg-brand-muted hover:text-brand-foreground aria-expanded:bg-brand-muted";

/**
 * For a block inside a full-width <main>: lines up with the header box. The
 * inner width is the header box minus its side padding (2 x 1.5rem), and below
 * that width the padding of <main> itself does the same job.
 */
export const shellWideAlign = "mx-auto w-full max-w-[1280px]";

/**
 * An icon with a small label under it, the way Check24 draws "Mein Konto" and
 * friends. Below sm only the icon stays; the label then becomes sr-only, and
 * `relative` keeps that absolutely positioned label from widening the page.
 */
export const headerItem =
  "relative inline-flex h-14 min-w-14 shrink-0 flex-col items-center justify-center gap-1 rounded-lg px-2 text-xs leading-none font-normal whitespace-nowrap [&_svg]:size-6 [&_svg]:shrink-0 max-sm:h-10 max-sm:min-w-10 max-sm:px-1.5 max-sm:[&_svg]:size-5";

/** The label under a header item's icon. */
export const headerItemLabel = "max-w-24 truncate max-sm:sr-only";
