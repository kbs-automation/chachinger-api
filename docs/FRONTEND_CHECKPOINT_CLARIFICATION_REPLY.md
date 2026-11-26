# Backend reply — CHA3535 checkpoint clarification request

Reply to Flutter document Sections **A** (0–6) and **B** (11–12), plus staging.  
Section C remains for **client** only.

Sources: shipped code on `chachinger-api` `main` (`dd68060`+), live OpenAPI read 2026-11-26 at `https://chachinger-api.kindlebit.com/openapi.json`.

**Authority rule:** Where docs and code differ, **deployed/runtime code wins** for “what happens today.” Contract/handoff will be corrected to match or to mark gaps. Product freezes still need client sign-off.

---

## Staging / production (item 0 + FE ask)

| Ask | Answer |
|---|---|
| Staging base URL | **Not confirmed.** We do **not** authorize Flutter checkpoint testing on production. |
| Is kindlebit staging? | Unknown / not confirmed as a separate non-prod staging env. OpenAPI there **does** already list checkpoint paths (`GET`/`POST .../checkpoint`, `pending_checkpoint`, `poor_count`). That means **app code with checkpoint routes appears deployed** on that host — it does **not** by itself prove migration `0009` ran or that the host is safe non-prod. |
| Migration `0009` on staging / prod | **Not confirmed by ops from this reply.** Do not assume tables exist until ops reports `alembic` head includes `0009` on the target DB. |
| Safe integration env (0e) | **Hold.** We will send in writing: exact non-prod base URL + “`0009` applied” + commit SHA ≥ `dd68060`. Until then: **do not test checkpoints on production.** |

---

## Section A

### 0. Environment and authoritative version [blocking]

| | Answer |
|---|---|
| **0a** | **Runtime code** is authoritative for current behavior. Handoff describes intended shipped shape. Contract is the business rule set pending client freeze; where contract samples were wrong (item 11), contract is corrected. |
| **0b** | Checkpoint **routes appear in production OpenAPI** on kindlebit. Whether real users hit a working DB path depends on `0009` (unconfirmed). Treat production checkpoint traffic as **not approved for FE testing**. |
| **0c** | **Unknown** for both until ops confirms. |
| **0d** | Staging URL: **TBD by ops.** Commit match: TBD with that URL. |
| **0e** | Integration testing: **non-prod staging only**, after written confirmation. **Not** production unless separately approved in writing (we are **not** approving that here). |
| **0f** | Staging should match production once same commit + same migrations + same flags. Until staging exists, assume only kindlebit (unverified). |
| **0g** | Yes, possible: client items (esp. Hard Exit + corrections, B0 entry, undo, when checkpoint opens if results aren’t posted) can force API/behavior changes after sign-off. |

---

### 1. When the checkpoint opens [blocking]

**Critical for current Flutter:** Checkpoint is created only in `submit_result` on a **non-qualifying** path that continues (`maybe_open_after_result`, after result is stored). It is **not** created at spin registration.

| | Answer |
|---|---|
| **1a** | If click 32 is registered with `POST .../spins` and **no** `POST .../result` is posted → pending checkpoint is created **Never** (with today’s code). |
| **1b** | `SpinResponse` has **no** checkpoint field today. Adding `checkpoint_pending` / `checkpoint_id` is reasonable **after** we agree when the checkpoint opens. Right now opening on spin alone would be a **behavior change**, not a doc tweak. |
| **1c** | Real sequence with **no result** (as deployed): |

**Spin 32 registration**

```http
POST /api/v1/plays/{play_id}/spins
→ 200 SpinResponse
```

```json
{
  "spin_id": "<uuid>",
  "posture": "base",
  "next_bet_amount": "5.00",
  "play_progress_pct": 33,
  "play_number": 1,
  "cycle_number": 1,
  "at_hard_exit_cap": false,
  "current_balance": "<balance after deducting instructed bet>",
  "redirect": "continue"
}
```

(No checkpoint fields.)

**GET checkpoint (still none)**

```http
GET /api/v1/plays/{play_id}/checkpoint
→ 200
```

