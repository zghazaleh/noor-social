# X auth check: review note (local candidate, not run)

Files: `.github/workflows/x-auth-check.yml`, `scripts/x_auth_check.py`,
`test_x_auth_check.py`. Based on main `701c1f89722d99431b915800a0c34c1985119372`.
`daily-post.yml`, `post_today.py` and `ci.yml` are unchanged.

## What a live run would transmit or change

Only when dispatched by hand with `check_identity=true` (and optionally `check_media=true`):

1. guard-pre: 3 GitHub REST GETs with the job's `GITHUB_TOKEN` (`actions: read`): this run,
   and the run lists of `daily-post.yml` and `x-auth-check.yml`. No X call.
2. check: `POST https://api.x.com/2/oauth2/token` (Basic client id/secret, form body with the
   saved refresh token). X issues a new access token and rotates the refresh token. The old
   refresh token stops working.
3. `gh secret set X_REFRESH_TOKEN --repo zghazaleh/noor-social` with the new refresh token
   on stdin, authenticated by `GH_SECRETS_PAT`. This changes a repository secret.
4. `GET https://api.x.com/2/users/me` (Bearer). Logged: identity ok/mismatch/failed and a match
   flag only. The username, user id and the refresh response's OAuth `scope` string are never logged.
5. Only if `check_media=true` and identity matched `nooralhikmaha`: `POST
   https://api.x.com/2/media/upload` with one locally built 1x1 PNG, `media_category=tweet_image`.
   That stores a media object on X. No post is created; the media id is not logged.
6. guard-post: the same 3 GitHub GETs.

Never: `POST /2/tweets`, Instagram/Facebook calls, ledger or post-log writes, commits, pushes.

## GitHub secret timing (verified doc text)

- "Organization and repository secrets are read when a workflow run is queued, and environment
  secrets are read when a job referencing the environment starts."
  https://docs.github.com/en/actions/reference/security/secrets#when-github-actions-reads-secrets
- Concurrency: at most one running job or workflow per group; a newly queued run is
  `pending`, and "by default, any existing `pending` job or workflow in the same concurrency
  group will be canceled and the new queued job or workflow will take its place" (unless
  `queue: max`). Group names are shared across workflows.
  https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency
- Re-runs "use the privileges of the actor who initially triggered the workflow" and the same
  `GITHUB_SHA`/`GITHUB_REF`. The page does not say when secrets are read for a re-run.
  https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs
- REST: list runs for a workflow (`GET /repos/{owner}/{repo}/actions/workflows/{workflow_id}/runs`),
  statuses include `queued`, `requested`, `waiting`, `pending`, `in_progress`; runs carry
  `run_attempt`, `created_at`, `updated_at`.
  https://docs.github.com/en/rest/actions/workflow-runs

## Assumptions (not documented)

- Whether a re-run reads secrets again or reuses the original snapshot. Treated as possibly stale.
- When `vars.X_ENABLED` is evaluated for a queued run (queue time or job start). Treated as unknown.
- How quickly a `gh secret set` becomes visible to runs queued right after it.
- Whether X revokes the whole token family when an already-rotated refresh token is replayed.
  If it does, one stale run could also kill the newly saved token.

## Consequences

- Concurrency serializes execution, not secret snapshots. A daily-post run queued while the
  check is pending or running holds the pre-rotation `X_REFRESH_TOKEN`. Likewise, if a daily
  run with X enabled rotated the token while the check was queued, the check holds a stale one.
- With `X_ENABLED` unset (today), daily-post never reads or refreshes the X token, so a stale
  snapshot is harmless as long as X stays off until that run has finished.
- A re-run of an old daily-post run may carry the old token (undocumented). Do not re-run old runs.

## What the candidate does (fail closed)

