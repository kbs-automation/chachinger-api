# Backend reply — Flutter “clarifications and next steps”

Response to FE message after items 0–6 / 11 / 12.  
Client decisions remain with the client; we will align opening timing when you share the approved answer.

---

## 1. Environment and staging evidence

| Ask | Status |
|---|---|
| Non-production staging base URL | **Not confirmed yet** (ops). |
| Migration `0009` applied there | **Not confirmed yet**. |
| Deployed commit ≥ `dd68060` | **Not confirmed** for a dedicated staging host. |
| Real staging request/response captures | **Deferred** until the three rows above are confirmed in writing. |

**We do not authorize checkpoint testing on production.**  
When staging is ready we will send: URL + “`0009` applied” + commit SHA + live captures.

---

## 2. Hard Exit corrections — restore disabled

**Done in code.** Versioned corrections still recalculate R/RI/decisions/poor_count for audit, but **no longer** restore a hard-exited play/session to `active`.

Play/session stay `hard_exit` even if the revised chain would have been Continue/Watch. Flutter should keep treating Hard Exit as **terminal** (play/session status wins over a correction `outcome`).

**Deploy confirmation:** change is on local `main` pending push/deploy; we will confirm the commit SHA once it is on the remote and on staging.

---

## 3. Restore and session lock

| Ask | Answer |
|---|---|
| Add active `play_id` to `GET /sessions/{id}`? | **Not shipped.** Reasonable follow-up; we can add `active_play_id` (or a small active-play summary) without exposing spin click. |
| Add `click_number` + `click_cap` to `GET /plays/{id}`? | **`click_cap`:** can add. **`click_number` / total clicks:** still blocked by Rule 1 on general play state (checkpoint payloads already expose schedule `click_number`). Needs an explicit product exception if you need raw click on play restore. |
| Block new session while another has pending / needs_review checkpoint? | **Today:** `POST /sessions` already returns **`409 session_already_active`** if the user still has an **active** session — so you cannot open a second active session while the pending one is still active. **Escape path:** Manual Exit (or otherwise end) the session → create a new session; the old play’s open checkpoint row is **left as-is** (`pending` / `needs_review` on an ended play) and is **not** auto-cleared or transferred. We have **not** added a cross-session “must clear checkpoint before new session after manual exit” lock; that would be a product follow-up if client wants it. |

---

## 4. Remaining backend questions

### 4b — Route/safety Hard Exit reason

**Today there is no `reason_code` / `bk17_terminal` / `route_exhausted` string on checkpoint, spin, or result responses.**

| Path | What you get |
|---|---|
| Click cap / route end | Spin or result `redirect: "hard_exit"` (and play/session → `hard_exit`) |
| Checkpoint recovery Hard Exit | Checkpoint POST `outcome: "hard_exit"` |
| Mission decision UI | Separate mission `hard_exit_state` / guidance fields where mission engine is on — **not** the same as checkpoint `reason_code` |

Contract sample `reason_code` values are **aspirational / not deployed**. Rely on `redirect` / `outcome` + session/play status until we add typed reasons.

### 7 — Qualifying win on a checkpoint click (runtime today)

| Question | Answer |
|---|---|
| Checkpoint when result ends play (`next_play`)? | **No.** Qualifying (≥10x / bonus) completes the play; **no** continuation checkpoint. |
| Checkpoint when result continues the play? | **Yes**, if the click is on the schedule and endpoint rules allow continuation — pending opens **after** that non-qualifying result. |
| `POST .../result` while a checkpoint is pending? | Pending is opened **after** the result for that click. A second result on the same spin → **`409 result_already_submitted`**. Result for a *later* spin cannot be registered while spins are blocked (`409 checkpoint_required` on spin first). |

When the client approves opening timing, we will re-align contract + handoff (item 15).

### 8 — After checkpoint Hard Exit

Both **play** and **session** are set to **`hard_exit`**. `SessionOut.status` → `"hard_exit"`.

| Call | Typical response |
|---|---|
| `POST .../spins` | `409` `detail.code`: `session_not_active` or `play_not_active` |
| `POST .../result` | same |
| `POST .../spins/undo` | same |
| `POST .../checkpoint` (new clearance) | No open pending after Hard Exit commit; **`404 checkpoint_not_found`** unless idempotent replay / versioned correction of a committed id |
| Begin Play on that session | `409` `session_not_active` (session ended) |
| Next-route on that session | Blocked continuation with reason **`hard_exit`** (not a new session) |

### 9 — Feature detection / missing `0009`

| Ask | Answer |
|---|---|
| How to detect checkpoints enabled? | Prefer: staging confirmation from us; or OpenAPI lists `/plays/{play_id}/checkpoint`. Do **not** treat “GET returns none” alone as “feature off.” |
| GET without migration `0009` | If routes are deployed but table missing → typically **5xx** (DB error), **not** a clean `status: "none"`. `none` means “feature up, nothing due.” Fail closed on unexpected errors is a **client** choice (item 22). |

### 10 — Manual Exit while pending / needs_review

| Ask | Answer |
|---|---|
| Checkpoint record? | Left in place with status **`pending` or `needs_review`** on the play that is now **`manual_exit`**. Not auto-accepted, not superseded, not transferred. |
| `execution_grade`? | Session Manual Exit still sets `execution_grade` via the existing stub/default path. **Open checkpoint does not specially change** that grade today. |

### 13 — Contract `optional_fields`

**Aligned.** Contract GET sample now lists  
`["deposits", "withdrawals", "interval_deposits", "interval_withdrawals"]`  
(no `balance_adjustments`). Matches handoff + live schema.

### 14 — Deposit / withdrawal figures

| Ask | Answer |
|---|---|
| Reject inconsistent cumulative vs interval? | **No** validation today (interval may exceed cumulative; no cross-check to prior checkpoint). |
| Server derive `DI` / `WI`? | **Not today.** Client may send them; server uses submitted values in the formula. Deriving DI/WI server-side is a possible follow-up after client deposit rules (item 20). |

### 15 — Checkpoint timing docs

**Confirmed runtime:** open only after **non-qualifying continue** result on a due click (BK17/endpoint rules apply). Qualifying/bonus → play complete, **no** continuation checkpoint.  
Contract §6 updated to say this. We will re-align again when you send the **client-approved** opening decision.

### 16 — `needs_review` documentation

**Updated.** Docs now show POST with **both** `status: "needs_review"` and `outcome: "needs_review"`.

---

## Client decisions

Acknowledged — backend will not decide items on opening, B0 entry, coin-in, undo, or Hard Exit reverse. Send approved answers when ready; we will implement/align afterward.

---

## Flutter hold

Appropriate until: staging written confirmation, any agreed restore/session follow-ups you need, and client decisions. Mission pricing / BELOW BASE / existing Hard Exit flows unchanged.
