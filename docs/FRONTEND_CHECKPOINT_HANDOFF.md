# Frontend handoff — Checkpoint API (shipped on `main`)

Backend: `chachinger-api` **`main`** (includes Hard Exit terminal fix + restore fields; see latest push).  
Requires migration **`0009`** on the environment you hit.

Full rules: [CHECKPOINT_API_CONTRACT.md](./CHECKPOINT_API_CONTRACT.md)  
**Unchanged:** Mission route pricing, RU math, BELOW BASE.

Planned Mission cards ≠ checkpoint actuals. Do not invent R / RI / poor_count client-side for clearance.

---

## What changed for Flutter

1. After certain settled clicks, the server opens a **pending checkpoint** and **blocks the next spin** until cleared.
2. New endpoints: `GET` / `POST` `/api/v1/plays/{play_id}/checkpoint`.
3. Play restore includes `pending_checkpoint` + `poor_count` on `GET /api/v1/plays/{play_id}`.
4. Outcomes: `continue` | `watch_continue` | `hard_exit` | `needs_review`.
5. **WATCH is guidance only** — no wager ceiling change, no authority restore, no route extend.

---

## When a checkpoint is due

While the play is **active** and the next click stays **within** the authorized endpoint:

**32, 48, 64, 80**, then **every +16** (96, 112, …).

Opened **after** the due click’s spin **result** settles (non-qualifying continue path).

### BK17 / endpoint (no continuation UI)

| Authorized end | Behavior |
|---|---|
| End **before** a schedule click (e.g. 31) | Never open that checkpoint |
| End **equals** schedule click (e.g. 32) | Settle click → play complete **or** hard exit — **no** continuation checkpoint screen |

---

## Endpoints

| Method | Path | Use |
|---|---|---|
| `GET` | `/api/v1/plays/{play_id}/checkpoint` | Pending / needs_review / none |
| `POST` | `/api/v1/plays/{play_id}/checkpoint` | Submit actuals (idempotent) |
| `GET` | `/api/v1/plays/{play_id}` | Restore: `pending_checkpoint`, `poor_count` |

### Spin block

`POST /plays/{id}/spins` while pending / needs_review → **`409`**

| `detail.code` | Meaning |
|---|---|
| `checkpoint_required` | Clear pending first |
| `checkpoint_needs_review` | Fix coin-in / review hold |

Manual exit remains available while a checkpoint is open.

---

## Flutter flow

```
spin → submit result
  → if GET checkpoint pending == true (or play.pending_checkpoint set)
       → show checkpoint UI (block further spins)
       → POST checkpoint with settled_balance + actual_coin_in_cumulative
       → branch on outcome
  → else continue spinning
```

On app resume: `GET play` → if `pending_checkpoint` → resume checkpoint UI (do not spin).

---

## GET shapes

### None

```json
{
  "pending": false,
  "status": "none",
  "checkpoint_id": null,
  "poor_count": 0,
  "spins_blocked": false
}
```

### Pending

```json
{
  "pending": true,
  "status": "pending",
  "checkpoint_id": "…",
  "click_number": 32,
  "interval_from_click": 1,
  "interval_to_click": 32,
  "B0": 1000.0,
  "BP": 1000.0,
  "CP": 0.0,
  "recorded_coin_in": 160.0,
  "poor_count": 0,
  "route_end_click": 70,
  "click_cap": 70,
  "required_fields": ["settled_balance", "actual_coin_in_cumulative"],
  "optional_fields": ["deposits", "withdrawals", "interval_deposits", "interval_withdrawals"],
  "message": "Checkpoint due after click 32.",
  "spins_blocked": true
}
```

### Needs review (coin-in mismatch)

```json
{
  "pending": true,
  "status": "needs_review",
  "checkpoint_id": "…",
  "review_code": "coin_in_mismatch",
  "recorded_coin_in": 160.0,
  "submitted_coin_in": 175.0,
  "tolerance": 0.01,
  "spins_blocked": true,
  "message": "CHECK-IN NEEDS REVIEW. Hold clearance until resolved."
}
```

Show **CHECK-IN NEEDS REVIEW**. Do **not** treat as Continue / Watch / Hard Exit until resolved (resubmit within **$0.01** of `recorded_coin_in`).

---

## POST submit

### Request (normal clearance)

```json
{
  "checkpoint_id": "<from GET>",
  "settled_balance": 948.0,
  "actual_coin_in_cumulative": 160.0,
  "deposits": 0.0,
  "withdrawals": 0.0,
  "interval_deposits": 0.0,
  "interval_withdrawals": 0.0,
  "idempotency_key": "play-<id>-cp-32-v1"
}
```

