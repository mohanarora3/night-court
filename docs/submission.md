# Submission wording: with the gap named, or not at all

Two outcomes, both honest, and the choice is his. This file exists so the words
are ready and nobody writes them in a hurry at 11:50 PM.

Nothing here opens the submission flow or signs in to WeMakeDevs.

---

## A. Submitted as an honest partial

Use this if the Tirion session runs (then say what it did) or if it does not run
and he decides a partial entry is worth more than none.

### The one-line description

> An unattended, resumable crew that finds, classifies, fixes and verifies flaky
> Python tests, with a durable queue, a kill/resume proof, and a six-hour
> unattended run log.

### The paragraph that has to be there

> Written by an AI coding agent working in this repository. Tirion was installed
> and one real change was authored through its own headless interface on 22
> December: `nightcourt start --fail-on`, session 1, reviewed and committed as
> `aa2043e`, with the prompt and the result recorded in `docs/tirion-session-log.md`.
> Everything else in the repository predates that session, so **the project was
> not built with Tirion** and I am not claiming it was. The crew's fixer is
> deterministic Python, and no model was in its decision path. The six-hour window (11:16 to 17:16 IST on 21 December) ran
> unattended under the Omega CLI's subagent runner, but it was **not one
> uninterrupted process**: the host kills detached processes, so it spanned
> twelve machine restarts, most of which resumed from durable state and at least
> one of which started a fresh job after a workspace restore rolled the state
> back.

If the Tirion session did run, replace the first sentence with what it actually
did, cite the commit, and keep every other sentence.

### What is proven, in the words to use

* 27 crew jobs over 32 runs: 28 completed, 4 interrupted and resumed, 402 work items finished, in the log at
  `runs/omega-night-shift.log` (1,940 lines).
* 50 `flaky` calls on the same two tests and 28 `real_bug` calls on the same one
  bug; 50 patch applications, all 50 verified by re-running the test, none
  accepted unverified. The demo repo holds 2 flaky tests and 1 real bug, so these
  counts are calls per job, not distinct defects.
* Kill and resume: `scripts/demo_kill_resume.sh`, and the `job.resumed` lines in
  the log with `runs_retained` greater than zero.
* SonarQube Cloud quality gate passing on `main` on new code: 88.9% new-code
  coverage, all six conditions OK. It is a new-code gate, so say that too.

### What must not appear

* "Built with Tirion", "authored with Tirion", "Tirion drove the crew". One
  reviewed change is real; the rest of the project predates it.
* "One uninterrupted six-hour run", "no restarts", "survived every restart
  without losing state".
* "A local model ran the agents". It did not; the model was tested and rejected.
* Any claim of a live pull request. The branch is produced and verified, never
  pushed.

### Form fields

* Repo: https://github.com/mohanarora3/night-court
* Video: `docs/night-court-demo.mp4` (2:04) in the repo; the shot list is `docs/video-script.md`
* Run log: `runs/omega-night-shift.log` in the repo
* Feedback on Tirion and Omega: `docs/feedback-form.md`, with the Tirion
  section's status line left in place
* Anything else asking which tools were used: an AI coding agent for authoring
  (name the product yourself if the form asks for one), Omega CLI for
  supervision, Ollama installed and tested but not driving anything, SonarQube
  Cloud for the gate. Tirion: installed, adapter written, no session.

---

## B. Not submitted

Use this if he decides a partial entry is worse than none, or if the rules read
as requiring Tirion strictly.

Then nothing is sent through the submission flow. The repository stays public as
a piece of work with an accurate README, and the six-hour log stays in it.

If he wants to tell the organizers why, one short note, and only from his own
address:

> Thank you for running Night Shift. I built Night Court, an unattended crew for
> flaky tests, and it ran for six hours with a full log, but I did not build it
> with Tirion and I would rather say so than submit it as if I had. If a partial
> entry with that gap stated is useful to you, I am glad to send it; if the rule
> is strict, I will sit this one out and try again next time.

That note is optional. Not submitting needs no explanation.

---

## The deadline

Night Shift closes Wednesday 23 December 2026, 11:59 PM IST. If the Tirion
session has not run by the afternoon of 23 December, the choice above has to be
made on what exists, not on what might still happen.