guard-pre refuses unless all of these hold: `vars.X_ENABLED` is not `true`; `GITHUB_RUN_ATTEMPT`
is 1 (re-runs of the check refused); time is outside 14:30-18:30 UTC (daily cron 15:30 UTC,
19:30 Dubai); no other daily-post or x-auth-check run is queued/pending/waiting/requested/
in_progress, and none finished after this run was queued; run lists are complete and parseable.
Every run of both workflows is fetched page by page (100 per page, at most 10 pages). The list
counts as complete only if `total_count` is a valid non-negative integer that stays the same on
every page and exactly that many unique run ids come back. A missing or invalid `total_count`, a
short or empty page before the total, more runs than the total, a duplicate or invalid id, or
hitting the 10-page cap all fail closed as `run_list_incomplete`.
The check step also refuses unless guard-pre output `ok=true` and `X_ENABLED` is not `true`.
guard-post fails the job and lists run ids of any consumer run queued or active during the check.

## Concurrency replaces an existing pending run (before any guard runs)

Verified doc text: "When a concurrent job or workflow is queued, if another job or workflow
using the same concurrency group in the repository is in progress, the queued job or workflow
will be `pending`. By default, any existing `pending` job or workflow in the same concurrency
group will be canceled and the new queued job or workflow will take its place." Group names are
shared across workflows in the repository.
https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency

This workflow uses the same group as daily-post (`daily-post`, `cancel-in-progress: false`, no
`queue:` setting, so the default single pending slot applies). Consequences:

- If a daily-post run is running and another daily-post run is pending, dispatching this check
  cancels that pending daily-post run. That is a missed daily post (Instagram included). It
  happens when the check is queued, before any step of this job, so guard-pre cannot see or
  prevent it.
- If this check is pending and a daily-post run (scheduled or manual) is queued after it, GitHub
  cancels this check. That is safe: a cancelled pending run never starts and never refreshes.
- `cancel-in-progress: false` only protects the RUNNING run. It does not protect a pending one.

Before dispatch, a person must open the Actions tab and confirm there is no pending, queued,
waiting or running daily-post or x-auth-check run, and that it is not close to the daily
schedule (15:30 UTC, 19:30 Dubai). guard-pre repeats the check once the job starts, but it
cannot undo a cancellation that already happened at queue time.

## Main ref and stale SHA

What the docs say:
- `workflow_dispatch`: `GITHUB_SHA` is the "Last commit on the `GITHUB_REF` branch or tag", and
  `GITHUB_REF` is the "Branch or tag that received dispatch". Once a workflow has run, it can be
  dispatched against any branch or tag via the API or CLI.
  https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch
- Re-runs use the same `GITHUB_SHA` and `GITHUB_REF` as the original event.
  https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs

What the candidate does now:
- The job runs only if `github.ref == 'refs/heads/main'` (otherwise skipped), and guard-pre
  independently fails with `ref_not_main` before any API request if `GITHUB_REF` is not main.
- Re-runs are refused (`GITHUB_RUN_ATTEMPT` must be 1), so an old run's SHA cannot be replayed
  through this workflow.

What enforcing main prevents: an accidental dispatch from a feature branch or tag, which would
run that ref's copy of the script and workflow with the repository secrets.

What it does not prevent:
- A branch that edits its own copy of this workflow can remove the condition. The condition is
  a guardrail against mistakes, not a security boundary. Only GitHub settings (for example an
  environment with branch protection holding these secrets) could enforce that, and no setting
  was changed.
- Stale SHA on main. The SHA is fixed when the run is created. If this run waits as pending
  behind a daily-post run and main moves meanwhile, it runs the older commit of main
  (`actions/checkout` checks out `GITHUB_SHA` by default). The candidate does not compare
  `GITHUB_SHA` with the current head of main; that would need another GitHub API read. Mitigation
  is operational: dispatch only when nothing else is queued or running (so it starts at once),
  and do not merge changes to this script while a check is queued.

## The guard is not atomic (enqueue-after-guard race)

