Run `python -m ops.configure --help` to create your own ignored `production.json`.
Alternatively set `PORTAL_CONFIG_JSON` to the JSON config, or `PORTAL_CONFIG` to
an absolute path. AWS credentials never belong in this file. The initial release
supports one stack per AWS account, in us-east-1, with a Route53-hosted domain.

The default example hostname is `pre-transfer.example.com`. Pass `--domain` with
your own hostname for deployment. Existing production configuration is not changed
by repository updates.
