Write a runbook entry for rotating the database credentials described below. Return only the runbook entry, in Markdown.

Facts:
- creds live in AWS Secrets Manager, secret name prod/orders-db
- app pods read secret at startup only
- rotation must be done in a maintenance window, two users (orders_app_a, orders_app_b) alternate
- steps: set the inactive user's new password in Postgres, update the secret, rolling restart deployment orders-api, verify connections in pg_stat_activity, then revoke old password
- if restart fails, roll back the secret to previous version (AWSPREVIOUS stage)