```json
{
  "pending": false,
  "status": "none",
  "checkpoint_id": null,
  "poor_count": 0,
  "spins_blocked": false
}
```

**Attempted spin 33**

```http
POST /api/v1/plays/{play_id}/spins
→ 200
```

Spin 33 is **allowed**. There is no `409 checkpoint_required`, because nothing opened a pending checkpoint.

**Implication:** With the app posting results only for ≥10x / bonus, checkpoints will **not** fire on schedule under current BE + current FE. This is a product/integration gap (client items 17–18 may also interact). Backend options after client decide: (1) open checkpoint at spin registration / before next spin at due clicks, and/or (2) require a settlement result (including losses) on due clicks. Not flipping this silently without client/FE agreement.

---

### 2. Opening balance `B0` [blocking]

| | Answer |
|---|---|
| **2a** | Today: `opening_balance` = session `current_balance` at Begin Play (`play_tracker`). Not a player-entered field. |
| **2b** | **Yes.** Server `current_balance` only moves on instructed bet debit + reported wins (result path). Unreported sub-10x wins are missing on the server. Player-entered `B` is machine truth. So `R` mixes server coin-in/balance path with a machine `B` unless the product changes reporting or `B0`/`B` entry (client item 17). |
| **2c** | If client requires player `B0` at Begin Play: add optional/required `opening_balance` (money) on `POST /sessions/{id}/plays` (`StartPlayRequest`). Server would store that as play `opening_balance` / checkpoint `B0`. |

---

### 3. `recorded_coin_in` [blocking]

| | Answer |
|---|---|
| **3a** | **Sum of server-instructed** `Spin.bet_amount` for spins with `click_number ≤ checkpoint click`. No player-reported actual wager field exists on spin create. |
| **3b** | **Yes**, as deployed: the $0.01 check compares client-submitted cumulative coin-in to that instructed sum. It does **not** detect a different amount the player actually bet on the machine. |
| **3c** | Undo deletes the spin row (only if **no** result yet) and reverses balance/wagered. That spin is **not** in the sum afterward. |
| **3d** | Mid-play wager changes are **not** learned from the client today. Spin create has no amount body; bet is always `bet_for_posture` from locked play ladder. Actual mid-play changes would only appear if the product adds a reporting API (or always trusts player `C` and changes reconciliation). |

---

### 4. Live response shapes [blocking]

| | Answer |
|---|---|
| **4a** | Rely on **`outcome == "hard_exit"`** (and play/session hard-exit thereafter). Live `CheckpointSubmitResponse` does **not** include `redirect` or `reason_code`. We are **not** promising those fields without a follow-up change. |
| **4b** | Route/safety / click-cap Hard Exit today surfaces via **spin/result** flows (`redirect: "hard_exit"` on spin/result responses), not via checkpoint `reason_code`. Checkpoint Hard Exit is the checkpoint POST `outcome`. No `bk17_terminal` string is returned on checkpoint today. |
| **4c** | **`{"detail": {"code": "checkpoint_required", "message": "...", ...}}`** (and `checkpoint_needs_review` similarly). App’s `detail.code` parse is correct. |
| **4d** | Coin-in mismatch POST returns **both**: `status: "needs_review"` and `outcome: "needs_review"`. |
| **4e** | Live staging captures: **not available** (see staging hold). Harness-shaped responses matching shipped schemas: |

#### `continue` (200)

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

#### `watch_continue` (200)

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

#### `hard_exit` (200)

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

#### `needs_review` (200)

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

#### `idempotency_conflict` (409)

```json
{
  "detail": {
    "code": "idempotency_conflict",
    "message": "idempotency_key was reused with a different body"
  }
}
```

---

### 5. Restore after app restart [blocking]

