# Key Prompts

A selection of the prompts that shaped this build, with notes on why each was structured the way it was.

---

### 1. The brief

> "the plan is to build a dashboard to understand an engineer's impact / contributions… The most important part of this task is understanding the engineer's impact (thinking outside of the box) - not just how many pr's they did. I have a few ideas in mind… leverage… load-bearing… stays shipped… sustained engagement… You are an expert engineer analyst who goes above and beyond my ideas. Go above and beyond my ideas, push back, and agree with what makes sense, come up with new ideas as well."

Opening the task by sharing my own rough ideas while asking the model to push back. This framing is deliberately collaborative: it gives the model *permission* to disagree, and it puts the burden of framing on both sides. The alternative — "build me a dashboard that does X" — gets you exactly X. Asking for pushback got me Review Capital as a 5th dimension, which is the thing that makes the submission memorable.

---

### 2. Scope gates before execution (via AskUserQuestion)

> "What's the deliverable form? / Scope? / How should engineers be ranked? / How should we handle bots?"

I didn't write these as a list — they were asked through the IDE's structured question tool *before* planning was finalized. Four scoping decisions that shape everything downstream. Critical because the "right" implementation of rank changes entirely based on whether the output is a CLI, a dashboard, or a notebook.

---

### 3. Architectural tightening after the plan was drafted

> "1. timeline is tight. tighten the first-pass scope: 60 days first pass, co-change graph 180 days not 365, git-blame optional. 2. gravity and blast radius are double-counting directory ownership. move modal-author subsystems entirely into blast radius. 3. i want one more metric that's genuinely clever… pagerank on the review graph… this is the thing that makes this submission memorable. 4. methodology can NOT be hidden on a separate page only."

One prompt, four hard constraints. Structured this way because the model had drafted a plan that was 85% right and needed surgical edits. The `3.` item — "i want this signal somewhere, it's the thing that makes this submission memorable" — is the one I'm most proud of. Explicitly framing *why* a signal matters ("memorable") is more durable than describing *what* the signal should compute.

---

### 4. Orchestration pattern (audit over parallelism)

> "i don't want a single agent doing everything sequentially. this project has natural parallelism and i want to delegate… the main thread's job is not just to orchestrate parallel agents, it's to verify their output before the next stage runs… audit checkpoints are mandatory… don't silently pass bad data downstream. auditing is the main agent's primary job, parallelizing is secondary."

This prompt reshaped the entire execution model. Parallel agents without audit gates produce beautiful broken output fast. The inversion — main thread's primary job is *auditing* — caught the 1000-result search cap bug, the identification heuristic bug, and the mendral-app automation account all before they reached the final ranking. Written as a pattern the model should internalize, not a one-time directive.

---

### 5. The Stage 1 agent briefs (5 in parallel)

> "You are Agent A in a parallel 5-agent pipeline build… READ FIRST (in this order): [plan], [SQLite schema], [config], [connection helper], [contract]. Files to create: [exact paths]. Key GraphQL fragments: [...]. Rate limiting: [...]. Tests: [...]. Verification: `uv run pytest tests/test_store.py`."

Every Stage 1 agent got a brief with the same structure: project context → READ FIRST with absolute paths → files-to-create with exact paths → formulas → tests → verification → deliverable report format. Structured like this because subagents don't see the conversation; they need a fully self-contained contract. The READ-FIRST ordering matters — contract files before implementation guidance, so the agent understands what it's writing *against* before it writes.

---

### 6. Visible explainability (the info icon mandate)

> "every score, metric bar, and composite number on the main page needs a small info icon (lucide-react Info, size 12, muted zinc color) next to it. the icon is the visual cue that the thing is hoverable. without the icon, viewers won't realize there's depth underneath… the principle: if a number or label is not immediately self-explanatory, it needs a visible info cue and an on-hover explanation. no 'figure it out yourself' moments."

The principle at the end is the prompt's actual value. "No figure-it-out moments" became a test I could apply to every hover interaction in the UI. Without that principle, I'd have shipped hidden affordances (hover the number to reveal depth) and viewers would miss the methodology entirely.

---

### 7. Crunch-mode scope ruthlessness

> "stop the co-change commit fetch. we can't afford another 30-45 min on this. here's the change: skip step 4 entirely… replace centrality-weighted LOC with a cheaper proxy: file-touch frequency computed from the 90-day PR data we already have in cache… methodology page: note that centrality was computed from 90-day file-touch frequency as a proxy for the 180-day co-change pagerank we originally planned. mention this is a simplification for time."

The structure of this prompt is the story. It's not "make it faster" — it's (1) here's the problem, (2) here's the replacement signal, (3) here's the methodology note to preserve trust. Specifying the methodology note alongside the technical change is what keeps the final product honest when we cut corners. That note lives in `data.json → methodology.v2_signals` and renders verbatim on the `/methodology` page.

---

### 8. Suspicion as a triggered action

> "if ANY of the top 5 on the final ranking looks suspicious (bot-like patterns, impossible PR cadence, or accounts that don't read as real engineers), exclude them and re-rank. i'd rather ship a clean top 4 + 1 honorable mention than a top 5 with a bot in it. flag them as 'suspected automation, excluded' in the methodology."

Not "check if there are bots" — "if you find something suspicious, act on it without asking." This is how `mendral-app` got caught. The model investigated the account (`type: "Organization"`, blog is mendral.com, all PRs are automated chore/regen work), determined automation, and added it to the filter. The prompt gave permission to act decisively without routing through another approval step.
