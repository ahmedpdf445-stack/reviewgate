# Publish drafts

Nothing here has been posted. Each item needs approval before it goes out, and
the repo has to be public first, because every draft links to it.

Order matters: repository, then the one post, then the replies. Replying before
there is anything to read is how a launch reads as spam.

Brand: ZARVADON. The repository goes under `github.com/ahmedpdf445-stack` as
`reviewgate`. No other brand names appear anywhere in this package.

---

## 1. Repository

Name: `reviewgate`
Description: `Review-capacity triage for code that lands faster than it can be read. ZARVADON.`
Topics: `code-review`, `static-analysis`, `developer-tools`, `ai-assisted-development`, `triage`

Suggested release: `v0.1.0`, tag on the first commit.

---

## 2. X

Three posts, threaded. Post 1 is the finding, not the product.

**1/**

> I built a tool that orders a review queue by risk.
>
> The first version caught 10 of 200 injected defects at the same budget where reading the queue in arrival order caught 49.
>
> It was worse than doing nothing, and the harness told me so.
>
> What fixed it: 1/4

**2/**

> Version 1 put diff size in the risk score.
>
> So the biggest diff in the queue was also the highest ranked. A 2,400-line review budget went to 14 large commits while four-line credential leaks waited behind them.
>
> Size is not risk. Size is cost.

**3/**

> Separating them, and ranking by severity first then risk per unit of cost:
>
> 110 of 200 defects caught at the same 20% budget, vs 49 for arrival order. Same lift on a repo the tool had never seen (+28.5pp).
>
> It still cannot see inverted conditions or silent nulls. 90 of 200 are invisible to it.
>
> Repo + full numbers: <link>

---

## 3. LinkedIn

> A reviewer can read about 2,400 changed lines a day before the review stops being a review.
>
> Code generation did not get that limit raised. So the useful question stopped being "how do we review more" and became "what should a human read first".
>
> I built reviewgate to answer the second question, and the first version failed in a way worth posting about.
>
> It scored a diff by summing rule severities and adding a term for size. That meant the largest diff in the queue was also the highest ranked. Measured against reading the queue in arrival order, at the same budget, it caught 10 defects where doing nothing caught 49.
>
> The fix was to separate risk from cost: severity of the worst finding decides order, size only decides price. On 440 diffs built from three open-source repositories, that moved detection from 49 of 200 to 110 of 200 at a 20% review budget, and the same lift held on a repository the tool had never seen.
>
> What I am not claiming: it cannot see about 45% of the injected defects, because inverted conditions and values silently replaced with None leave no trace in a diff. At a realistic defect rate the top of its queue is right about 14% of the time. It is a triage tool, not a reviewer.
>
> Repository, benchmark harness and the honest version of the numbers: <link>
>
> #code-review #engineering #AI #developer-tools

---

## 4. Reddit

Best fit: r/ExperiencedDevs (discussion, tolerates "I built a thing" if the
numbers are there) or r/devops (tooling). Post the text, not a bare link.

Title: `I built a risk-ordered review queue. The first version was worse than reading commits in order.`

Body:

> Context: our team's review queue grew faster than we could read it, and "review more carefully" is not a plan.
>
> So I built a small tool that parses a diff, runs 29 rules over it, and orders a queue by severity and risk-per-review-cost. Before writing the docs I built a harness to check whether the ordering was worth anything.
>
> The harness: 240 real merged commits from flask, requests and django as the clean half, 200 real source files with one injected defect each as the defective half. Same review budget on both sides, 400 random arrival orders per cell.
>
> First version caught 10 of 200. Arrival order caught 49. The cause was that size was in the risk score, so the queue filled with the largest diffs.
>
> After separating risk from cost: 110 of 200 at a 20% budget, and +28.5pp on a repository built after the last code change and run once.
>
> The part I keep coming back to: 90 of 200 defects were invisible to it. Inverted conditions, `return None` where a value used to be, off-by-one boundaries. No ranking fixes a detector that cannot see the defect. If anything, this convinced me that review capacity is a detection problem, not a sorting problem.
>
> Repo with the harness and every number: <link>
>
> Happy to be told the benchmark is wrong. Mutation-based labels are the weak part and I would rather hear it now.

Note: the user's Reddit account is currently banned at platform level. This post
cannot go up until that is resolved; do not create a second account to route
around it.

---

## 5. Replies to the threads that started this

Two threads, both verified live on 19 December 2026. Replies should add
something to the conversation and carry a link only where the subreddit allows
it. Ten replies that land beat fifty that say "look at my project".

**A. r/devops, "Juniors are not learning anything anymore"**
`https://www.reddit.com/r/devops/comments/1ykkkrp/juniors_are_not_learning_anything_anymore/`

Angle: the thread is about understanding, not throughput. Do not pitch a tool at
it. Reply as someone who measured the same pressure.

> The thing I keep hitting is that review is where understanding used to be
> transferred, and it only works if the reviewer has time to ask "why this way".
> Once the queue is longer than the day, the review turns into a skim and the
> questions stop.
>
> I spent a week measuring that: how much of a review queue a person can actually
> read, and whether ordering it by risk changes what they catch. It does, by a
> lot, but it does nothing for the understanding part. Ordering a queue is not
> mentoring.

**B. r/ExperiencedDevs, "NextGen SWE is depressing"**
`https://www.reddit.com/r/ExperiencedDevs/comments/1ym18r1/nextgen_swe_is_depressing/`

Angle: the thread is about culture. Agree with the diagnosis, add one measured
fact, do not link unless asked.

> The part that matches my experience is the capacity argument, not the "AI writes
> bad code" one. I built a benchmark out of real commits from a few OSS repos and
> injected defects, and the honest result was that a static pass over a diff sees
> about half of them. Inverted conditions, a return value quietly replaced with
> None: nothing in the text says "this is wrong".
>
> So the reviewer is still the only detector for that half, and the reviewer is
> the thing we just gave less time to. That is the loss, more than the code
> quality.

**C. LinkedIn, Addy Osmani's post on AI and software engineering**
`https://www.linkedin.com/posts/addyosmani_ai-programming-softwareengineering-activity-7537417544517763072-CxHW`

Angle: short, professional, links in the first comment if the platform penalises
links in the body.

> The bottleneck moved from writing to reading, and reading does not scale the way
> writing just did. I measured it on a benchmark of real commits: ordering a review
> queue by risk instead of arrival put roughly 30 percentage points more defects in
> front of a reviewer at the same budget. Full write-up with the numbers and the
> failure cases: <link in first comment>

---

## 6. What not to say

- Do not claim a percentage of bugs caught. The honest number is "110 of 200
  injected defects of eleven classes", and it needs the second half of the
  sentence.
- Do not say it was tested on a team. It was not.
- Do not present the 55% as a general detection rate. It is a rate on this
  corpus, with mutation-generated defects, and the technical document says so.
- Do not post the LinkedIn text to Reddit and the Reddit text to LinkedIn. They
  read differently for a reason.

## 7. Sequence and timing

1. Publish the repository, confirm it renders (README tables, image-free).
2. LinkedIn post, weekday morning Cairo time.
3. X thread the same day, a few hours later.
4. Replies within 48 hours, one per thread, in the order above.
5. Answer comments for a week. The benchmark critique is the valuable part.
