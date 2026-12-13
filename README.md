# Sheen Knowledge

A reusable engineering knowledge ecosystem built with GitHub Spec Kit.

## Components

- Bundles
- Workflows
- Custom Steps
- Engineering Standards
- Quality Gates

## Quick start by role

One-page guides for every role bundle (what you get, what you need, how to run your first workflow): [docs/quickstart/](docs/quickstart/README.md). New here? Try the [15-minute demo](demo/README.md).

## Run workflows from a web page

`scripts\sheen.ps1` opens the Sheen UI: pick a workflow, see what it needs on your computer, install only what is missing (after you confirm),
fill in the inputs and run it. See [docs/ui/README.md](docs/ui/README.md). To add or change a workflow so it appears there, see
[docs/ui/adding-a-workflow.md](docs/ui/adding-a-workflow.md). `scripts\setup.ps1` (the older all-in-one setup) still works.

## Install as Spec Kit bundles

Role bundles can be installed with `specify bundle install` from the Sheen catalogs. See [docs/spec-kit-bundles.md](docs/spec-kit-bundles.md).
