# PRD: rMake e2e mode isolation

## 1. Introduction

After 7.6, running the whole rMake e2e directory with `E2E_REPO=hosted` gave 26 passed and 1 failed: `test_node_loss_fails_the_job_and_the_server_survives` (rmake_test/e2e/test_e2e.py:98). `test_e2e.py` is the local-mode test, but its `driverOutput` fixture runs `driver.sh` with the inherited environment. Under `E2E_REPO=hosted` the local test therefore drives a hosted run, which skips the local-only steps (rq of the local repository, the committed marker, node loss: driver.sh lines 649-694) and fails on the missing markers. `test_e2e_hosted.py` already sets `E2E_REPO=hosted` explicitly. User decision 2026-12-18: add this as a task.

## 2. Goals

- `test_e2e.py` always runs the driver in local mode, whatever `E2E_REPO` the caller exported.
- Running the e2e directory with or without `E2E_REPO=hosted` passes in full.

## 3. User stories

### US-001: The local e2e test pins local mode
**Acceptance criteria:**
- [ ] `test_e2e.py`'s fixture passes `E2E_REPO=local` to `driver.sh` (and does not pass hosted-only variables such as `REPO_URL` through).
- [ ] A fast test (no driver run) shows the environment the fixture would hand to driver.sh has `E2E_REPO=local` when the caller exported `E2E_REPO=hosted`; it fails with the old inherited environment.
- [ ] `devenv/run-rmake --root env E2E_REPO=hosted sh -c 'cd /tmp && python3 -m pytest -q -p no:cacheprovider -c /rmake/pytest.ini /rmake/rmake_test/e2e'` passes in full (no failures), and the same without `E2E_REPO` passes.

## 4. Functional requirements

- FR-1: Test-only change in rmake_test/e2e; no change to driver.sh behaviour.
- FR-2: The new fast test is shown to fail with the old fixture (container-local copy, never the working tree).

## 5. Non-goals

- Node-loss coverage against the hosted repository (the node-loss path does not depend on the repository; add it later only if needed).

## 6. Technical considerations

- The hosted run writes test troves to localhost@rmake:e2e only; nothing to fc45, fc45-devel or group-bootstrap.

## 7. Open questions

- None.
