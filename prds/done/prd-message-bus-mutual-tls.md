# PRD: rMake message bus mutual TLS

## 1. Introduction

rMake's message bus (`rmake/multinode/server/messagebus.py`, port 50900) carries every build command, job status and result between the rMake server and its build nodes. It is plain TCP with no authentication: any process that can reach the port can register as a node, receive build jobs (job configs, trove lists), or send back results that the dispatcher acts on. Today the bus binds to 127.0.0.1 (6.7), which limits the exposure to the local host. Multi-host builds need the bus on a network address, so this was recorded as a security finding (6.7, D2) to fix first.

User decisions 2026-12-19:
- Mutual TLS: the bus and every client present a certificate signed by a private rMake bus CA. An unknown client cannot complete a connection.
- Credentials are installed out of band: the operator puts a cert, a key (0600) and the CA file on each host and names them in serverrc / noderc. Nothing secret crosses the network to set this up.
- No unauthenticated path, loopback included: the single-host setup uses TLS too.
- Proof: rMake server in one devenv container, rmake-node in a second container on a container network, end to end.

Bus clients today (all go through `rmake/messagebus/busclient.py` `MessageBusClient`):
- the dispatcher (`multinode/server/dispatcher.py`);
- builder proxies (`multinode/server/builderproxy.py`);
- subscribers (`multinode/server/subscriber.py`);
- worker nodes (`multinode/workernode.py`, bus address from `getMessageBusInfo` over `rmakeUrl`);
- the command-line client (`server/client.py:346`);
- `rmake-admin` (`multinode/admin.py:160`).

The listener is `MessageBusListener` / `SessionManager` on the vendored `rmake/lib/_asyncore.py`.

## 2. Goals

- Every connection to the bus is TLS (1.2 or newer) with both sides verified against the rMake bus CA.
- A client without a valid certificate cannot send or receive a single bus message.
- A node can only register under the name in its own certificate.
- The single-host e2e (local and hosted) and a two-container multi-host e2e pass.

## 3. User stories

### US-001: The bus listener requires a client certificate
**Description:** As an operator, I want the bus to refuse any client that has no certificate from the bus CA, so that a stranger on the network cannot join.

**Acceptance criteria:**
- [ ] With serverrc naming `messageBusCert`, `messageBusKey` and `messageBusCA`, the bus listens with TLS; a plain TCP client that connects and sends a bus frame gets no response and is disconnected, and the bus log records the refusal.
- [ ] A TLS client with no certificate, or with a certificate signed by a different CA, fails the handshake; no session is created (no entry in the session list, no `register` processed).
- [ ] A TLS client with a certificate from the bus CA completes the handshake and can register.
- [ ] The listener offers TLS 1.2 or newer only; a TLS 1.1 client fails the handshake.
- [ ] When any of the three settings is missing or the files are unreadable, `rmake-server` refuses to start, with a log line naming the setting. There is no plaintext fallback.

### US-002: Every bus client verifies the bus and presents its own certificate
**Description:** As an operator, I want every rMake component to check it is talking to the real bus, so that a fake bus cannot hand out jobs or collect results.

**Acceptance criteria:**
- [ ] `MessageBusClient` connects with TLS, presents the configured cert/key, and verifies the bus certificate against `messageBusCA` with hostname checking on the configured bus host.
- [ ] A client pointed at a bus whose certificate is signed by another CA, or whose name does not match, fails to connect and logs the reason; it does not fall back to plaintext.
- [ ] The dispatcher, builder proxies, subscribers, worker node, command-line client and `rmake-admin` all connect through this path (no remaining plain `socket.socket()` connect to the bus; a test greps for it).
- [ ] The non-blocking TLS handshake under `_asyncore` completes without busy-looping: a test connects, handshakes and exchanges one message within 5 s, and handles `SSLWantReadError` / `SSLWantWriteError`.

### US-003: A node registers only under its own certificate name
**Description:** As an operator, I want a node's identity bound to its certificate, so that one node cannot pose as another.

