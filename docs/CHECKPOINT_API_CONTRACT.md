# Checkpoint API contract (consolidated — for final client review)

**Status:** Consolidated from client clarifications. Backend implemented (schedule, R/RI, poor count, GET/POST, spin block, BK17, versioned corrections + downstream recalc).  
**Unchanged:** Mission Route Pricing, RU calculations, and BELOW BASE methodology.  
**Owner:** Backend owns API + server enforcement. Flutter waits for freeze + staging samples.  
**Business source:** checkpoint workbook + client decisions below.

---

## 0. Principles

| Concern | Rule |
|---|---|
| Route cards / Mission pricing | **Planned** wagers (unchanged) |
| Checkpoints | **Actual** settled balance and coin-in; cashflows handled per §2 |
| Continue / Watch–Continue | Allow continuation **within existing engine authority only** |
| Neither Continue nor Watch | Changes wager ceiling, restores restricted authority, extends endpoint, or overrides Hard Exit |
| Hard Exit | Server-enforced; further execution rejected |
| Manual Exit | Remains independently available (including while a checkpoint is pending) |
| P1 / P2+ | Preserve P1 click-96 boundary and dynamic P2+ Hard Exit rules |

---

## 1. Trigger schedule

While the play is **active** and the next click would remain **within the engine-authorized endpoint**, a checkpoint is **due** after completed clicks:

**32, 48, 64, 80**, then **every +16** (96, 112, …).

Before the next spin after a due checkpoint click: **pause spin advancement** until the checkpoint is cleared (Continue / Watch–Continue) or Hard Exit / play completion closes the path.

If the authorized endpoint falls **before** a scheduled click, that checkpoint is **not** generated (see §5 BK17 / endpoint ordering).

---

## 2. Symbols and cashflow

| Symbol | Meaning |
|---|---|
| **B0** | Settled **opening** balance of the **current play** |
| **B** | Settled **available** balance after the **current click** and all associated payouts have settled |
| **BP** | Settled balance at the **previous accepted** checkpoint (first checkpoint: **BP = B0**) |
| **C** | **Cumulative** actual coin-in through the current click (includes all actual mid-play wager changes) |
| **CP** | Cumulative coin-in at the **previous accepted** checkpoint (first checkpoint: **CP = 0**) |
| **CI** | Interval coin-in = **C − CP** |
| **D** | Deposits recorded after opening balance through current settled balance |
| **W** | Withdrawals recorded after opening balance through current settled balance |
| **DI** | Deposits after the previous accepted checkpoint through current settled balance |
| **WI** | Withdrawals after the previous accepted checkpoint through current settled balance |

Each cashflow is counted **once** in its applicable window.  
**Deposits and withdrawals do not count as recovery**; they appear only in the recovery formulas as shown below.

### Recovery formulas (decimal-safe; compare to 65% **before** rounding)

\[
R = \frac{B - B0 - D + W + C}{C}
\]

\[
RI = \frac{B - BP - DI + WI + CI}{CI}, \quad CI = C - CP
\]

Threshold **T = 0.65**.

- First checkpoint: **BP = B0**, **CP = 0**; interval cashflows (**DI**, **WI**, **CI**) measured from **play start**.  
- **C ≤ 0** or **CI ≤ 0** (invalid denominator): do **not** issue a checkpoint decision or clear continuation → **CHECK-IN NEEDS REVIEW** / hold (API: pending review state; see §6).

---

## 3. Coin-in reconciliation and corrections

1. Client submits **cumulative** coin-in **C** (not interval).  
2. Server total **recorded_coin_in** = sum of recorded wagers through the same settled click.  
3. If **|C − recorded_coin_in| ≤ $0.01**: use the **server total** for recovery calculations (as **C** / for deriving **CI**).  
4. If **above $0.01**: show **CHECK-IN NEEDS REVIEW**; **hold checkpoint clearance** until the discrepancy is resolved. Do not Continue / Watch–Continue / Hard Exit from recovery until cleared.

### Versioned corrections

- **Permitted.**  
- Preserve the **original** committed record and decision.  
- Record **who** corrected, **why**, and timestamps.  
- Recalculate **affected checkpoints in order**, including **downstream poor counts and decisions**.  
- Keep **revised results alongside originals**.  
- A retry or correction must **not** count the same checkpoint twice toward poor count / clearance.

---

## 4. Recovery decisions and poor-count timing

Evaluate **R** and **RI** against **65% before rounding**.

**Timing:** Each **accepted** checkpoint with cumulative recovery **&lt; 65%** increments the poor count **once**. Apply the decision using the **updated** count (after increment when poor; after reset when pass).

### Decision table (client-approved)

| Cumulative recovery | Updated poor count | Interval recovery | Checkpoint decision |
|---|---|---|---|
| **≥ 65%** | **Reset to 0** | Any valid value | **CONTINUE** |
| **&lt; 65%** | **1** | Any valid value | **WATCH–CONTINUE** |
| **&lt; 65%** | **≥ 2** | **&lt; 65%** | **HARD EXIT** |
| **&lt; 65%** | **≥ 2** | **≥ 65%** | **WATCH–CONTINUE** (retain updated count) |

