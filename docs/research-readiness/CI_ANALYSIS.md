# CI and GitHub quality — analysis and proposed fixes

**For:** the repository owner. **Nothing below has been applied.** Each fix
needs approval, and the code ones a commit.

**Status update (2026-12-10):** the figures in §1 below are from 2026-12-07
and are now stale. As of CI run **48342018690** on `1ee3bf1` (2026-12-09),
per `FINAL_PRE_RELEASE_AUDIT.md` (Tests table and P1-3):
- **Backend:** still fails at its black step, so isort, flake8, mypy and
  pytest never run in CI. Black would reformat **124** files; locally isort
  would fail on **46** files and flake8 reports **1,523** errors.
- **Compose production smoke test:** still fails at the frontend image build
  ("VITE_API_URL is not set").
- **Frontend, Docker build check, Docker runtime smoke test:** pass.

CI is being repaired in the current remediation. Until a run on `main`
passes, do not describe CI as green; the backend tests pass locally only
(1,201 passed, 58 skipped, per the same audit).

**Source (original analysis):** the last CI run on `main` at the time (run
47876643960, 2026-12-07, the merge of PR #1). It had 5 jobs:

| Job | Result |
|---|---|
| Frontend | passes |
| Docker build check | passes |
| Docker runtime smoke test | passes |
| Backend | **fails** at *Lint (black)* |
| Compose production stack smoke test | **fails** at *Build and start the production stack* |

## 1. Backend lint: Black is only the first of three failing checks
**Cause:** the measurements below used the pinned versions
(`black==24.10.0`, `isort==5.13.2`, `flake8==7.1.1`) on the current checkout,
which includes the 3 uncommitted backend files.

| Check (as configured in `ci.yml`) | Result on 2026-12-07 (superseded; see the status update above) |
|---|---|
| `black --check app/ tests/` | 119 files would be reformatted (85 unchanged) |
| `isort --check-only --profile black` | 42 files fail (never reached in CI: Black stops the job first) |
| `flake8 --max-line-length=100` | 1,346 errors, 1,318 of them E501 "line too long" (never reached) |

- **Why it fails:** the code base was never run through these formatters.
  There is no Black configuration, so Black uses its default 88-character
  lines, while the code is written wider.
- **Raising the line length doesn't help:**
  - Black: 119 files at 88, 146 at 100, 135 at 120.
  - flake8 E501, after reformatting: 303 at 100, 67 at 120, 15 at 140.

**What a mechanical fix leaves:** measured on a scratch copy, not the
repository.
- After `isort --profile black` then `black`, both report clean (204 files).
- flake8 would still report:
  - 303 E501 lines: long strings and comments that Black deliberately
    doesn't split;
  - 4 real findings:
    - an unused import in `app/services/benchmark_suites.py:859`;
    - an unused import in `tests/unit/test_benchmark_suites.py:16`;
    - a loop variable that shadows the `text` import in
      `app/services/legal/case_service.py:49`;
    - one E704, a one-line function body in Black's own style.

**Smallest safe fix:** one formatting-only commit on its own branch.
1. `isort --profile black app/ tests/` and then `black app/ tests/`. Both are
   mechanical. Black checks that the reformatted code has the same AST
   before writing.
2. Add a `backend/setup.cfg` `[flake8]` section in the configuration Black
   documents as compatible: `max-line-length = 100`,
   `extend-ignore = E203, E501, E701, E704, W503`. Black then owns line
   length, which is the purpose of using it.
3. Fix the 3 remaining findings by hand: remove the 2 unused imports and
   rename the loop variable.

**Effect on behaviour:**
- **Black:** none (AST-preserving).
- **isort:** only reorders imports. That can matter only if an import has
  side effects that depend on order.
- **Verification:** run the full backend test suite before and after
  (917 passed at the last recorded run) and compare.
- **The rename:** the loop variable in `case_service.py` is the one real code
  edit. Check that its tests cover that path.

**Preconditions:**
- Commit or set aside the 3 modified backend files first (`Dockerfile`,
  `app/core/config.py`, `app/main.py`). Otherwise the reformat rewrites
  uncommitted work.
- Do it as its own commit, so `git blame` can skip it through
  `.git-blame-ignore-revs`.

**Not recommended:** marking the lint steps `continue-on-error`. It turns CI
green without fixing anything, and a reviewer reading the workflow will see
that.

## 2. Compose production smoke test: `VITE_API_URL is not set`
**Cause:** the production frontend build never receives an API URL.
- `docker-compose.yml` gives the frontend `VITE_API_BASE_URL` only as a
  **runtime** `environment:` value.
- `docker-compose.prod.yml` switches the frontend to
  `build.target: production`, which runs `npm run build`, but passes **no
  build args**.
- Vite reads the URL at build time. `frontend/vite.config.ts` therefore
  throws its guard error, by design: a production bundle without an API URL
  would silently call itself.

The Docker build check job passes because it passes
`--build-arg VITE_API_BASE_URL=...` explicitly.

**Smallest safe fix:** a 2-line addition to `docker-compose.prod.yml`. Its
value is a required variable, not a hardcoded URL:

```yaml
  frontend:
    build:
      target: production
      args:
        VITE_API_BASE_URL: ${VITE_API_BASE_URL:?set VITE_API_BASE_URL to the backend API URL for the production frontend build}
```

**Verified on a scratch copy** with `docker compose config`:
- **Variable set:** the value appears under the frontend's `build.args`.
  `frontend/Dockerfile` already declares `ARG VITE_API_BASE_URL`, and
  `vite.config.ts` accepts it.
- **Variable missing:** Compose stops before building with the message
  above.

The CI job already writes `VITE_API_BASE_URL=http://localhost/api/v1` to its
`.env`, so the job should pass. Confirm on the next CI run.

**Effect on behaviour:**
- **Production Compose deployments:** they must now set `VITE_API_BASE_URL`,
  where before they couldn't build at all.
- **No effect on:**
  - Vercel, which builds from its own environment variables;
  - `docker-compose.deploy.yml` (the laptop stack), which sets
    `VITE_API_URL: /api/v1` itself;
  - development Compose.

## 3. GitGuardian: 3 "Generic Password" findings
Every value below was inspected in context. None is printed here, and none
was dismissed.

| Finding | File (commit) | What the value is | Assessment |
|---|---|---|---|
| 42735554 | `frontend/e2e/test-account.mjs:49` (`03b247c`) | A **template expression** that builds a random password at runtime from `randomBytes(18)`. The file's header comment says real credentials live in a file outside the repository and are never printed. | No password is stored in the code. The detector matched `password:` followed by a string. |
| 42735556 | `backend/tests/unit/test_session_invalidation.py:263` (`53c3888`) | Short literals for a mocked change-password request: a "wrong…" current password and a "new…" password. The mocked service always raises a validation error. | Test fixtures. |
| 36190815 | `backend/tests/unit/test_redis_sessions.py:376` (`b750cc3`) | `_PROD = dict(SECRET_KEY=..., JWT_SECRET_KEY=..., POSTGRES_PASSWORD=..., REDIS_PASSWORD=...)`: every value contains "test". The test feeds a fake production configuration to the configuration validator. | Test fixtures. |

**What the code can't show:** that none of these strings is also a real
password used somewhere (an account, a database). Only the owner can confirm
that.

**Recommended fix, after the owner confirms:**
1. Resolve each incident in the GitGuardian dashboard as *test credential*,
   with this table as the note.
2. **Prevention:** add `.gitguardian.yaml` with
   `paths-ignore: ["backend/tests/**", "frontend/e2e/**"]`. It applies only
   to GitGuardian; the tests run as before.

   For the two Python fixtures, an alternative that keeps the scanner
   strict: build the values at runtime, for example
   `"test-" + "secret-key"`, or read them from a module constant whose name
   doesn't end in `PASSWORD`.

If any value is or was a real password, rotate it first. History rewriting
isn't needed for test-only values and would disrupt other clones.

## 4. Also noticed (not failing)
- The CI frontend job builds with `VITE_API_BASE_URL`; production (Vercel)
  uses `VITE_API_URL`. Both are accepted by `vite.config.ts`, so this is
  consistent but worth documenting.
- `ci.yml` runs on `ubuntu-latest` with Node 20, while one dependency warns
  `EBADENGINE required: node >=22.12.0`. It's harmless today. Moving CI to
  Node 22 is a one-line change worth making with the lint fix.
