# Enterprise cutover review

The starting point for this review is 67b96a77. The previous public audit used 7598006c. Do not deploy the review branch until checkout, notification delivery, consent, pricing, the build and the live acceptance matrix have been verified. No test authorizes sending messages, changing an ad account, charging a buyer or turning on a production flag.

## Test contract changes

Existing test cases remain in place. The identity and byline snapshots in test_agent, test_brand_surfaces, test_mbang_ai and test_persona_t217 now expect an explicit assistant disclosure without a training attribution. The expanded test_perf1216_member_words additionally rejects the former copy. The active ledger test still compares both release IDs and now also requires a clean status without the hash. The returning-member browser test still checks every milestone, action and interaction after opening the progress panel. It additionally checks the closed initial state and single action.

The Docker checks in test_release_prep and test_boot_speed_1214 previously required hydration before even opening the network listener. They now require the supervised hydration command, ordering ahead of application startup and successful verification before admitting traffic. test_enterprise_operator exercises successful, pending and failed hydration including a write while the store is unavailable. Systemd retains its preflight. A knowledge-store failure must leave readiness closed. An existing disk with ownership damage outside the startup allowlist must be repaired offline from a snapshot.

Pipedrive provider tests now assert v2 paths, PATCH, the plural contact fields and the same read-back IDs. test_t941u_write_actions checks every path version explicitly. The provider still documents v1 for [notes](https://developers.pipedrive.com/docs/api/v1/Notes) and [current user](https://developers.pipedrive.com/docs/api/v1/Users). Keep v1 only for these calls and OAuth. See [deals](https://developers.pipedrive.com/docs/api/v1/Deals), [people](https://developers.pipedrive.com/docs/api/v1/Persons), [activities](https://developers.pipedrive.com/docs/api/v1/Activities) and [search](https://developers.pipedrive.com/docs/api/v1/ItemSearch). Grant base access, contacts, deals, activities and search only as needed. Use contacts:read, deals:read and activities:read for read-only access and the corresponding full scopes only for enabled write actions. Request search:read for global search. Verify scopes in Developer Hub before live use. [Airtable OAuth](https://airtable.com/developers/web/api/oauth-reference) exposes no app revocation API. Disconnect erases local values. The user can remove the grant in their account settings.

## Recovery and storage migration

1. Keep the current disk authoritative until cutover. Inventory tenant databases, billing, outstanding holds, pending approvals, scheduled jobs, encrypted credential blobs, knowledge payloads and media. Record per-tenant counts and checksums without recording content. Rehearse restoration of a snapshot into an isolated environment with every external writer disabled.
2. Provision managed PostgreSQL and private object storage only after owner authorization. Use separate least-privilege application and migration roles. Require tenant identifiers in primary and foreign keys, row-level policies and a transaction-scoped tenant binding. Move one repository at a time behind typed adapters. Do not translate raw SQLite queries by string replacement. Reconcile idempotency keys, ledger totals, approval state and outstanding work in both stores before enabling a writer.
3. Copy immutable knowledge and assets to versioned private object keys with tenant prefixes. Verify the manifest, object sizes and hashes. Serve short-lived authorized reads. Keep the previous manifest, local seed and LFS history until a full restore passes. Keep old rendered versions and URLs stable.
4. Backfill under snapshots, replay a transactional change log, compare shadow reads and test cancellation, unknown provider outcomes, duplicate callbacks and worker handoff. Drain writes briefly for the final delta and appoint one writer. Keep old state read-only. Roll back by fencing writes and replaying the verified reverse delta before restoring the prior application. Switching binaries alone cannot roll back data.
5. After proving stateless web instances under concurrent traffic and a single leased scheduler, remove the persistent disk from the replacement service. Require /ready on the new instance and keep the old instance serving through the switch. Monitor 5xx responses, p95 latency, outstanding holds, queue depth and active streams. The current disk-backed Render service cannot offer overlapping deployments.

The cleanup command in scripts/clean_member_presentation.py defaults to inspection. Only run it against a backed-up workspace after reviewing the proposed counts. Never run it on live customer records during QA. A stale chat job requires review before continuing. Do not blindly replay a paid job or a provider action with an uncertain outcome.

## Second review

The first Linux review exposed a restore issue. Application database initialization still enables WAL. Routine opens now preserve a replacement file's journal mode, so the old database's sidecars cannot get mistaken for the restored contents. The original inode replacement test is unchanged. The container job separately verifies liveness and the running SHA, waits for readiness, and then runs the existing full file validation. Failing any of the three blocks release.

The lead dispatch test formerly required the old regular expression to appear verbatim inside the monolith. It now checks the actual caller, the order of question, evidence and name checks in the router, the same strict length boundary on both sides, all seven existing behavioural examples and a reusable draft. The progress test used to require an explicit training attribution. It now checks for an exact neutral answer and rejects five attribution terms. The legacy payment return tests still require their original links, timing, state and destinations. Their test browser now implements text nodes and rejects HTML writes.

The original five-business design test runs against its five original profiles with an added 320px viewport. A separate browser test checks all 15 pairs of six fictional offers for each gallery page, with independent thresholds for pictures, structure and copy. Public headers must contain the same exact business names minus the DEMO prefix. Other businesses' names are forbidden even without the prefix. The owner summary retains DEMO. These are registration and confirmation pages. No result here certifies all asset types.

The two local student UI cases run against a temporary server with no model or paid media. They enter prompts via the actual chat composer, check the displayed responses, exercise the light switch and open the hosted calculator. The projection counts each additional client once and makes the assumed number of new clients editable. The test verifies all three outputs, six bars, invalid input and the per-response script policy.

Request limits apply to interactive submissions. A 60-second local window always runs. To share it across workers an owner can configure a dedicated Redis REST service supporting EVAL with OPERATOR_LIMITS_REDIS_REST_URL (HTTPS origin) and OPERATOR_LIMITS_REDIS_REST_TOKEN (secret). Only hashed bucket identifiers, random event IDs and limits go to the store. No credentials or account names go into keys. Without the shared service, each process enforces its own limit. Existing login and signup throttles are independent. Do not change production settings as part of a test.

## Container and workspace checks

On review 98f7376f the CI container loaded 32,482 store entries, then missed its five-second liveness probe while starting the application. The boot path now moves blocking startup work into a worker and joins it on cancellation. The readiness gate and the five-second probe remain unchanged. The regression test holds startup open during a liveness request.

Connection card construction uses one short-lived workspace snapshot of readiness flags and test results. Card rendering restores the previous state in a finally block. The isolation test switches workspaces during rendering, interrupts it, revokes the original connection and verifies that all results remain local and current.

The offline revenue-target exercise treats a target as a planning figure. The VSL test now also checks the engagement analysis a prospective accounting client sees and rejects a malformed headline found during phone review. No generated income proof is supplied.

## Additional gates and checks

The 60th control command used to exhaust the member's allowance for asking a question in the same minute. Job controls now use a separate bounded allowance. The chat, ask and coach endpoints share the aggregate IP budget. Each has its own per-workspace and per-member enforcement. test_L01_control_free_at_zero retains its full loop for every entry point. test_landing_page_t974u previously inherited the same simulated IP and member's prior bursts across independent test cases. The new fixture gives each test its own empty local window. It changes neither the enforcement function nor any cap. test_window_blocks_message_61_but_reserves_safety_controls additionally verifies both limits with 122 HTTP requests.

Market questions use a sector search. With browser research enabled, configured search providers keep their own route. Keyless mode can also look up dated public headlines. It treats headlines as possible leads for hypotheses. It never treats them as customer proof. The feed is not a full article reader. test_market_research checks date, subject, unsafe link, duplication, private detail and disabled-search behavior.

## Ad file review

The named-offer tests cover direct and delayed confirmation, repeated normalisation, all three cuts, a different saved client, and the presence of the same brand on each output. The initial render of the revised copy exposed an empty comparison column in the preview. Both primary and alternate files now draw from the set of layouts that need no invented comparison or course mockup. The asset-isolation regression uses a unique fictional marker for the foreign logo, photo and headshot and checks the original business name too. A first draft of that new test used the word “old” as its marker, which also matched the style name “bold-type”. No prior release test was removed.

## Commas checkout and delivery checks

A registered webhook, a local signature check and a delivery by Commas prove different things. The release check now waits for the signed provider test before creating any checkout test. A failed test, conflicting subscriptions, incomplete event coverage or an unexpected response must be investigated before release. A timeout from a checkout request can mean the provider has already created a session. Avoid a second creation attempt in that case.

From a trusted environment with OPERATOR_COMMAS_API_KEY securely bound, run `python -m operator_ai.commas_probe` for the registration check. Add `--test-webhook` to request a single synthetic payment.succeeded delivery to the active production endpoint. Only a signed_test_verified result confirms delivery. Neither command changes webhook settings or initiates payment. A successful synthetic delivery still leaves real order processing unproven.

The 26 regression cases in tests/test_commas_delivery.py cover provider responses, eligibility for cleanup, plan selection and checkout safety. The existing test_invalid_link_still_cleans_only_our_demonstration_session retains its link-error and exact deletion assertions. Its fixture now supplies empty transaction and subscription histories and asserts that both reads precede removal. Incomplete histories prevent deletion.

The browser tests in the same module now also reproduce the observed 502 and 409 responses separately at 390 and 1440 pixels. They confirm that one double click makes one request, that the screen offers account review on uncertainty and that the success path still navigates to a sandbox URL. Playwright intercepts every request in these tests. The remaining new case covers a refused metadata read after an accepted checkout and verifies that only the failure category appears in the diagnostic. This brings the module to 29 cases.

## Review of the saved replies

The 36-question run exposed a contradiction even though the request completed. A private VSL preview was present but the saved text denied creating the page. The new regression first reproduced the failure in the saved student conversation, then verified the preview path, publishing state and separate approval for outreach. The second new test rejects incomplete or unrelated preview cards and preserves the refusal to claim a video ad was generated. The workspace help checks now also exercise calendar connection and human handoff guidance, while excluding content calendars and phone calls. No prior assertion was removed.

## Member workflow checks

A generated mini-app begins as a private draft. The UI now calls the existing hosted-site approval handler, refreshes publication status, and offers Share and Copy link only for published pages. Restoring a draft does not publish it. The calculator reads its inputs locally, and has no inbox or submission step. Only new projection records select the second version of the design.

The signed-in browser test adds assertions for ordered steps, a named preview link, hidden sharing before publication, one-off and recurring revenue, keyboard input, decimals and reset. All previous assertions remain. The HTTP publication tests explicitly disable anonymous test previews. They cover an unrelated member, a visitor, a pending request, duplicate submissions and two complete publish and revoke cycles. No test should use customer data or an actual public production link.

Short writing tasks use the current brief and a limited amount of retrieved guidance when model access is available. Short disconnected drafts are available for a limited set of subjects. The separate fallback art renderer uses the current brand and exercise text. It has no access to another client's photos. None of these local checks proves licensed media generation, provider pricing, live billing, or deliverability.

## Integrated checkout and signup regressions

The base moved to f29c904f during review. The optional Commas embed remains off by default. No service configuration was changed. Both checkout modes now use one request and uncertainty handler. The embedded form falls back to the validated hosted link if it cannot load before a customer can pay. After a submission error or a completed handoff, later provider callbacks cannot start another checkout. The browser never grants membership.

The old hosted document snapshot in test_commas_embed froze a retry button that became active after an ambiguous network response, an unchecked redirect and missing account review controls. Its replacement still compares the entire hosted script, the exact HTML and the nonce-scoped policy for all six off settings. It includes the fixed sandbox host list, recovery link and error focus. Both modes also exercise the same double click, failure and redirect checks in Chromium at 390 and 1440 pixels. New cases cover delayed callbacks, invalid destinations and no-store responses. Provider calls and SDK responses in these tests use fixtures. Production acceptance still requires an authenticated merchant test.

The previously intermittent signup-cap failure came from two business labels receiving the same generated tenant ID. New IDs have a 12-hex-digit suffix. The database resolves simultaneous claims. Only an ID conflict before setup is retried, with a five-attempt limit and the original login claim. Regression tests force a duplicate, exhaust retries, reuse the released invitation, check separate user tables and verify that unrelated exceptions propagate. Existing tenant identifiers are unchanged.

## Follow-up after the checkout URL format change

The updated master accepts both the hosted agency URL and the shorter Commas checkout URL. The review now checks both server and browser destinations. The hosted script snapshot still tests full equality with the updated browser validator. The agency-link test formerly asserted that a malformed extra segment passed the server validator and was rejected only by the embed. It now requires rejection by the server, session validator and embed, retaining the assertion that no second provider request was made. The additional browser tests exercise a valid production-shaped link with and without the SDK and reject unrecognised origins and paths before navigation.

In the platform owner workspace, open Plan and billing → Service checks. Refresh reads only saved categories for the current release. The signed test needs a second confirmation. It rechecks the webhook registration, issues one synthetic provider event to the existing destination and requires the acknowledged ignored response. No checkout is created. Registration, a verified test event, a real purchase and a membership unlock each need separate evidence. A missing registration or conflicting signing key requires merchant review.

The CRM test reads only the selected sandbox with its own connection. A location mismatch before any network request is a configuration issue. It does not establish that a provider denied a scope. For Sandbox 2, connect the approved location in Connections. Never repoint a production token.

The sound-on check uses the spoken configuration and its own approval row. The paid presenter path checks the exact submitted request before holding member credits. Both the existing ledger reservation and the per-render cap are enforced. A published catalog price is labelled separately from an account quote. Neither check starts a render.

## Application page follow-up

The registration and confirmation gallery did not test the form shown after the video page. Adding those two visitor pages exposed a repeated business-growth questionnaire across unrelated audiences. New drafts now use the public offer and audience when writing the questions. Profile notes are excluded. The form field names, answer order, consent fields, saved copy and submission handlers are unchanged.

The gallery test still checks every pair against the original thresholds. It also requires all four page types. The no-recording video example uses the same finalisation step as a public site, without making any site public. Visual similarity is a design check and cannot establish conversion performance.

## Checkout, connector failures and first load

* Use signed Commas deliveries and session reads together. Test an interruption after payment recording, then a refund, dispute or cancellation before recovery. Verify the wallet and membership, including duplicate deliveries and a transaction already claimed by another order. A dispute goes to review. It must never claw back unrelated funds.
* Return the settings form fields for the user's role. Reject invalid mixed changes in full, keep private values out of audit responses and make a damaged legacy preference recoverable. Check that only public page assets advertise public caching.
* Never follow redirects on credentialled connector diagnostics. The existing Figma test's HTTP double now accepts the redirect option and **asserts it is false on every call**. All earlier assertions about credential pairs and redaction remain in force. Additional cases check errors containing private data and inconclusive provider responses.
* Retry reads of a delayed render without ordering another job, changing account-wide health for a pending request, or disclosing signed links. Require a matching job and bounded download. Credentialled provider delivery and price require separate live evidence.
* Compare cold and repeat visits with a new member browser context per screen. Time to an enabled control matters independently of HTTP status or first paint. The signed-in entry starts the identity read early and includes Chat and Settings. The public entry stays separate.

### Release checks after the first build

* Unknown preview addresses keep the existing public or signed-in entry page when the session gate is available. Requests without a gate cannot follow paths out of the application directory. Both entry pages are checked for escaping links. The original preview fallback assertion is unchanged.
* The new download path uses a streaming client. The webhook retry test now intercepts that client at its transport boundary so the test is offline. It retains the progress, exception, queued state, completion, duplicate and asset assertions. It also checks three failed reads, a single successful read, no read on duplicate delivery, the pinned address, the expected host and the absence of credentials.
* The staff review subtitle can ship in a shared bundle. Its wording must pass the same member copy scan as other shared strings, even when the control is hidden.

### Approval rules and input audit

The approval overview reads a scoped connection snapshot and tool switches for display only. Execution still checks the current settings and connection on each action. Tests compare every displayed mode and standing permission with execution across two separate workspaces. A failed read leaves actions locked.

The Linux worker stopped the entire input audit after 300 seconds in run 50492596836. The prior passing run took 272.375 seconds for this module, including 264.294 seconds for one case. This file alone gets an eight-minute outer process deadline, with the same 240-second diagnostic stack dump. There is no change to application timeouts, assertions, test selection or the job deadline. A timeout still fails the build.

### Optional Linux deployment and member computer checks

* The temporary proxy test now builds eight local DEMO payloads alongside its sample document and uses its own manifest. It first checks that all eight missing files are detected. It verifies each written file and checks readiness again. The deployed manifest, readiness rules and knowledge store stay unchanged. Caddy validates the example domain using a temporary log directory so a non-root runner can complete the check.
* Secure, HttpOnly, Max-Age, owner sign-in and authenticated proxy checks remain mandatory. Temporary passwords and cookies travel over standard input. Failure output lists check names and keeps server logs private.
* The member computer installer checks advertised imports on both new and existing hosts. When imports are missing it installs the direct dependencies in `deploy/requirements-agentpc.txt` under the isolated Python environment. The manifest targets Python 3.13. The host installer requires a separately provisioned Linux sandbox. The application container does not run this installer.
