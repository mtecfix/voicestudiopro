# Deployment Guide

## Prerequisites
AWS account and approved region; AWS CLI with scoped deployment identity; Node.js LTS; selected IaC tool (CDK/SAM/Terraform); required service availability; separately reviewed provider accounts/API access.

## Environment separation
Create independent development, staging and production environments with separate Cognito pools, S3 buckets, DynamoDB tables, API stages, Lambda functions, queues, workflows, provider secrets, webhook settings, logs and budgets.

## Suggested deployment order
1. Review IAM and KMS requirements.
2. Deploy encrypted storage and lifecycle configuration.
3. Deploy Cognito and API authorization.
4. Deploy queues, state machines and Lambda roles.
5. Deploy API routes and webhook endpoints.
6. Configure Secrets Manager references.
7. Build React SPA and publish to private-origin S3 behind CloudFront.
8. Configure CORS, CSP, TLS and callback URLs.
9. Run smoke tests with synthetic audio fixtures only.
10. Verify alarms, budgets, deletion and recovery.

## CI/CD
Lint, typecheck and unit-test; scan secrets/dependencies; run infrastructure policy checks; require production approval; use CI OIDC short-lived credentials where possible; keep deployment outputs/state private; never upload voice media as CI artifacts.

## Rollback
Version frontend assets and support rapid rollback. Prefer backward-compatible infrastructure and additive schema migrations. Use feature flags or controlled rollout for provider adapter changes.

## Configuration
Use deployment parameters/private configuration. Root .env.example contains placeholders only. Never commit real account IDs, ARNs, resource names, state files or generated deployment outputs.