### Implications

- A prior poor count of **1** becomes **2** when the current checkpoint is poor; if interval recovery is also **&lt; 65%**, issue **HARD EXIT** at that checkpoint.  
- Cumulative **≥ 65%** → **CONTINUE**; interval **cannot** override a passing cumulative.  
- Zero or invalid denominators → **review / hold** before any decision or continuation clearance.

### Poor counter (per-play)

| Event | Rule |
|---|---|
| New play | `poor_count = 0` |
| Accepted checkpoint with R ≥ 65% | Reset to **0** |
| Accepted checkpoint with R &lt; 65% | Increment **once**, then decide with updated count |
| WATCH–CONTINUE with R &lt; 65% and updated count ≥ 2 but RI ≥ 65% | **Retain** updated count |
| Correction recalculation | Recompute poor counts in order from originals + revisions (no double count of same checkpoint) |
| Play / session end | Counter ends with the play |

---

## 5. BK17 endpoint and terminal handling

The checkpoint governor operates **only within the engine-authorized endpoint**.

| Authorized last click | Behavior |
|---|---|
| **31** (example) | Stop at click **31**. **Do not** open click 32. **No** click-32 checkpoint. |
| **32** (endpoint equals a scheduled checkpoint) | Allow click **32** to settle and process its result. If result meets **existing normal play-completion** criteria → process **PLAY COMPLETE**, subject to any **independently applicable HARD EXIT**. Otherwise → enforce **HARD EXIT** **without** showing a continuation checkpoint. |
| Endpoint coincides with any scheduled checkpoint | Apply the **same ordering**: settle click → process result → play-complete **or** hard-exit; **no** continuation checkpoint UI when the endpoint is terminal under these rules. |

Preserve:

- **P1** click-**96** boundary  
- Dynamic **P2+** Hard Exit rules  

Route / safety overrides may still force Hard Exit with explicit `reason_code` (e.g. `route_exhausted`, `click_cap_reached`, `bk17_terminal`, `safety_forced_exit`) when independently applicable.

---

## 6. Checkpoint lifecycle

| `status` | Meaning |
|---|---|
| `none` | Not due |
| `pending` | Due; spins blocked until cleared or exit |
| `needs_review` | Coin-in mismatch or invalid denominator; clearance held |
| `committed` | Final accepted outcome stored |
| `superseded` | Replaced by an approved versioned correction (original retained) |

### Discovery / restore

- **Runtime today:** after the due click’s spin **result** on a **non-qualifying continue** path → create **pending** (unless endpoint/BK17 says no continuation checkpoint).  
- Qualifying win/bonus ends the play (`next_play`) → **no** continuation checkpoint is opened.  
- Opening timing may change after the client’s approved decision; docs will be re-aligned then.  
- `GET /plays/{id}/checkpoint` returns pending / needs_review / none.  
- Session/play restore includes `pending_checkpoint` after app restart.  
- `POST .../spins` while `pending` or `needs_review` → **`409 checkpoint_required`** (or `checkpoint_needs_review`).

### Qualifying win / bonus on checkpoint click (runtime today)

1. Register spin and submit result as today.  
2. Qualifying (≥10x or bonus) → play completes / `redirect: next_play`.  
3. **No** continuation checkpoint is created for that ended play.  
4. Non-qualifying continue on a due click (with result posted) → pending checkpoint; recovery uses settled **B** / **C** after that settlement.

### Manual exit

**Independently available** while checkpoint is pending or needs review. Does not grant Continue.

### Idempotency

| Case | Behavior |
|---|---|
| Same `idempotency_key` + same body | Return original committed / review response (no double apply) |
| Same key + different body | **409** `idempotency_conflict` |
| Versioned correction | New key + `correction_of_checkpoint_id`; original preserved; recalculate downstream in order |

### After Hard Exit — reject further execution on at least

- `POST /plays/{id}/spins`  
- `POST /plays/{id}/spins/{spin_id}/result`  
- New checkpoint submit (except idempotent replay of the Hard Exit commit)  
- Continuation / Begin Play on a hard-exited session  

---

## 7. WATCH and authority

- **WATCH** changes checkpoint **status and guidance only**.  
- **CONTINUE** and **WATCH–CONTINUE** mean the checkpoint governor allows continuation **within existing engine authority**.  
- Neither changes a wager ceiling, restores restricted wager authority, extends the authorized endpoint, nor overrides an existing Hard Exit.

---

## 8. API shape (illustrative; frozen after approval)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/plays/{play_id}/checkpoint` | Pending / needs_review / none |
| `POST` | `/api/v1/plays/{play_id}/checkpoint` | Submit cumulative coin-in + settled balance (idempotent) |

