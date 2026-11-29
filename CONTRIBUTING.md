# Contributing

Use a focused branch for each change. Describe the business rule and observable
behavior in the pull request, with an example input and expected output when useful.

Before requesting review:

```bash
python3 -m unittest discover -s tests -v
python3 -m retail_etl.cli demo
python3 -m retail_etl.cli run
```

The second load should leave order counts and revenue unchanged. Add tests for new
data rules or failure cases. Keep generated sources, databases, exports, secrets
and credentials out of Git; `.gitignore` already excludes runtime artifacts.

Reviewers should check fact grain, exact currency arithmetic, timestamp ordering,
quarantine behavior, referential integrity and transactional rollback. Record
material model decisions in the README and update the source contracts when
changing the input format.
