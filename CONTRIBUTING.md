# Contributing

## Current project stage
The repository is currently a product/architecture specification. Implementation should follow the phased roadmap and preserve the security and consent boundaries.

## Before proposing changes
- Read the product overview, architecture, security/privacy and roadmap documents.
- Keep provider-specific behavior behind adapters.
- Prefer serverless managed services; justify any always-on infrastructure.
- Do not add real AWS identifiers, secrets, user media or consent evidence.
- Use synthetic fixtures for tests.

## Change requirements
- Explain the user-facing behavior and operational impact.
- Include tests or a clear test plan.
- Document API/schema changes.
- Document cost and data-retention implications.
- Keep logging free of audio, transcripts, tokens and presigned URLs.
- Update relevant Markdown when architecture or provider assumptions change.

## Pull request checklist
- [ ] No secrets or private user data.
- [ ] No account-specific AWS identifiers or resource names.
- [ ] Authorization and tenant ownership are enforced server-side.
- [ ] Provider operations are idempotent and bounded.
- [ ] Failure, retry and deletion behavior is documented.
- [ ] Tests use synthetic data.
