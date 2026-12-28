# Infrastructure

Infrastructure code is not yet included. This directory is reserved for environment-neutral AWS IaC.

Expected future structure:
- reusable constructs/modules for Cognito, API Gateway, Lambda, S3, DynamoDB, SQS, Step Functions and CloudWatch;
- separate development, staging and production deployment stacks;
- parameterized region and account settings;
- least-privilege IAM and encrypted private media storage;
- automated policy checks.

Never commit real account IDs, ARNs, bucket names, deployment outputs, state files, credentials or CDK context. Use synthetic values in examples and keep actual configuration in private deployment systems.
