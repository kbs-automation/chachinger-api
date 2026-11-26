# Reply to Flutter — checkpoint staging / samples / hard-exit restore

Honest status before Flutter integration. Full handoff remains [FRONTEND_CHECKPOINT_HANDOFF.md](./FRONTEND_CHECKPOINT_HANDOFF.md).

---

## 1. Migration `0009` and staging URL

| Question | Answer |
|---|---|
| Has `0009` been applied on **non-production staging**? | **Not confirmed from backend/engineering yet.** Code is on `main` (`dd68060`+); applying `0009` is an **ops/deploy** step we have not verified on a dedicated staging host. |
| Exact staging base URL? | **Do not use production.** Historically the app has pointed at `https://chachinger-api.kindlebit.com` — that host has **not** been confirmed as a separate non-prod staging env for checkpoints. We will share the **exact staging base URL** only after ops confirms: deploy of current `main`, alembic **`0009`**, and that the host is **not** production. |

**Flutter:** Please hold live staging verification until we send the confirmed URL + “`0009` applied” note. You can still scaffold against the handoff + samples below.

---

## 2. Correction clearing Hard Exit → play `active`

| Question | Answer |
|---|---|
| Is restore-to-`active` after correction **intended**? | It is **implemented** today when a versioned correction recalculates the chain and **no** effective checkpoint decision remains `HARD_EXIT` (and the play had not reached click_cap). |
| Does it have **client approval**? | **Not explicitly.** Approved principles say Continue / Watch must **not** override an existing Hard Exit. Versioned corrections require ordered recalc of decisions, but the contract does **not** clearly say a committed Hard Exit may be undone by restoring the play/session to `active`. |

**Until client confirms:** treat Hard Exit as terminal for Flutter UX (no further spins / Begin Play). If a correction response shows a non–hard-exit `outcome` while play/session was hard-exited, **do not assume** resume is product-approved — flag it and wait for client/BE freeze.

We will either (a) get client sign-off that correction may clear checkpoint Hard Exit, or (b) change the API so Hard Exit stays terminal even after corrections (recalc for audit only).

---

## 3. Request/response samples

**Label:** These are **API-shaped harness / contract samples** matching shipped schemas on `main`. They are **not** captured from a verified staging host. Live staging captures will replace this section once §1 is done.

Base path: `{BASE_URL}/api/v1`

### A. `continue`

**Request**

```http
POST /plays/{play_id}/checkpoint
Authorization: Bearer <token>
Content-Type: application/json
```

```json
{
  "checkpoint_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "settled_balance": 948.0,
  "actual_coin_in_cumulative": 160.0,
  "deposits": 0.0,
  "withdrawals": 0.0,
  "idempotency_key": "play-demo-cp-32-v1"
}
```

**Response** (`R = (948 − 1000 + 160) / 160 = 0.675`)

```json
{
  "status": "committed",
  "checkpoint_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "click_number": 32,
  "outcome": "continue",
  "B0": 1000.0,
  "B": 948.0,
  "C": 160.0,
  "D": 0.0,
  "W": 0.0,
  "BP": 1000.0,
  "CP": 0.0,
  "CI": 160.0,
  "DI": 0.0,
  "WI": 0.0,
  "R": 0.675,
  "RI": 0.675,
  "threshold": 0.65,
  "poor_count": 0,
  "spins_blocked": false,
  "route_extended": false,
  "wager_authority_restored": false,
  "wager_ceiling_changed": false,
  "guidance_only": false,
  "message": null
}
```

### B. `watch_continue`

Same request shape; poorer settled balance, e.g. `settled_balance: 800.0` with `C = 160` → `R = 0.375`.

