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