guard-pre is a point-in-time read. A run queued after guard-pre and before the rotated token is
saved snapshots the OLD token, and nothing in this design can prevent that enqueue (no write
permission, no lock). guard-post only detects it afterwards; it cannot refresh that run's
snapshot. `test_x_auth_check.GuardRaceTests` shows this.

Operating rules:

1. Keep `X_ENABLED` off before, during, and after the check, until every run listed by
   guard-post has finished or been cancelled by a person.
2. Do not re-run old daily-post runs or old x-auth-check runs.
3. Do not dispatch daily-post manually while the check is queued or running.
4. Do not run `scripts/x_oauth2_auth.py` or any local refresh at the same time.
5. If the check ends with `refresh_non_200_with_refresh_token:<status>`, follow the recovery
   guidance under "Refresh persistence" below.
6. If the check ends with `refresh_ambiguous:*`, `*_interrupted_ambiguous` or
   `rotated_token_persist_failed:*`, do not re-run. Assume the saved token may be dead and plan
   a fresh authorization.

## Refresh persistence

A rotated refresh token is saved only when the refresh returns integer HTTP 200 and a non-empty
string `refresh_token`. Any other status is never persisted and never retried, whatever the body
contains (non-string or empty `refresh_token` values are never saved either). If a non-200
response still carries a non-empty string `refresh_token`, the check fails with the fixed code
`refresh_non_200_with_refresh_token:<status>`; no response data is logged.

Recovery guidance for that code:

> Refresh returned a non-success status and included a refresh_token field. The stored X_REFRESH_TOKEN was not changed. Do not rerun this check. Treat the saved refresh token as possibly spent, and re-authorize X if it no longer works.

A non-200 without a string `refresh_token` fails as `refresh_http_<status>`; an HTTP 200 without
one fails as `refresh_no_rotated_token`. Neither saves anything.

## Helper reuse

The script does not import `post_today.py`. Importing it is side-effect free (module level only
defines constants, regexes and functions; posting happens only via `main()` under
`if __name__ == "__main__"`), but a separate stdlib-only script keeps the check's dependency and
blast radius small.

Output carries fixed reason codes and HTTP status numbers only; no string from any X or
GitHub response (such as an OAuth `error` value) is ever placed in output.

Local persistence prerequisites (`GH_SECRETS_PAT` present, valid `GITHUB_REPOSITORY`, `gh` on
PATH) are checked before any X request. That cannot prove the PAT can write the secret: if
`gh secret set` fails after the refresh, the saved refresh token is already spent and X needs a
fresh authorization.

Copied: `x_basic_auth`, `resolve_media_id`, and the `gh secret set` argv/stdin
contract (stricter: no `GH_TOKEN` fallback, minimal subprocess env). Drift is detected by
`CopyParityTests`, which compare outputs against `post_today.py`, but only when
`ci.yml` job `offline-x-auth-check` runs `python3 -m unittest test_x_auth_check.py -v`
with checkout `persist-credentials: false` and no explicit secret env. It uses
the runner's preinstalled `python3`, prints that version, and fails if
`python3` is unavailable or older than 3.12. It does not run `setup-python`.
The existing `test` job is unchanged. The suite uses synthetic credentials and
blocks sockets in the unittest process and in children it starts with the same
Python patches. That is not OS-level network isolation. Residual CI limits:
GitHub still injects `GITHUB_TOKEN` into the runner environment, and the
runner's preinstalled `python3` version is not pinned by this job. CI still
does not run `scripts/x_auth_check.py` or dispatch the live check.

## Redirects

`http_request` uses an opener whose redirect handler never follows: any 3xx raises
`RedirectRefused` with no second request, so Basic or Bearer credentials cannot reach a
redirect target, and a redirect toward X's create-post endpoint is not followed. Environment
proxies are ignored. Refresh treats a 3xx as `refresh_ambiguous:RedirectRefused` (no retry).
