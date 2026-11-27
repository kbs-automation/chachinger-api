# Backend reply — restore fields, Hard Exit codes, item 14

## 1. Restoring the active play after a restart (blocking) — shipped

Added:

| Endpoint | Field |
|---|---|
| `GET /api/v1/sessions/{id}` | `active_play_id` (UUID \| null) |
| `GET /api/v1/sessions` (list) | same `active_play_id` per item |
| `GET /api/v1/plays/{id}` | `click_cap` (int) |

**Recommended restore path**

```
GET /sessions?status=active
  → session.id, session.active_play_id
GET /plays/{active_play_id}
  → click_cap, pending_checkpoint, poor_count, status, …
if pending_checkpoint != null → resume checkpoint UI (do not spin)
```

Raw spin `click_number` / `total_clicks` remain hidden on play state (Rule 1). Schedule click is on the checkpoint payload when pending.

Agree with fixing the app so it no longer auto-ends on `409 session_already_active` and starts a new session.

**Commit:** see push note below (includes this change).

---

## 2. Exact 409 `detail.code` after a checkpoint Hard Exit

After checkpoint Hard Exit, **both** play and session are `hard_exit`. `_require_active` checks **session first**, then play.

| Call | `detail.code` | Notes |
|---|---|---|
| `POST /plays/{id}/spins` | `session_not_active` | Session already hard-exited |
| `POST /plays/{id}/spins/{spin_id}/result` | `session_not_active` | same |
| `POST /plays/{id}/spins/undo` | `session_not_active` | same |
| `POST /plays/{id}/checkpoint` (new clearance) | `checkpoint_not_found` | No open pending after Hard Exit was committed (`404`, not 409) |
| Idempotent replay of the Hard Exit commit | `200` | Same committed body if same `idempotency_key` |
| Versioned correction of a committed id | `200` | Recalc allowed; play/session stay `hard_exit` |

**Sample 409 body (spins / results / undo):**

```json
{
  "detail": {
    "code": "session_not_active",
    "message": "Session is not active"
  }
}
```

**Sample 404 body (new checkpoint submit with nothing open):**

```json
{
  "detail": {
    "code": "checkpoint_not_found",
    "message": "No open checkpoint for this play"
  }
}
```

If you ever hit a hard-exited **play** while the session were somehow still active (should not happen after checkpoint Hard Exit), the code would be `play_not_active` with `"status": "hard_exit"` in `detail`. In the normal checkpoint Hard Exit path, parse **`session_not_active`**.

---

## 3. Item 14 — deposit / withdrawal figures

| Question | Answer |
|---|---|
| Does the server reject disagreeing cumulative vs interval (e.g. `interval_deposits` > `deposits`, or conflict with prior checkpoint)? | **No.** No cross-check today; submitted values are used as-is in R / RI. |
| Can the server derive `interval_deposits` / `interval_withdrawals` so the app only sends cumulative? | **Not today.** Optional follow-up after client deposit rules (item 20). Until then, omit them (default `0`) or send both consistently. |

---

## Staging

Still **not** confirmed in writing: non-prod URL + `0009` + this commit (or later) deployed. Do not test on production.