### GET — pending (first checkpoint at 32)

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
  "message": "Checkpoint due after click 32."
}
```

### GET — none

```json
{
  "pending": false,
  "status": "none",
  "checkpoint_id": null
}
```

### GET — needs review (coin-in mismatch)

```json
{
  "pending": true,
  "status": "needs_review",
  "checkpoint_id": "…",
  "click_number": 32,
  "review_code": "coin_in_mismatch",
  "recorded_coin_in": 160.0,
  "submitted_coin_in": 175.0,
  "tolerance": 0.01,
  "message": "CHECK-IN NEEDS REVIEW. Hold clearance until resolved.",
  "spins_blocked": true
}
```

### POST — needs review (same mismatch; both fields set)

```json
{
  "status": "needs_review",
  "outcome": "needs_review",
  "checkpoint_id": "…",
  "click_number": 32,
  "review_code": "coin_in_mismatch",
  "recorded_coin_in": 160.0,
  "submitted_coin_in": 175.0,
  "tolerance": 0.01,
  "spins_blocked": true,
  "R": null,
  "RI": null,
  "C": null,
  "message": "CHECK-IN NEEDS REVIEW. Hold clearance until resolved."
}
```

### POST — submit request

```json
{
  "checkpoint_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "settled_balance": 948.0,
  "actual_coin_in_cumulative": 160.0,
  "deposits": 0.0,
  "withdrawals": 0.0,
  "idempotency_key": "play-…-cp-32-v1"
}
```

Within $0.01 of `recorded_coin_in`, server uses **recorded** total as **C** for R / RI.

### POST — CONTINUE (R ≥ 65%; poor_count reset to 0)

Correct arithmetic for the sample:  
`R = (B − B0 − D + W + C) / C = (948 − 1000 − 0 + 0 + 160) / 160 = 0.675`.  
(An earlier draft used `B = 920`, which yields `0.50` → WATCH–CONTINUE, not CONTINUE.)

```json
{
  "status": "committed",
  "checkpoint_id": "…",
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
  "wager_ceiling_changed": false
}
```

### POST — WATCH–CONTINUE (R &lt; 65%; updated poor_count = 1)

```json
{
  "status": "committed",
  "outcome": "watch_continue",
  "reason_code": "cumulative_poor",
  "R": 0.25,
  "RI": 0.25,
  "poor_count": 1,
  "spins_blocked": false,
  "route_extended": false,
  "wager_authority_restored": false,
  "wager_ceiling_changed": false,
  "guidance": "Watch – Continue. Cumulative recovery below 65%."
}
```

### POST — HARD EXIT (R &lt; 65%; updated poor_count ≥ 2; RI &lt; 65%)

```json
{
  "status": "committed",
  "outcome": "hard_exit",
  "reason_code": "cumulative_poor_with_interval_fail",
  "R": 0.40,
  "RI": 0.30,
  "poor_count": 2,
  "spins_blocked": true,
  "executable_continuation": false,
  "redirect": "hard_exit",
  "route_extended": false,
  "wager_authority_restored": false
}
```

### POST — WATCH–CONTINUE (R &lt; 65%; updated poor_count ≥ 2; RI ≥ 65%)

```json
{
  "status": "committed",
  "outcome": "watch_continue",
  "reason_code": "cumulative_poor_interval_pass",
  "R": 0.50,
  "RI": 0.70,
  "poor_count": 3,
  "spins_blocked": false,
  "route_extended": false,
  "wager_authority_restored": false,
  "guidance": "Watch – Continue. Interval recovery at or above 65%; poor count retained."
}
```

### 409 while pending

```json
{
  "code": "checkpoint_required",
  "message": "Resolve pending checkpoint before the next spin",
  "checkpoint_id": "…",
  "click_number": 32
}
```

---

## 9. Out of scope

- Changes to Mission Route Pricing or RU card math  
- Changes to BELOW BASE methodology  
- Using planned route-card wagers as checkpoint coin-in  

---

## 10. After final approval

| Step | Deliverable |
|---|---|
| 1 | Client signs off this consolidated contract → **freeze** |
| 2 | Backend: pending state + spin block |
| 3 | Submit + recovery engine + poor count + corrections |
| 4 | BK17 / endpoint ordering + Hard Exit enforcement |
| 5 | Dedicated staging samples for Flutter |

**Estimate:** ~3–5 weeks backend after freeze (one BE), then FE integration on staging.

---

## 11. Approval checklist (client)

Please confirm this consolidated document is ready to freeze:

- [ ] Cashflow formulas with D/W/DI/WI  
- [ ] $0.01 coin-in tolerance; server total used within tolerance; needs-review above  
- [ ] Versioned corrections with audit + ordered recalculation  
- [ ] Poor-count table and “increment then decide” timing  
- [ ] BK17 / endpoint event order  
- [ ] Watch = status/guidance only  
- [ ] Mission pricing / RU / BELOW BASE unchanged; Manual Exit remains available  

On written approval, we freeze and start the backend build.