| Field | Rule |
|---|---|
| `actual_coin_in_cumulative` | **Cumulative** coin-in through this click (not interval) |
| Tolerance | If within **$0.01** of `recorded_coin_in`, server uses **recorded** as **C** |
| `idempotency_key` | Same key + same body → replay; same key + different body → `409 idempotency_conflict` |

### Outcomes (committed)

| `outcome` | UI | Spins | Notes |
|---|---|---|---|
| `continue` | Continue | Unblocked | `poor_count` reset to **0** |
| `watch_continue` | Watch – Continue | Unblocked | **`guidance_only: true`** — banner/guidance only; no authority change |
| `hard_exit` | Hard Exit | Session/play hard-exited | Do not offer more spins / Begin Play on that session |
| `needs_review` | Needs review | Still blocked | Fix coin-in and resubmit |

Always trust server flags:

- `route_extended` → always **false** today  
- `wager_authority_restored` → always **false**  
- `wager_ceiling_changed` → always **false**  
- `guidance_only` → true on watch  

### Example CONTINUE

```json
{
  "status": "committed",
  "outcome": "continue",
  "R": 0.675,
  "RI": 0.675,
  "threshold": 0.65,
  "poor_count": 0,
  "spins_blocked": false,
  "guidance_only": false,
  "route_extended": false,
  "wager_authority_restored": false,
  "wager_ceiling_changed": false
}
```

Threshold **T = 0.65** is compared **before** rounding. Prefer displaying server `R` / `RI`; do not re-decide on the client.

---

## Decision table (server-owned)

| Cumulative R | Updated poor count | Interval RI | Outcome |
|---|---|---|---|
| ≥ 65% | reset **0** | any | `continue` |
| &lt; 65% | **1** | any | `watch_continue` |
| &lt; 65% | ≥ **2** | &lt; 65% | `hard_exit` |
| &lt; 65% | ≥ **2** | ≥ 65% | `watch_continue` (keep count) |

Poor count increments **once per accepted poor checkpoint**, then the decision uses the **updated** count.

---

## Versioned corrections (committed checkpoints)

To correct a **committed** checkpoint (preserve original, recalc downstream):

```json
{
  "checkpoint_id": "<original or current id>",
  "correction_of_checkpoint_id": "<committed checkpoint id>",
  "settled_balance": 948.0,
  "actual_coin_in_cumulative": 160.0,
  "idempotency_key": "play-<id>-cp-32-v2",
  "correction_reason": "player restated settled balance"
}
```

| Rule | Detail |
|---|---|
| Required | New `idempotency_key` + non-empty `correction_reason` |
| Response | New `checkpoint_id`, `version`, `supersedes_id` |
| Downstream | Later checkpoints recalculated in order; poor_count not double-counted |
| Hard exit | **Hard Exit is terminal.** Versioned corrections recalculate for audit but **do not** restore play/session to `active` (disabled pending client item 21). |

Do **not** reuse the original idempotency key for a correction.

---

## Play / session restore fields

After restart:

1. `GET /api/v1/sessions?status=active` (or `GET /sessions/{id}` if you still have the id)  
2. Read `active_play_id`  
3. `GET /api/v1/plays/{active_play_id}` → `click_cap`, `pending_checkpoint`, `poor_count`

| Endpoint | Field | Meaning |
|---|---|---|
| `GET /sessions/{id}` (and list) | `active_play_id` | Active play on that session, or `null` |
| `GET /plays/{id}` | `click_cap` | Authorized endpoint / click cap for the play |
| `GET /plays/{id}` | `pending_checkpoint` | Same shape as GET checkpoint when pending/needs_review; else `null` |
| `GET /plays/{id}` | `poor_count` | Current per-play poor counter |

Do **not** end an active session on `409 session_already_active` and start a new one — resume via `active_play_id` instead.

---

## Do / don’t

**Do**

- Poll/show checkpoint after result when due (or use restore).
- Submit **cumulative** coin-in + settled balance.
- Send `idempotency_key` on every POST.
- Branch UI on `outcome` + `guidance_only` + `spins_blocked`.
- Keep Manual Exit available during pending/needs_review.

**Don’t**

- Spin while `pending` / `needs_review`.
- Treat Watch as restoring authority or extending the route.
- Client-side invent clearance from R/RI.
- Mix checkpoint actuals into Mission planned-card pricing.
- Open a continuation checkpoint UI when the route endpoint equals the schedule click (server won’t create one).

---

## Ops

Staging/prod need alembic **`0009`** (`checkpoints` table, play `opening_balance` / `poor_count`) before these endpoints work.

Confirm staging URL separately from production before live FE tests.

---

## Related docs

- [CHECKPOINT_API_CONTRACT.md](./CHECKPOINT_API_CONTRACT.md) — full business rules  
- [FRONTEND_MISSION_PRICING_HANDOFF.md](./FRONTEND_MISSION_PRICING_HANDOFF.md) — Mission cards (separate)