**Acceptance criteria:**
- [ ] A node whose certificate CN (or DNS SAN) is `node-a` and whose registration claims `node-a` is accepted.
- [ ] The same node registering as `node-b` is refused, the session is closed, and the bus log names both values.
- [ ] Server-side components (dispatcher, proxies, subscribers) use the server's certificate; a node certificate cannot register as the dispatcher.

### US-004: Certificates for the e2e flow and for operators
**Description:** As an operator, I want a documented way to create the bus CA and per-host certificates, so that I can set up a node without reading the code.

**Acceptance criteria:**
- [ ] A script (rmake `extra/` or `commands/`) creates a bus CA, a server certificate (SAN: given host names/IPs) and a node certificate (CN = node name). Keys are created 0600 in a 0700 directory, and nothing secret is printed.
- [ ] `rmake_test/e2e/driver.sh` creates a throwaway CA and certificates per run under its scratch directory and writes the settings into serverrc and noderc; the local and hosted e2e pass with TLS on.
- [ ] The secret scan in driver.sh (argv sampler, logs, job DB) also checks that no bus private key material appears.
- [ ] Docs (rmake README or docs/) describe the settings, the script, and file permissions.
- [ ] Warren's source stage (`lib/rmake.sh`, which starts its own rMake server and node) creates or uses bus certificates the same way; `run-proof.sh --repo hosted --only source` passes with TLS on.

### US-005: Multi-host proof in two containers
**Description:** As the project owner, I want a build to pass with the node on another host, so that multi-host builds are proven before they are used.

**Acceptance criteria:**
- [ ] A test script starts the rMake server (bus bound to the container's network address) in one devenv container and rmake-node in a second container on a shared container network; a one-C-file build reaches `Built` and is committed, as in the local e2e.
- [ ] From the second container, a plain TCP client and a TLS client with a certificate from another CA are both refused by the bus (asserted in the same run).
- [ ] The run leaves no containers or networks behind.

## 4. Functional requirements

- FR-1: New config keys: serverrc `messageBusCert`, `messageBusKey` and `messageBusCA`; noderc the same three. They are required whenever the bus is used.
- FR-2: TLS 1.2 minimum, `CERT_REQUIRED` on both sides, hostname check on the client, default cipher set (no custom weakening).
- FR-3: No plaintext mode and no opt-out flag.
- FR-4: The node's registered name must equal its certificate's CN (or a DNS SAN).
- FR-5: The bus bind default stays 127.0.0.1. Multi-host is an explicit `messageBusHost` / `--bind` setting.
- FR-6: Each acceptance criterion has a test, and every security check is shown to fail under a mutation that disables it (container copy, never the working tree).
- FR-7: Private keys never appear in argv, logs or output.

## 5. Non-goals

- Authenticating or encrypting `rmakeUrl` (the node-to-server XML-RPC). The node uses it only to learn the bus address, and the bus certificate check stops a fake bus. Record it as a later item.
- Certificate revocation (CRL/OCSP) and automatic rotation. To revoke, issue a new CA.
- Authorisation beyond node identity (for example, which job types a node may take).
- Changing the conary-repo VM, its CA or its users. The bus CA is separate.

## 6. Technical considerations

- `_asyncore` with `ssl.SSLContext.wrap_socket(..., do_handshake_on_connect=False)`: drive `do_handshake()` from `handle_read`/`handle_write`, and only treat the connection as up after it completes. SSL sockets can hold buffered data (`pending()`), so the read loop must drain it.
- The bus message framing (`envelope.py`, `messageprocessor.py`) sits on top of the socket; only the transport changes.
- Two containers join a temporary Docker network through an optional `DEVENV_NETWORK` setting in `devenv/run` (approved 2026-12-19).
- Repository writes: the e2e flows commit only to `localhost@rmake:e2e`, as today.

## 7. Success metrics

- Local and hosted e2e pass with TLS on, with the same counts as before plus the new tests.
- The two-container build passes, and both refusal checks pass.
- Mutation proofs: disabling client verification, the hostname check or the CN check each fails a test.

## 8. Open questions

- Container network: can `devenv/run-rmake` take a network name or extra docker args as it is, or does it need a change? (Find out during import; ask before changing it.)
