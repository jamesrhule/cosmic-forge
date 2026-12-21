# QCompass build loop

## 0. Authority
This loop executes docs/build/PLAN.md to its Part 8 end state. PLAN Part 1 (R1–R20), plan-author corrections 1–10 and James's Decisions 11–25 govern. This file fixes only the order of work, how work is proven, and when to stop. Where it and a rule disagree, the rule wins and the conflict goes in the ledger, except for the three changes Decision 25 makes (§4 parking, §5 gate rounds, §6 pace). One session runs this build: this one. Never start another session, a routine or a cloud scheduled task for it.

## 1. End state
All 77 PLAN tickets are DONE, OPEN-WITH-GAP or BLOCKED-ON-JAMES:<x>; Gates 0–5 are PASSED (blocked checks listed, R14); every wave PR is merged into main with required checks green; PLAN Part 8's report is posted and committed as docs/build/FINAL-REPORT.md. scripts/loop_status.py prints LOOP-COMPLETE and exits 0 only then.

## 2. State is in the repository
PLAN.md (never edited) · PROGRESS.md (ticket table, gates, open findings, residuals, resume point, BLOCKED-ON-JAMES list) · LEDGER.md · evidence/<TICKET>.md and evidence/GATE-<N>.md · lanes/<lane>.md · LOOP-LOG.md (one line per iteration) · LESSONS.md (each defect class and the check that now catches it). What is only in the conversation is lost at the next compaction: write it down before the iteration ends.

## 3. One iteration
1. ORIENT. `date -u`, `git fetch`, read PROGRESS.md's resume point and the last five lines of LOOP-LOG.md, run scripts/loop_status.py. After a compaction, a rebuilt machine or a gap over 12 hours, also re-read PLAN Part 1, LEDGER Decisions and LESSONS.md, and rebuild worktrees from the remote only.
2. SELECT the first that applies:
   a. James's latest message says pause or stop → §6.
   b. A required check is red on main or on an open build PR → fix it.
   c. scripts/loop_invariants.sh fails → fix it before anything else is pushed.
   d. The current wave has tickets that are not closed → §4.
   e. The current wave's tickets are closed → its gate, §5.
   f. Every wave is merged → retry parked tickets once (§4), then the final report (§1).
3. ACT, then VERIFY (§4, §5), then RECORD (PROGRESS, LEDGER, evidence, and one LOOP-LOG line: UTC start–end, what was selected, result, closed n/77, head SHA), then CHECKPOINT: commit and push. No lane holds unpushed work for more than 30 minutes.
4. End the iteration by printing loop_status.py's output, then start the next one. Do not end a turn to report progress or to ask James something; only §6 stops the loop.

