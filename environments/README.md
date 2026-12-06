Run `python configure.py --help` to create your own ignored `production.json`.
Alternatively set `PORTAL_CONFIG_JSON` to the JSON config, or `PORTAL_CONFIG` to
an absolute path. AWS credentials never belong in this file. The initial release
supports one stack per AWS account, in us-east-1, with a Route53-hosted domain.
