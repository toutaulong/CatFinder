# Contributing to CatFinder

## Developer Certificate of Origin (DCO)

All contributions must be signed off. Add a `Signed-off-by` line by committing
with `git commit -s` (or appending the trailer manually):

    Signed-off-by: Name <email>

By signing off you certify the Developer Certificate of Origin 1.1
(https://developercertificate.org/). Contributions without a sign-off are not
merged; CI enforces the trailer.

## Licence

Inbound = outbound: contributions are licensed under GPL-3.0-or-later.

## Before submitting

- Backend: `black --check`, `ruff check`, `mypy`, `pytest` must pass.
- Frontend: `eslint`, `tsc --noEmit`, `vitest run`, `npm run build` must pass.
- Do not change the OpenAPI contract without updating the normative spec, the
  generated TypeScript, and the drift gates.

## Security

Never commit bearer tokens, API keys, contact emails, `.env`, user data, or
`port.json`. Report security issues privately rather than opening a public issue.

## Brand

The CatFinder name and logo are project-owned. Forks and redistributed builds
must not imply endorsement by the original project or its owner.