```json
{
  "status": "committed",
  "checkpoint_id": "…",
  "click_number": 32,
  "outcome": "watch_continue",
  "B0": 1000.0,
  "B": 800.0,
  "C": 160.0,
  "D": 0.0,
  "W": 0.0,
  "BP": 1000.0,
  "CP": 0.0,
  "CI": 160.0,
  "DI": 0.0,
  "WI": 0.0,
  "R": 0.375,
  "RI": 0.375,
  "threshold": 0.65,
  "poor_count": 1,
  "spins_blocked": false,
  "route_extended": false,
  "wager_authority_restored": false,
  "wager_ceiling_changed": false,
  "guidance_only": true,
  "message": null
}
```

### C. `hard_exit`

Second poor checkpoint with poor interval (after a prior watch). Example after click 48: prior BP/CP from click 32 watch.

```json
{
  "status": "committed",
  "checkpoint_id": "…",
  "click_number": 48,
  "outcome": "hard_exit",
  "B0": 1000.0,
  "B": 700.0,
  "C": 240.0,
  "D": 0.0,
  "W": 0.0,
  "BP": 800.0,
  "CP": 160.0,
  "CI": 80.0,
  "DI": 0.0,
  "WI": 0.0,
  "R": -0.25,
  "RI": -0.25,
  "threshold": 0.65,
  "poor_count": 2,
  "spins_blocked": false,
  "route_extended": false,
  "wager_authority_restored": false,
  "wager_ceiling_changed": false,
  "guidance_only": false,
  "message": null
}
```

After this, play/session are hard-exited; further spins / Begin Play on that session should fail.

### D. `needs_review` (coin-in mismatch)

**Request** with cumulative coin-in **> $0.01** off server total (e.g. recorded `160.00`, submitted `175.00`):

```json
{
  "checkpoint_id": "…",
  "settled_balance": 948.0,
  "actual_coin_in_cumulative": 175.0,
  "idempotency_key": "play-demo-cp-32-mismatch"
}
```

**Response**

```json
{
  "status": "needs_review",
  "checkpoint_id": "…",
  "click_number": 32,
  "outcome": "needs_review",
  "B0": 1000.0,
  "B": 948.0,
  "C": null,
  "D": 0.0,
  "W": 0.0,
  "BP": 1000.0,
  "CP": 0.0,
  "CI": null,
  "DI": 0.0,
  "WI": 0.0,
  "R": null,
  "RI": null,
  "threshold": 0.65,
  "poor_count": 0,
  "spins_blocked": true,
  "route_extended": false,
  "wager_authority_restored": false,
  "wager_ceiling_changed": false,
  "review_code": "coin_in_mismatch",
  "recorded_coin_in": 160.0,
  "submitted_coin_in": 175.0,
  "tolerance": 0.01,
  "message": "CHECK-IN NEEDS REVIEW. Hold clearance until resolved.",
  "guidance_only": false
}
```

Next spin → `409` with `detail.code: "checkpoint_needs_review"`.

### E. Restore pending checkpoint after app restart

**1. Before kill** — after due click result, `GET /plays/{play_id}/checkpoint`:

```json
{
  "pending": true,
  "status": "pending",
  "checkpoint_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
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

**2. After restart** — `GET /plays/{play_id}` (same play):

```json
{
  "play_id": "…",
  "status": "active",
  "posture": "base",
  "next_bet_amount": "5.00",
  "play_progress_pct": 33,
  "play_number": 1,
  "cycle_number": 1,
  "result_type": null,
  "win_amount": "0.00",
  "current_balance": "948.00",
  "poor_count": 0,
  "pending_checkpoint": {
    "pending": true,
    "status": "pending",
    "checkpoint_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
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
}
```

If `pending_checkpoint` is non-null → resume checkpoint UI; do **not** call spin until cleared.

---

## What we owe next (before “go” on staging verification)

1. Ops: non-prod staging URL + confirmation **`0009` applied**  
2. Client: yes/no on correction clearing Hard Exit → `active`  
3. Replace §3 with **live** staging captures for the five cases  

Until then: scaffold UI against handoff + samples above; hold end-to-end staging sign-off.