## 4. Tickets
- Each wave starts with one read-only scouting pass, capped at one hour (W2's is in evidence/w2-scout). It fixes the lanes, the Decisions-by-build the wave needs, and one owner per wave for shared files: uv.lock, bun.lock, pyproject files, ci.yml, OpenAPI and the generated SDK, Dockerfiles, migration timestamps. Other lanes hand their change to that owner.
- At most four implementation lanes at once. Each gets PLAN Part 1 verbatim, its tickets, LESSONS.md, the files it owns and its done-when test, and writes that test first where the ticket allows.
- Done is R3: the done-when check passes on the merged wave branch, shown by command and exit code in evidence/<TICKET>.md. A lane's own report is never evidence. Each lane is followed by exactly one verifier with a fresh context that did not write the code. It re-runs the done-when check and checks R2, R4, R6, R7 and R9 on the lane's diff. Its findings are handled by the severity rule in §5.4.
- Parking. After three failed attempts at a ticket's done-when, each a different approach and each recorded, set it OPEN-WITH-GAP with the measured gap, what was tried and what would close it, and move on. Parking never removes a capability (R2): what exists keeps working and its tests stay. Retry each parked ticket once at its wave's gate and once in the final pass.
- A defect class seen twice gets the test, lint rule or CI check that catches the class, and a line in LESSONS.md.
- Steps that are the same every time are scripts in scripts/, not re-derived.
- Mechanical work (ledger folds, evidence formatting, reading CI logs) may run on a smaller model where the tools allow. Product code, tests, physics and review verdicts run on the session's model.

## 5. Gates
1. Before review: the wave's tickets are closed; CI is green on the wave PR head; loop_invariants.sh passes; each item of PLAN's gate line is shown by command output in evidence/GATE-<N>.md; the previous gate's residuals are closed.
2. One R16 review with a fresh context, plus one security review for W1 and W3. Every finding they make is fixed before the merge, each with a test that fails before and passes after.
3. One verification pass over those fixes: does each close its finding, and did it break anything.
4. Whatever else any reviewer or verifier raises is handled by severity. HIGH and MEDIUM are fixed before the merge, in at most two further rounds, with a third only for an open HIGH. LOW and NIT go to PROGRESS.md "Residuals", owned by the first lane of the next wave (for Gate 5, fixed before the final report). No review round is started for them.
   HIGH: breaks R2, R4, R5, R6, R7, R9 or R18; breaks tenant isolation or auth; loses data; shows a wrong number as valid. MEDIUM: a wrong result or an exploitable weakness under realistic conditions. LOW: defence in depth, robustness to unrealistic input, unclear messages. NIT: wording, comments, style.
5. The gate passes when items 1–3 hold, no HIGH or MEDIUM is open and residuals are listed with owners. "Clean" in PLAN's gate lines means this. Then merge with a merge commit (Decision 12), mark the gate PASSED, cut the next wave's branch from main.
6. Gate 1: the reviews running on 2026-12-21 are the last for W1. Apply item 4 to everything still open from rounds 2–5.

## 6. Stopping and pace
- There is no daily stop; this replaces the 21:30 UTC stop in Decision 22. The rest of Decision 22 stands.
- Pause. When James says pause or stop: within 15 minutes stop launching lanes, bring running lanes to a commit, push, write the resume point, print loop_status, and end the turn with the line "LOOP-PAUSED by James".
- Usage limit. Nothing is done in advance beyond the 30-minute checkpoint. When work resumes, start at §3.1.
- Stall. Three iterations in a row with no change in loop_status's closed count, open findings or evidence files: end the turn with "LOOP-STALLED" and three lines: what is stuck, what was tried, what would unblock it.
- Any message from James, a CI or PR notification, or the /goal line starts at §3.1. A notification about a failure already recorded gets no reply.
- Messages to James, ten lines at most, only for: a gate passed; the BLOCKED-ON-JAMES list changed; a Decision-by-build that changes what a user sees or what the product claims; paused, stalled or complete.
- When James says which secrets he has supplied, set the tickets they unblock to IN-PROGRESS and run the loop again (PLAN Part 8).

## 7. Scripts
Both have unit tests. loop_invariants.sh also runs as a step of an existing required CI job, so branch protection needs no change.
- scripts/loop_status.py reads PROGRESS.md and git. The last lines of its output are: "tickets: <closed>/77 (DONE d, OPEN-WITH-GAP g, BLOCKED b), open o"; "gates: G0..G5"; "wave: W<n>, findings: HIGH h, MEDIUM m, residuals r"; "stall: k/3" (kept in docs/build/LOOP-STATE.json); then "LOOP-RUNNING" or "LOOP-COMPLETE". It fails if the ticket table's IDs are not exactly PLAN's 77.
- scripts/loop_invariants.sh exits non-zero when: PLAN.md or LOOP.md differs from its first commit (R1); backend/audit/physics or golden.lock changed outside P1-12, or the physics hash does not reproduce (R5); check_r19.sh fails (R19); gitleaks or licence_gate.py fails (R9, R11); a lockfile is stale (R17); or the test ratchet fails (R4). The ratchet is docs/build/TEST-RATCHET.json: collected Python and TypeScript test counts may not fall, and the count of skip, xfail, deselect and .skip markers may not rise, unless a "Corrected tests" ledger entry names the test.
