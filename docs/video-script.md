# Demo video: what is on screen, second by second

The video is `docs/night-court-demo.mp4`, 2:04, 1280x720, captions, no audio and
no voiceover. Every terminal frame is real output captured from this repository;
nothing on screen is typed by hand for the camera. It is rendered from a script
rather than screen-captured, so the text is crisp but the terminal chrome is
drawn, not filmed.

| Time | Shot | Source |
| --- | --- | --- |
| 0:00–0:06 | Title: Night Court, "an unattended crew that finds, classifies, fixes and verifies flaky Python tests", Night Shift 2026 | card |
| 0:06–0:14 | Architecture: repo in, Scout, Judge, Fixer (via Tirion), Bailiff, report and Sonar gate out, durable state and log underneath, Omega over the run | `docs/architecture.png` |
| 0:14–0:25 | Tirion's session prompt: one scoped change, `--fail-on` | `docs/prompts/tirion-session-1.txt` |
| 0:25–0:34 | The session's own result JSON: `sess_70d668ca6a0a22eb`, completed, exit 0, three files | `docs/tirion-session-1-result.json` |
| 0:34–0:49 | The diff it wrote, part one: the `cmd_start` body | `git show aa2043e -- nightcourt/cli.py` |
| 0:49–0:58 | The diff, part two: the flag added to the parser | same |
| 0:58–1:07 | SonarQube gate on `main`, read live: OK, new-code coverage 88.9% | SonarQube Cloud API |
| 1:07–1:31 | Kill and resume: SIGKILL mid-job, 6 items done and 16 runs retained, resume completes the same job with 15 items and 80 runs | `scripts/demo_kill_resume.sh` |
| 1:31–1:46 | Six hours, counted from the log: 28 jobs, 402 work items, 50 flaky fixed, 50 verified, 28 real_bug left alone, 1,940 lines, 12 restarts, one after a snapshot restore rolled the database back | `runs/omega-night-shift.log` |
| 1:46–2:04 | Morning report: produced, refused to touch, restarts, "needs you: nothing merged", and what the run is not | card |

The scope line — Tirion was used for one change, not to build the project — is a
caption on the prompt shot, not the headline.

Re-render with `python3 /workspace/video2/render2.py` on the machine that holds
the captured outputs; the script reads the prompt, result JSON, diff, Sonar API
output and kill/resume transcript from `/workspace/video2/in/`.
