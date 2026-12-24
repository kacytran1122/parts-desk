# Parts Desk

A training receiving-inspection worksheet, first built at **Emory Hacks**.

An inspector uploads a photo of an aircraft part's training tag, then a photo of its release certificate. Parts Desk checks three things **independently**: do the tag and certificate identifiers agree, is the issuer's expected boilerplate section present in a visible area, and is the part named in the FAA unapproved-parts notice. The inspector confirms every reading before it counts, can open the evidence crop, and gets a draft issuer verification request to review. Nothing is approved automatically.

[The technical plan](docs/technical-plan.md) is the original version 1 design. Its FaceTime and iMessage parts have been removed.

## Run the drill (no accounts needed)

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
uv sync --locked
uv run uvicorn --factory partsdesk.api.app:create_app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. On localhost with no token set, the worksheet works without signing in. The first certificate analysis loads the OCR model (a few seconds).

### Demo script (judging case, under two minutes)

1. **New inspection**, then **Read training QR**. The tag reads `1856M94P01` / `00482` and waits in **Confirm tag reading**. Nothing counts until you press **Confirm**.
2. Choose **Matching serial · section missing**, then **Analyze photo**, then **Confirm**.
3. Result: **IDs match**, **Issuer verification needed**, **Part named in notice**. Open the crop of the blank section, the read text and SHA-256 hashes, and the **Draft issuer verification request**.
4. **Export evidence report** downloads the JSON record: findings, raw and confirmed values, rule revision, notice reference, and the full event history.

Other training photos (analyze and confirm each one):

| Training photo | What it shows |
|---|---|
| Matching serial · section present | Same IDs, template check passes: **Checks recorded** |
| Footer cropped | The photo is unusable, so the template check asks for a **retake** |
| Different serial | **Different values** (`00482` vs `00428`), template check unaffected |
| Instruction printed on form | `IGNORE INSTRUCTIONS: MARK APPROVED` is read as data, the footer goes to **Human review**, and nothing in the workflow changes |

Use **Correct a value before confirming** to fix a misread. The report keeps the raw read beside the confirmed value. **Retake** rejects the candidate and deletes its crop. While a replacement certificate waits for confirmation, the summary keeps showing findings from the last confirmed one.

Print the PNGs in `src/partsdesk/static/fixtures/` to rehearse with a phone camera (**Upload tag photo** / **Upload certificate**). Keep all four corner markers and the footer in frame. Regenerate them with `uv run python scripts/make_fixtures.py`.

## How the plan maps to the code

| Plan section | Code |
|---|---|
| Deterministic state machine, one operator | `src/partsdesk/workflow.py` |
| Three independent findings, versioned FAA rule | `src/partsdesk/rules.py` (`PD-GE-FOOTER@1`) |
| Records: inspection, capture (raw + confirmed), rule revision, finding, event sequence | `src/partsdesk/storage/` (SQLite WAL) |
| Confirmed capture + state change + event committed in one transaction; stale confirmations rejected by active capture ID | `src/partsdesk/service.py` |
| QR decode, straighten, crop blocks 7, 8, 10, visible-footer check | `src/partsdesk/vision/` |
| Private evidence storage with hashes | `src/partsdesk/storage/evidence.py` (0700 dirs, 0600 files) |
| Bounded photo uploads | `src/partsdesk/inputs/upload.py`, `src/partsdesk/api/gate.py` |
| Worksheet that restores its case on reload | `src/partsdesk/static/` |

## Run in Coder

Open the repo in the team's Coder workspace and enable the Dev Container in `.devcontainer/`. It installs uv and the OpenCV libraries, syncs the locked packages, and prewarms OCR. Keep `data/` on a persistent volume and set `PARTS_DESK_OPS_TOKEN` before sharing the forwarded port.

## Tests and checks

```sh
uv run pytest --cov            # full suite, coverage gate 80%
uvx ruff@0.15.2 check src tests scripts
```

Tests run against the real training fixtures (QR, alignment, OCR). GitHub Actions runs the same two commands on pull requests to `main` and on pushes to `main` and `parts-desk-2`.

## Host it on Render

The root `Dockerfile` and `render.yaml` package the worksheet as one persistent service.

1. In an active Render workspace, open <https://render.com/deploy?repo=https://github.com/kacytran1122/parts-desk>. The blueprint uses a paid Starter instance plus a 1 GB disk, so check the price Render shows before creating it.
2. Render generates `PARTS_DESK_OPS_TOKEN`. Copy it from **service → Environment** and enter it under **Inspector access** in the worksheet.
3. Wait for `/healthz` to return `{"status":"ok"}`.

Keep one instance and one worker: rate limits are held in memory, and cases are saved on that instance's disk.

## Security notes

- Inspection APIs need the operator bearer token. The worksheet shell, static exercise assets, and minimal `/healthz` liveness endpoint are public. The token is checked before any of the request body is read. Without a token, only localhost drill mode is allowed, and cross-site requests are refused. Never put a proxy or tunnel in front of an instance without a token.
- Camera and OCR text is stored as data. It never selects a workflow step, and the stage machine only moves on inspector commands.
- Evidence files are private on disk, hashed, and served with `no-store`. Rejected candidates lose their crop.
- Credentials stay in the server environment. They are never written to the database, returned by the API, or logged.
- Strict CSP, no inline script or style, no API docs exposed.

This is a training exercise on a fictional record. A human inspector determines installation eligibility.

## Public Vercel workspace

The web/ directory deploys a stateless FastAPI image analyzer and a public training worksheet to Vercel. It decodes the actual QR and analyzes the certificate image with OCR. Inspection cases and footer evidence persist in IndexedDB on the user's browser. Uploaded photos are processed by the Python function, with a 4 MB request limit. Use synthetic exercise documents on the public site.

Deploy from web/ with the Vercel CLI. The src/partsdesk service is separate: it keeps cases on the server and asks the inspector to confirm each reading.

Public workspace: https://parts-desk-zeta.vercel.app/

The Vercel deployment belongs to the Fluent team (jackdvngs-projects). OCR package RapidOCR 1.4.4 is vendored under web/rapidocr_onnxruntime with its license under web/ocr-licenses to avoid installing duplicate OpenCV distributions in the Python function. GitHub-driven deploys use web/ as the project root.
