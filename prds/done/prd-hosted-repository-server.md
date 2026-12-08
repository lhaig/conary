# PRD: Hosted Conary repository server on Python 3

Status: done (2026-12-08)
Repos: lhaig/conary (main), lhaig/conary-distro (main)

## 1. Introduction

Phase 4 proved that Fedora RPM capsules can be committed to a Conary repository, installed into an empty root and booted. The repository in that proof was `conary/server/server.py`: the standalone single-process server, run on 127.0.0.1 inside the devenv container, with an sqlite database. Nothing outside the container could reach it.

The working set is rMake building from source into a hosted repository and Conary installing the result. Its first step is a repository that runs the way a real one would. This phase stands up that repository:

- a dedicated Lima VM on this Mac (the "repo VM");
- `conary.server.wsgi_dispatcher` under gunicorn;
- nginx in front, terminating TLS;
- PostgreSQL as the repository database.

The phase is done when `run-proof.sh` commits the capsules and group to this repository over HTTPS with authentication, installs the root from it and boots the VM image. Moving the service to a real host (for example the Nomad cluster behind Traefik) is a later deploy step and not part of this phase.

User decisions (2026-12-06): host = local VM first; stack = WSGI + gunicorn + reverse proxy; database = PostgreSQL; done = boot proof through the hosted repository.

## 2. Goals

- G1: The PostgreSQL driver (`conary/dbstore/psycopg2_drv.py`) and the server code paths that only run on PostgreSQL work on Python 3.
- G2: The repository server test suites run against PostgreSQL in the devenv and give the same results as on sqlite, or each difference is listed with a reason.
- G3: The WSGI entry points (`wsgi_dispatcher`, `wsgi_hooks`) run under real gunicorn and pass a client round trip: commit, query, fetch changeset.
- G4: A repeatable script creates the repo VM from nothing (Lima instance, PostgreSQL, gunicorn, nginx with TLS, Conary from this checkout) and a second run is a no-op.
- G5: `run-proof.sh` against the repo VM reports ALL STAGES PASSED, and the QEMU and Lima boots report the expected trove count.

## 3. User stories

### US-001: PostgreSQL driver on Python 3
**Description:** As the repository operator, I want Conary's PostgreSQL driver to work on Python 3 so that the hosted repository can use a database with concurrent writers.

**Acceptance criteria:**
- [ ] `dbstore.connect('conary:pw@localhost:5432/repotest', driver='postgresql')` against a running test cluster returns a connection, and `db.loadSchema()` runs without error.
- [ ] `cu.binary(b'\x00\xff')` stored in a BYTEA column and read back with `cu.frombinary()` returns `b'\x00\xff'` (type `bytes`), not the string `"b'\\x00\\xff'"`. Today `base_drv.frombinary` returns `str(s)`.
- [ ] Creating the full repository schema (`conary.server.schema.loadSchema`) on an empty PostgreSQL database succeeds, and a second call reports the schema as current without changes.
- [ ] A text column round-trips a non-ASCII value (`'Zoë'`) unchanged.
- [ ] `conary_test/dbstoretest.py` passes with the PostgreSQL driver selected (see US-002 for how it is selected).

### US-002: Test harness can use PostgreSQL
**Description:** As a developer, I want the test harness to run repository tests against a throwaway PostgreSQL cluster so that PostgreSQL-only bugs show up in tests rather than in the hosted repository.

**Acceptance criteria:**
- [ ] With `CONARY_TEST_DB=postgresql`, `testutils.sqlharness.start()` starts a private cluster (`initdb` into a temp dir, socket in that dir, random free port), and `getDB(name)` returns an object whose `getDriver()` names the `postgresql` driver. The cluster is stopped and its directory removed at exit, including after a test failure.
- [ ] With the variable unset, behaviour is unchanged: sqlite, and the existing harness py3tests pass.
- [ ] Two `getDB()` calls with different names return separate, empty databases.
- [ ] If `initdb` is not installed, the harness raises a SkipTestException naming the missing binary rather than an ImportError or a hang.
- [ ] The devenv image contains `postgresql-server`. This is a container change: get user approval in the task before editing `devenv/Dockerfile`.

