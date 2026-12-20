# Integration checks for production revision b9ca922a

This review combines the previous 514f8fd2 candidate with the pricing, video allowance, readiness and refunds changes that reached production separately. The candidate keeps the limits shipped in b9ca922a. The member media ceiling in that release is $200 per day. It needs explicit owner review before rollout. Production media evidence requires an authenticated account quote and a permitted, completed delivery.

## Regression coverage

* The pricing routing fixture previously paired a high-quality image request with only a low-quality price. It now supplies a high-quality price for the requested shape. All expected amounts remain asserted. The delivery tests also require rejection of a different quality, aspect, duplicate row, expired discount or unavailable model. Live public example prices cannot stand in for an account estimate when the request differs.
* Presenter tests now check the authenticated estimate request before the mocked order. The earlier 48-cent authorization cases still run with that authorization pinned explicitly. Separate tests check the current per-second authorization at 3, 5, 8 and 15 seconds and require rejection of one ten-thousandth of a dollar above each reservation.
* Every whole-second duration from 3 through 180 must sum exactly to its plan within provider bounds. Tests cover joining previously invalid 16-second orders, failed clips, join and quality failures, and restoration of balances exactly once. A member ad uses one workspace render charge and its time-based studio allowance. Provider expenses are accounted per submission.
* Signed refund tests cover missing identifiers, wrong currency, incorrect amounts, pending and partial refunds, unrelated receipts, malformed payloads and recovery after an interrupted revocation. Review-only events preserve existing paid access and cannot authorize new grants.
* Both deployment checks are retained. The container waits for live storage, index, worker and hydration readiness before passing. The web process may expose liveness earlier.
