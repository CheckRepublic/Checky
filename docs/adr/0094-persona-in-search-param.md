# 0094. Persona in the search param

## Status
Accepted

## Date
2026-11-28

## Context
A reader chooses a role: CTO, developer, newcomer or architect. The role changes what a view shows first. The choice must survive navigation and must be shareable as a link. Layouts in the App Router do not receive search params.

## Decision
The role is the search param `persona`. The default `cto` is left out of the URL. Pages read it on the server with `parsePersona`. The client component `AppLink` wraps the Next.js link and adds the current persona to every internal href. All links inside the app, including `NoteLink` and the navigation, use `AppLink`. The switch in the top bar is a set of links to the current path with another persona.

## Consequences
- A link carries the role, and the server can render the right view without client state.
- Every internal link must go through `AppLink` or `NoteLink`. A plain link drops the role.
- `AppLink` reads the search params on the client, so it sits inside a Suspense boundary with a plain link as fallback.

## Alternatives rejected
- A cookie: not visible in a shared link, and two tabs cannot show two roles.
- A path segment `/[repo]/[persona]/...`: doubles every route for a value that most pages only pass on.
- Client state: lost on reload and unknown to the server.