### US-003: Server suites pass on PostgreSQL
**Description:** As the repository operator, I want the server and netrepos tests to pass on PostgreSQL so that I can trust the hosted repository with real commits.

**Acceptance criteria:**
- [ ] A recorded run of `conary_test/repositorytest/`, `conary_test/netservertest*`, `acltest.py`, `entitlementtest.py`, `dbstoretest.py` and `trovestoretest*` with `CONARY_TEST_DB=postgresql` has no failures that do not also fail on sqlite in the same run. Each remaining PostgreSQL-only difference is fixed or listed in the phase notes with a reason.
- [ ] The Later items for PostgreSQL bytes handling each have a test that fails before the fix: `netserver getPackageBranchPathIds` (`newVal[2] in fileIds` against `frombinary` output), `netauth.listEntitlements` returning bytes, and `server/migrate.py` reading troveInfo version and sourceName as bytes.
- [ ] The sqlite results of the same modules are no worse than baseline t395.

### US-004: WSGI app under real gunicorn
**Description:** As the repository operator, I want the WSGI app to run under gunicorn so that the repository serves requests from several worker processes.

**Acceptance criteria:**
- [ ] `wsgi_dispatcher.application` returns a body of `bytes` items on every path, including the "CONARY_VHOST_DIR is not set" 500 response (today it returns a list of `str`, which a Python 3 WSGI server rejects).
- [ ] A py3test starts real gunicorn (2 workers) on a free port with `CONARY_VHOST_DIR` pointing at a temp vhost dir whose config uses PostgreSQL from US-002. A `netclient` then commits a small changeset (for example the testcase trove), `getTroveLeavesByLabel` returns it, and `createChangeSet` fetches it back with matching file contents.
- [ ] Four concurrent clients committing different troves all succeed, and the repository then lists all four.
- [ ] A request for a host not in the vhost dir returns 404, not 500.
- [ ] The test skips with a reason, rather than failing, when gunicorn is not installed.

### US-005: TLS and authentication behind nginx
**Description:** As the repository operator, I want the repository reachable only over HTTPS with a password so that commits are authenticated and credentials are not sent in clear text.

**Acceptance criteria:**
- [ ] With nginx using `extra/repos/nginx-includes` and a certificate from a local test CA, a client whose `trustedCerts` lists that CA commits and reads over `https://`. The same client without `trustedCerts` fails with a certificate verification error. Verification is never disabled.
- [ ] A commit with a wrong password gets an InsufficientPermission error, and a commit with no credentials is refused.
- [ ] Anonymous read is off: an unauthenticated `conary rq` lists nothing or is refused.
- [ ] The server builds URLs it returns to the client (changeset URLs) from `X-Forwarded-Proto` and the Host header, so they start with `https://` and the public host and port, not `http://127.0.0.1:7720`.
- [ ] Plain `http://` to the nginx port is either refused or redirected to `https://`; gunicorn listens on 127.0.0.1 only.

### US-006: Repo VM provisioning
**Description:** As the operator, I want one script to create and configure the repo VM so that the hosted repository can be rebuilt from nothing and later moved to a real host.

**Acceptance criteria:**
- [ ] `conary-distro/repo-vm.sh up` creates a Lima instance named `conary-repo` (Fedora 45, aarch64, vz, 40 GiB disk) if it does not exist. It installs PostgreSQL, gunicorn, nginx and Conary from this checkout as a source tree on PYTHONPATH (D-2), creates the database, the repository and an admin user, starts all three services under systemd, and prints the HTTPS URL. It never touches the Lima instances `kintrail-srv` or `wander`; a test asserts the script only names `conary-repo`.
- [ ] A second `repo-vm.sh up` with nothing changed exits 0 and changes no package, config or database. The script prints that each step was already done.
- [ ] `repo-vm.sh status` exits 0 only when PostgreSQL, gunicorn and nginx are active and an authenticated HTTPS ping (`conary rq` with the admin user) succeeds.
- [ ] `repo-vm.sh down` stops the instance; `repo-vm.sh destroy` deletes only `conary-repo` and asks for confirmation unless `--yes` is given.
- [ ] Generated secrets (CA key, server key, database password, admin password) are written only to the VM and to `work/repo-vm/` (git-ignored) with mode 600. No secret appears in the repo, in command lines visible in `ps`, or in log files. A test greps the script output and logs for the generated passwords.
- [ ] Conary is updated in the VM from the current checkout by `repo-vm.sh deploy`, which restarts gunicorn and runs the status check.

