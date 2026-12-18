# PRD: glibc-devel pin guard tests

## 1. Introduction

The sweep of Phases 7-8 (2026-12-18, progress.md) broke the glibc-devel pin guards that 7.6 added to Warren. Four breaks left the Warren not-slow suite green (786 passed); only `tests/test_devel_manifest.py` touches the guard, and no slow or e2e test runs `commit-devel.sh`. User decision 2026-12-18: add tests for all four.

- M1: `capsule_state.glibc_pin_problem` ordering by raw strings instead of `_natural()`. With glibc 2.44-9 and 2.44-10 on fc45, "9" sorts newest and a stale pin passes.
- M3: `capsule_state.py glibc-pin` returning 0 on a problem. The guard in commit-devel.sh never fires.
- M4: `commit-devel.sh` with `|| die` after glibc-pin replaced by `|| true`. A mismatched glibc-devel is committed to fc45-devel.
- M5: `commit-devel.sh` idempotent skip without the `plan --files` skip-only clause. A release-only re-pin (the 7.6 case) is skipped and the label keeps the old rpm.

## 2. Goals

- Each of the four breaks fails at least one test in the Warren not-slow suite.
- Test-only change; no production behaviour change.

## 3. User stories

### US-001: glibc_pin_problem and its CLI are pinned
**Acceptance criteria:**
- [ ] A case where string and numeric order disagree (for example 2.44-3 and 2.44-10 with the pin at 3): the guard reports a problem. Fails under M1.
- [ ] `capsule_state.py glibc-pin MANIFEST < rq-ls` run as a subprocess exits 1 with the message on stderr for a mismatch and 0 for a match. Fails under M3.

### US-002: commit-devel.sh stops on a bad pin and does not skip a re-pin
**Acceptance criteria:**
- [ ] A copy of commit-devel.sh with a stub lib/repo.sh (pattern of tests/test_commit_capsules_hold.py) and canned rq output exits non-zero before any commit when the runtime glibc release differs from the manifest. Fails under M4.
- [ ] With the devel label at the manifest's Conary versions but an older glibc-devel rpm file name, the script does not take the idempotent skip. Fails under M5.

## 4. Functional requirements

- FR-1: Tests only, in warren/tests; no network, no repository writes, not marked slow.
- FR-2: Each break is shown to fail its test in a container copy, never the working tree.

## 5. Non-goals

- The Koji URL and signing-key path (the sha256 pin already guards the download).

## 6. Technical considerations

- Warren commits end with `Assisted-by: Claude`.

## 7. Open questions

- None.
