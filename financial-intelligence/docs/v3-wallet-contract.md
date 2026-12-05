# V3 fictional Wallet Core integration contract

The existing `/api/v1/scoring` and `/api/v1/workspaces` routes remain in place. The fictional workspace runs on loopback and is process-local. Wallet Core owns real transaction authorization, execution, reconciliation and durable replay. Monetary requests use integer TND millimes, and workspace responses serialize millimes as decimal strings.

## Identifiers and transaction lifecycle

- Clients may provide UUID v4 identifiers for dossier records. If the server generates a goal ID, clients can read the canonical `goal_ids` list in the create or read workspace response and use that ID in `POST /api/v1/workspaces/{workspace_id}/twin`.
- A wallet event's `id` identifies the workspace transaction across status transitions. Keep its kind, amount, label and references stable. Provide the latest `expected_version` and the effective date for a new transition. The effective date cannot predate the accepted transaction or the workspace's current financial date.
- Supported transitions are `pending → confirmed`, `pending → reversed` for a cancellation, and `confirmed → reversed` for an offsetting reversal. Pending postings do not move cash or generate allocations. A new reversed-only record is a nonposting marker. Exactly matching submissions of a previously accepted version of an event are replay-safe, including a pending retry after confirmation. Replays return the current workspace with `replay: true` and no new movement.
- Confirmation generates an allocation proposal only for an eligible business receipt. Financial changes invalidate old proposals through the state version. Reuse of an ID with different financial details, stale writes, terminal transitions, and insufficient funds produce a 409 error with a machine-readable code.

## Settlement and funding

A payment may use `settlement.envelope_key`, `settlement.obligation_id`, `settlement.cost_item_id` or `settlement.goal_id`. Provide `due_on` to identify and check a specific current occurrence. Envelope keys are returned by the wallet, such as `expense:<cost UUID>:<due date>`. If a request includes an envelope key and a domain reference, both must match the same target. A transaction label is descriptive and has no settlement effect.

The engine consumes `min(payment, matched envelope funds)` from the envelope and draws the remainder from spendable funds. It rejects an incompatible transaction kind, an unknown linked reserve, an amount above the known amount remaining, or insufficient spendable funds for the top-up. Unlinked expenses debit spendable funds. An authorized goal settlement uses an explicit goal reference and a capital expenditure. A dated planned occurrence already settled locally is excluded from pending allocation and from its scheduled future payment amount. Partial payments reduce the remaining amount.

The allocation policy covers dated obligations and essential expenses first, ordered by due date and then user priority for ties. Working capital, seasonal and emergency reserves, goals, and explicitly flexible costs follow. The available receipt may only partly fund an earlier need or leave later needs uncovered. Alternative policies are returned only when their allocations differ. Proposal confirmation redistributes balances without changing total liquid funds.

Illustrative linked payment:

```json
{
  "expected_version": 3,
  "event": {
    "id": "3db935d5-623b-4b35-a825-a39a65b350d9",
    "kind": "operating_expense",
    "amount_millimes": 200000,
    "occurred_on": "2026-02-08",
    "status": "confirmed",
    "settlement": {
      "cost_item_id": "437f2b29-2750-416f-8a5f-97fa2ca49fc0",
      "due_on": "2026-02-08"
    }
  }
}
```

With a funded matching envelope, the response includes the following applied movement:

```json
{
  "spendable_delta_millimes": "0",
  "envelope_delta_millimes": "-200000",
  "settled_delta_millimes": "200000"
}
```

## Refunds, reversals and audit

- A refund identifies the original confirmed transaction with `refund_of_event_id`. A supplier refund may return only the unrefunded part of an eligible payout. It restores the amount removed from that envelope first, up to the original envelope debit, then credits spendable funds. A customer refund of a confirmed commercial receipt debits spendable funds. Refunds have a separate UUID and never generate an allocation proposal.
- Reversing a confirmed event inverts its recorded cash and envelope split. Related refunds must be reversed before the original. Insufficient funds for a reversal return a conflict without publishing a partial state. The demo does not release unrelated envelopes to cover a reversal.
- The projected dossier adjusts outstanding balances and emits a fictional payment outcome for a fully settled dated installment. The evidence window is preserved. Supplied source history remains unchanged. Dossier editing cannot remove or move an identified occurrence with funds still held. Reconcile the fictional wallet and external evidence before importing a replacement baseline.
- Production needs authenticated actor and wallet scope, durable idempotency keyed to Wallet Core identity, an immutable ledger and authorization/audit records for postings and reversals. Pending attempts and failures are traceable in the opt-in local Mission Control. No production API connection was exercised.
