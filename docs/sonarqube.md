# SonarQube Cloud: configuration and what is verified

## What is in the repo

* `sonar-project.properties`: project key `mohanarora3_night-court`, organization
  `mohanarora3`, sources (`nightcourt`), tests
  (`tests`), Python 3.10, coverage path, and exclusions for the fixture, state,
  logs and reports.
* `.github/workflows/ci.yml`: ruff, mypy, pytest with coverage, then the
  SonarSource scan and quality-gate actions. Both Sonar steps are gated on
  `SONAR_TOKEN` being set, so the workflow does not pretend a gate passed when
  no project is connected.
* `nightcourt/adapters/sonarqube.py`: reads a real gate over the Web API at
  `GET {host}/api/qualitygates/project_status?projectKey={key}` with a token.

## Steps to make the gate real

1. Sign in to SonarQube Cloud with the GitHub account that owns the repository.
2. Import the repository as a project; note the project key and organization
   (already set: key `mohanarora3_night-court`, organization `mohanarora3`).
3. Create a user token in SonarQube Cloud.
4. In the GitHub repository, add repository secrets `SONAR_TOKEN` and
   `SONAR_HOST_URL`.
5. Push to `main`. The workflow runs the scan and the quality-gate action.
6. Set the same values locally and confirm the adapter reports live:

```sh
export SONAR_TOKEN=...        # never in a file, never in a commit
export SONAR_HOST_URL=https://sonarcloud.io
# nightcourt.json: adapters.sonarqube.host and .project_key
python3 -m nightcourt --config nightcourt.json doctor
```

7. Read the gate from the API through the adapter, so the claim comes from the
   service rather than from a screenshot:

```sh
python3 - <<'PY'
from nightcourt.config import load_config
from nightcourt.adapters import SonarQubeAdapter
cfg = load_config("nightcourt.json")
print(SonarQubeAdapter(cfg).quality_gate())
PY
```

## Status

Not run. No SonarQube host, project key or token existed in this environment, so
the gate is **unverified** and no claim of a green gate appears anywhere in the
README, docs or report. `nightcourt doctor` prints the exact missing values.

## Notes

* The quality gate belongs on `main`. Night Court never pushes to `main` itself:
  it commits verified patches on `nightcourt/job-<id>` and opening a pull request
  is a separate, opt-in action. The gate therefore goes green when the branch is
  merged, not when the crew finishes.
* SonarQube's default gate looks at new code. If it reports on coverage, the
  coverage XML from the workflow is what feeds it.
