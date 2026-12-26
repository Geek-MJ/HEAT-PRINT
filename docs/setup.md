# Running HEATPRINT

[Project](../README.md) · [Architecture](architecture.md) · [Live demo](https://heatprint.onrender.com/)

## Local demo

From the repository root, use Bash with Python 3.12 on `python3`, Node.js 22 or newer and npm. The first run installs the locked server and web dependencies, builds the interface and attempts to download the optional World Bank flare layer. Allow about 47 MB for that layer.

```bash
./start.sh
```

Open [localhost:8000](http://127.0.0.1:8000). If that port is in use, run `PORT=8001 ./start.sh` and open port 8001. Stop the server with Ctrl+C. The app can read its bundled observations offline. The optional satellite background requires internet access.

## Verify the release

To cross-check the published numbers from the repository root, run `python3 scripts/verify_results.py`. It uses only the Python standard library. It checks the stored model identifiers, region splits, counts and review budgets across reports. It does not retrain the model or rerun predictions. See [evaluation](evaluation.md) for the full research procedure.

For the application checks, run the demo first and open another terminal at the repository root.

```bash
.venv-app/bin/python scripts/verify_demo.py
.venv-app/bin/python scripts/check_release.py
.venv-app/bin/python -m pytest tests -q -p no:cacheprovider
(cd web && npm run build)
```

The [GitHub workflow](../.github/workflows/verify.yml) runs these checks on pushes to main and pull requests. One research test requires files outside the demo and will skip without them. The 23 December export supports regression tests. The active public snapshot contains observations from 24 December.

## Public Docker service

```bash
docker build -t heatprint .
docker run --rm -p 127.0.0.1:10000:10000 heatprint
```

Open [localhost:10000](http://127.0.0.1:10000). The [Dockerfile](../Dockerfile) sets `HEATPRINT_PUBLIC=1` and `HEATPRINT_DATA=demo`. Use [health](https://heatprint.onrender.com/api/health) to check availability and [status](https://heatprint.onrender.com/api/status) for data coverage, dates and integrity checks. The [Render configuration](../render.yaml) uses manual deployments.

## Working with new observations

The public release includes precomputed scores. To recompute them, you need a separate research environment using [the ML lockfile](../ml/requirements.lock), frozen weights, the raw source tables and your own credentials. The weights and raw archives are excluded from Git. See [data access](data-sources.md) and [.env.example](../.env.example). Keep credentials out of commits.

| Script | Purpose |
| --- | --- |
| [refresh_snapshot.py](../scripts/refresh_snapshot.py) | Retrieve, score and validate a new snapshot before activating it |
| [fetch_evidence.py](../scripts/fetch_evidence.py) | Request dated imagery for a case |
| [check_outcomes.py](../scripts/check_outcomes.py) | Compare a saved forecast with the next observed result on the target day |
| [evaluate.py](../scripts/evaluate.py) | Rebuild the research evaluation from raw observations and models |