| | Answer |
|---|---|
| **5a** | **Active session:** `GET /api/v1/sessions?status=active` (or list and pick `status == "active"`). **Active play:** there is **no** active play id on `SessionOut` today — app must retain `play_id` locally, or we add a field (recommended). **Current click:** intentionally **not** exposed as `click_number` / `total_clicks` on user play schemas (Rule 1). Progress is `play_progress_pct` only. Checkpoint schedule click **is** exposed on checkpoint payloads as `click_number` (allowed exception). |
| **5b** | Not shipped. We can add **`click_cap`** and **`active_play_id`** (or nested active play summary) without exposing raw spin click; exposing general `click_number` on play state needs an explicit product exception to Rule 1. |
| **5c** | `POST /sessions` can create another session while an older active session still has a pending checkpoint (**no cross-session block** today). Old session/play/checkpoint rows remain; the new session is independent. This is a product hole if the app “escapes” via new session — client/FE policy may need to refuse new session while local pending exists; server-side enforcement would be a follow-up. |
| **5d** | **Yes** — `pending_checkpoint` is built from the same GET-checkpoint builder when pending/needs_review; otherwise `null`. |

---

### 6. Undo and checkpoints — behavior **today** [blocking]

Undo requires play/session **active** and the latest spin to have **`result_input is None`**. Checkpoint open happens **after** a result → conflict cases:

| | Deployed behavior today |
|---|---|
| **6a** Undo click 32 while checkpoint `pending` / `needs_review` | Checkpoint only exists after a result on that click → latest spin **has** a result → undo returns **`409 result_already_submitted`**. Pending checkpoint is **not** cleared by undo (undo never runs). |
| **6b** Undo click 32 after checkpoint `committed` | Same: result exists → **`409 result_already_submitted`**. Committed checkpoint unchanged. |
| **6c** Undo after checkpoint Hard Exit | Play/session **`hard_exit`** → undo hits **`409 play_not_active`** or **`session_not_active`**. |

Client item 19 still decides desired product rules; today undo cannot roll back a checkpointed click.

---

## Section B (11–12)

### 11. Arithmetic error in CONTINUE example [blocking for sign-off]

**Agreed.** Contract sample was wrong (`B = 920` → R = 0.50).  

**Corrected** in `CHECKPOINT_API_CONTRACT.md` to `B = 948` → R = RI = **0.675** CONTINUE (matches handoff). Request sample `settled_balance` updated to `948.0` as well.

### 12. Correction clearing Hard Exit [blocking]

| | Answer |
|---|---|
| **12a** | **Yes, deployed in code** on `main`: versioned correction can restore play/session to `active` if the recalculated chain has no `HARD_EXIT` and `total_clicks < click_cap`. |
| **12b** | **Unapproved** vs contract §0/§7 and workbook CP09/ES15. Handoff already flags this as not client-approved. **Flutter: treat Hard Exit as terminal;** do not build resume-after-correction UX. |

**Can it be switched off until client decides item 21?**  
**Yes.** Backend can (and should, before freeze) change correction sync so Hard Exit stays terminal (recalc for audit only; no restore to `active`). Say the word and we ship that guard. Until then, code still contains the restore path — do not depend on it in Flutter.

---

## Brief on non-blocking A items you may need later

| Item | Short answer |
|---|---|
| **7a** Qualifying win at 32 | Play ends `next_play`; **no** continuation checkpoint opened. |
| **7b** | Qualifying does **not** return `redirect: continue` in this API — qualifying → `next_play`. |
| **7c** | Checkpoint opens **after** result; a second result on same spin → `409 result_already_submitted`. |
| **8** | After checkpoint Hard Exit: play `hard_exit`, session `hard_exit`. Further spins/results/undo → not active. |
| **13** | Deployed optional fields: `interval_deposits`, `interval_withdrawals` (no `balance_adjustments`). Contract optional list should match handoff/live. |
| **15/16** | Align docs to code: open only on non-qualifying continue; `needs_review` is both `status` and `outcome` on POST. |

---

## What must be true before Flutter starts

1. Written **non-prod staging URL** + **`0009` applied** + commit ≥ `dd68060` (item 0).  
2. Product decision on **when checkpoint opens** given FE often skips non-qualifying results (item 1) — otherwise schedule never fires.  
3. Client decisions **17, 18, 19** (and **21** for Hard Exit corrections).  
4. Prefer BE switch-off of Hard Exit restore until **21** is approved.

Flutter hold until those are confirmed is appropriate.
