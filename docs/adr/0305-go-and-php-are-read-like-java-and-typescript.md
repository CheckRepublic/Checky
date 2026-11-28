# 0305. Go and PHP are read like Java and TypeScript

## Status

Accepted. Refines 0032.

## Date

2026-11-28

## Context

Checky read Java and TypeScript. Everything behind the dependency graph works on files, edges and
commits and knows no language: history, metrics, detectors, ranking, drift, briefings. A language
needs four things: a grammar with a query, a rule that turns an import into a file, the names of
test files, and the routes of its web frameworks.

## Decision

- `parse.treesitter` reads `.go` and `.php` with the grammars `tree-sitter-go` and `tree-sitter-php`.
  The symbols have the same shape as for Java.
- PHP names are written with dots. `PhpResolver` is the Java resolver with another rule for what
  counts as a namespace of the repo: the namespace of the type must be one a file declares, and a
  name without a namespace that no file declares is built in.
- Go has its own resolver, because an import names a folder and not a file. A Go file carries
  `names` (what it declares for its package) and refs of the form `alias.Name`. The module paths
  come from every `go.mod` of the snapshot.
- `test.map` knows `_test.go` and `Test.php` as names of test files.
- `parse.treesitter` and `resolve.imports` are 1.1.0.

## Consequences

- Measured without a model: Caddy (429 Go files) gives 1,284 file edges at a resolution rate of
  99.7 percent, Composer (651 PHP files) 1,827 file edges at 98.4 percent. Both run to a briefing.
- Go forbids import cycles between packages. A module cycle in a Go repository comes from a module
  pattern that puts several packages into one module.
- The three checked-in repositories configure no Go or PHP file, and the Java and TypeScript rules are
  untouched, so their findings should stay as they are. This was not measured. Both thinkers run again
  once because of the new version.

## Not built

- Routes: `api.surface` reads Spring and JAX-RS only. Endpoints of Go and PHP frameworks are not
  read, so the drift of endpoints and the test reference over HTTP stay empty there.
- PHP: `use function`, `use const`, `require` and `include`, a name relative to an alias, and
  classes that a framework wires by a string.
- Go: a dot import, a package used only through methods and fields of values, and a local variable
  with the name of an import alias.
- Python.

## Alternatives rejected

- One interface per language before the third language: two more branches in three functions are
  less code than the interface. It pays off with the next language.
- PSR-4 from `composer.json` for PHP: the parser reads every file, so the declared namespace of a
  class is known without it.
- An edge from a Go import to every file of the package: it would make every package a clique for
  reach and cycles.