### US-007: Boot proof through the hosted repository
**Description:** As the distro builder, I want `run-proof.sh` to use the hosted repository so that the whole pipeline is proven against the setup the working set will use.

**Acceptance criteria:**
- [ ] `run-proof.sh --repo hosted` (or `REPO_MODE=hosted`) skips starting the local server. It points `serverrc`/`conaryrc` at the repo VM's HTTPS URL with `trustedCerts` set to the VM's CA, and runs every stage. The default mode stays the local server, unchanged.
- [ ] The run reports ALL STAGES PASSED. `install-root` reports troves 225 of 225 (or the current N+2), `boot-qemu` reports `OK troves=N`, and `boot-lima` reports the same.
- [ ] Re-running the `repo` stage against the already-populated hosted repository commits nothing new and exits 0 (resume works over HTTPS).
- [ ] The devenv container reaches the repo VM. How this works (Lima port forward to the host, then `host.docker.internal` from the container) is recorded in the conary-distro README. A failure to reach it stops the run in the `repo` stage with a message naming the URL.
- [ ] The repository commit stage time over HTTPS is recorded next to the 515 s local figure. No target, just the number.

## 4. Functional requirements

- FR-1: `base_drv.frombinary` and the PostgreSQL driver return `bytes` for BYTEA columns on Python 3.
- FR-2: Repository schema creation and the version check work on an empty PostgreSQL database.
- FR-3: The test harness selects sqlite or PostgreSQL with `CONARY_TEST_DB`; sqlite stays the default.
- FR-4: Each PostgreSQL throwaway cluster is private to one harness process and removed at exit.
- FR-5: Every WSGI response body produced by `wsgi_dispatcher` and `wsgi_hooks` is an iterable of `bytes`.
- FR-6: The WSGI app works with more than one gunicorn worker. No per-process state may be assumed shared between requests.
- FR-7: Client-visible URLs built by the server honour `X-Forwarded-Proto` and `X-Forwarded-Host` from the local nginx.
- FR-8: The hosted repository requires authentication for read and write.
- FR-9: TLS certificate verification stays on in every client configuration; trust comes from `trustedCerts`.
- FR-10: The repo VM is created, updated and checked only through `repo-vm.sh`, which is idempotent.
- FR-11: Secrets never enter git, process argument lists or logs.
- FR-12: `run-proof.sh` supports local and hosted repository modes; local stays the default.
- FR-13: Provisioning reuses the shipped deploy files in `extra/repos/` (gunicorn.conf, nginx-includes, nginx-globals, conary-repos.sysconfig) where they fit. Changes to them are made in the repo, not only in the VM.

## 5. Non-goals

- Deploying to the Nomad cluster, Traefik, a public DNS name or a public certificate.
- `conary mirror` and repository replication.
- Conary proxy and proxy chaining (Later item from 3.51).
- The web repository browser (Later decision 2026-11-29: build a new one later).
- MySQL and pgpool drivers.
- Migrating existing Python 2 repository databases (no legacy deployments exist).
- rMake. It is the next phase.
- Performance tuning beyond recording the commit-stage time.
- Signing troves with a repository key.

## 6. Technical considerations

- **Current state:** `server.py` (standalone, sqlite) is what Phase 4 used. `wsgi_hooks.py` already ran under the harness's stdlib WSGI stand-in (`test_serves_wsgi_hooks_config`). The harness's gunicorn and nginx classes are stand-ins, so real gunicorn and nginx have never run on Python 3. `testutils/sqlharness.py` says "PostgreSQL and MySQL are not supported."
- **Known PostgreSQL-only bugs (from Later):**
  - `base_drv.frombinary` returns `str(s)`, giving `"b'...'"` strings;
  - `netserver getPackageBranchPathIds` relies on `frombinary`, so its preference check fails silently;
  - `netauth.listEntitlements` returns bytes;
  - `server/migrate.py` lines 428/445 and 733/736 mix bytes and str;
  - `transport.py` 141/144 puts `b'...'` into X-Conary-Entitlement (entitlements are not required by this phase, but the header is on the auth path).
