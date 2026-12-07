# Research snapshot

`explorer.json` is the frozen deployable research bundle, including model
coefficients, 2,529 player-cohort records and 60,246 game observations. The SHA-256
is checked during releases and CI. The application does not scrape on startup.

Sources recorded in the bundle:

- [Verbal Commits](https://www.verbalcommits.com/transfers): reported entry dates.
- [sportsdataverse ESPN box-score archive](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_mens_college_basketball_player_boxscores): game observations.
- [CollegeBasketballData](https://collegebasketballdata.com/): team ratings.
- High-school height/recruiting records matched during the original research.

Public availability does not mean public-domain ownership. The MIT code license
excludes third-party data; consult source terms for redistribution or commercial
use. No API credentials, private visitor data or chat history are included.

The bundle contains later draft outcomes for an explicit retrospective reveal.
They are excluded from analysis-tool responses and from Glue/Context exports.
Models were trained retrospectively, with each athlete excluded from their own
training fold. The deployment reproduces this frozen demo, not the complete raw
collection or training pipeline. `research/prepare.py` preserves the original transform,
but retraining requires the separately collected source inputs it names.

Reported dates are not official NCAA timestamps. Same-day games are excluded.
Recruiting/height values are high-school records, not certified point-in-time
archives. Similarity is descriptive; ranking is neither causal nor calibrated.

## Offline Context datasets

Open an answer's context map and expand **Datasets · identifiers and offline
downloads**. Download any of the five tables as CSV, or download the ZIP containing
all tables, a manifest with column descriptions/checksums, and this provenance
file. The UI shows logical dataset IDs, deployed Glue table ARNs and any matching
retrieved Context node IDs. AWS request IDs identify calls, not datasets.

These exports contain the same rows used by Context ingestion, generated from
`ops/build/context_data.py`. They represent the current frozen snapshot, not a
historical archive of each answer or byte-for-byte copies of S3 Parquet objects.
Later outcomes are excluded. Empty CSV fields are null; joins use `player_id`.
For an earlier selected date, filter games strictly before that date and the
player's cutoff. Entry metrics are totals at entry, not at an earlier slider date.

Run `python -m ops.build.datasets` to generate downloads locally. Local launch,
bootstrap and web deployment also generate them automatically. Generated files
are ignored by Git. Content-addressed filenames and SHA-256 checksums let you
verify exported versions. `python -m ops.deploy.static_assets` publishes only UI
and downloads to the configured AWS account; it does not update Runtime/Lambda.