- **Driver:** `psycopg2_drv.py` imports psycopg2, which is already in the devenv image. `postgresql_drv.py` imports the long-dead `pgsql` module; check which name `driver='postgresql'` resolves to before porting. Port only the psycopg2 path.
- **Software versions:** look up the PostgreSQL, gunicorn and nginx versions Fedora 45 ships at task time; do not assume them.
- **Networking:** Lima vz forwards guest ports to the host's 127.0.0.1. Docker Desktop containers reach the host through `host.docker.internal`. The certificate must name the host the container uses, or `serverName` / `repositoryMap` must line up with it. Confirm this path works in the first VM task before building on it.
- **Label:** the hosted run keeps `localhost@bootstrap:fc45` (D-1); the serverName is independent of the URL.
- **Safety:** the user's Lima instances `kintrail-srv` and `wander` must never be started, stopped or edited. A repo VM bug must not be able to delete anything outside `conary-repo` and `work/repo-vm/`.
- **Constraints carried over:** do not edit source while a baseline runs; ask before container changes (US-002); signature verification must not be weakened; never rm a CONARY entry.

## 7. Success metrics

- `run-proof.sh` in hosted mode: ALL STAGES PASSED, and both boots report the expected trove count.
- The PostgreSQL run of the US-003 modules has zero failures beyond the sqlite failures in the same run.
- The real-gunicorn py3test, including concurrent commits, passes in the devenv.
- A full conary_test baseline after the phase is no worse than t395 (2759 passed, 2 known failures).
- `repo-vm.sh up` from nothing to a passing `status` completes unattended.

## 8. Decisions (were open questions, answered 2026-12-06)

- D-1 (OQ-1): The hosted run keeps the label `localhost@bootstrap:fc45`. The real server name comes with the distro rename.
- D-2 (OQ-2): Conary runs on the repo VM as a source tree on `PYTHONPATH`, with the C extensions built in place. `repo-vm.sh deploy` copies the current checkout in. RPM or self-hosted install comes later.
- D-3 (OQ-3): No anonymous read. Read and write both require authentication.
- D-4 (OQ-4): The `conary-repo` Lima instance gets a 40 GiB disk.

## 9. Outcome (2026-12-08)

`conary-distro/run-proof.sh --clean --repo hosted` passes all nine stages in
836 s against the Lima VM `conary-repo` (Fedora 45, PostgreSQL, gunicorn
behind nginx with TLS from a private CA), reached from the container as
https://host.docker.internal:8443/conary/. The repo stage commits 223
capsules in 661 s (local server: 515 s); both boots report
BOOTSTRAP-SELFTEST OK troves=225. nginx logged 450 changeset PUTs and 449
changeset GETs on the https URL and no errors. A re-run of the repo stage
skips all 223 in 1 s. The conary_test baseline matches 2026-12-05 per test
(2760 passed with the new testCommitThroughProxy, 71 skipped, the same 2
known failures, no crashes).

Deviations and decisions:
- TLS verified by default (5.6a): a client without trustedCerts now verifies
  against the system store instead of connecting unverified; there is no
  opt-out. Server-side upstream fetches (password URL, entitlements, proxy
  upstreams) take the server's trustedCerts.
- Commit races on PostgreSQL (5.5a, 5.5b): commits stay unserialised;
  unique-violation losers are retried within deadlockRetry, and FilePaths,
  LabelMap and FlavorMap gained unique indexes.
- Pre-existing proxy holes closed (5.6c, 5.6d, user decision): the PUT relay
  only forwards upload URLs the upstream issued, and a proxy talks only to
  upstreams in a new allowlist option (default empty, refuse all).
- Container reaches the VM through Docker Desktop's host relay to the
  127.0.0.1-only Lima forward; nothing is exposed on the LAN.
- Secrets (CA key, admin password) live only in the VM and in
  work/repo-vm/ (0700, files 0600).
- Later: conarycfg/_getOpener has no trustedCerts; DNS rebinding of the
  proxy's name checks.
