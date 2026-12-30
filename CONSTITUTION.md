# Groundgate constitution

Version 6, 2026-12-30.

## Purpose

groundgate is a deterministic admission layer for LLM document extraction. It checks each
proposed value against the text that the value cites, with fixed rules and no model in the
decision. You give it a document, a schema, and the facts an extractor proposed.

The goal is to admit as many fields as possible with the right value, while wrong values almost
never get in.

## Boundaries

- The core reading rules are fixed at spec 0.12. The core adds only value kinds: date, record and passage. A new layout need goes into a document-family profile, or into the structure reader as a second proposer. An optional input of the packet can add a check, a unit place, a dash match of a passage label or a printed null word to the core. Each packet without that input keeps its decision.
- A versioned document-family profile is the unit of calibration. Each receipt names the profile digest.
- Review answers and the decisions of an outside approver are suggestions. Only blind audit labels and gold set labels set an error bound.
- Groundgate admits and records. It does not decide approval or activation, and it does not write the content that an application serves.
- One gate and one profile format serve source texts and the documents of a user.
- A separate report can compare the numbers of a model answer with the passages that the answer cites. It has its own format and its own reading rules. It admits nothing, and it changes no decision and no receipt.

## Principles

- **The core has no dependencies.** Anything that needs a package goes behind an extra
  (`[pdf]`, `[ocr]`, `[langextract]`) and imports it lazily. Only three modules start a
  process, each with a list of arguments, no shell and a timeout: `read/ocr.py` starts the
  `tesseract` program, `read/crop.py` starts `python -I` to render a crop of a scan for the
  review page, and `read/bound.py` starts `python -I` to run each read of a PDF, markup or
  office file with a time limit and a memory limit.
- **No model inside the decision.** The decision is a pure function of its inputs. A model's
  answer enters only as a recorded input (#66), and the core never imports a model. Examples may
  call models; they cache the output so they rebuild without keys.

## Evidence

I judge every rule by two numbers: the facts admitted with a right value, and the wrong
extractions admitted (escapes). Reviews are the cost between them: each one is a value that a
person confirms by hand.

- **A change to a decision is a new spec version, and it comes with vectors.** If a rule in
  SPEC.md changes, add or edit a vector in `conformance/build.py` before the code, write the
  expected outcome by hand, and run `uv run python conformance/build.py`. Never generate
  expectations by running groundgate.
- **Every reason code keeps two vectors.** `tests/test_conformance.py` enforces it.
- **A new rule is measured on documents it was not written from.** Never tune a rule on the v0.1
  set in `bench/` or set 2 in `bench/set2/`, and never change their published numbers.
- **A rule about keys or layout is measured on two kinds.** One of them is not the kind that the
  rule was written from. The key rules of spec 0.3 came from FDA labels, and `bench/status`
  measures them on IRS publications (#113).
- **Every benchmark number matches its set's `results.json`.** This applies to the README, a
  `RESULTS.md`, the changelog and an issue. Rescore with `bench/score.py` and `bench/report.py`;
  don't type numbers.
- **Examples rebuild byte for byte.** If you touch `src/`, run
  `uv run python examples/irs-590a/build.py` and commit any change it makes. CI fails otherwise.

## Contributions

- Keep product, employer and client names out of the repository, including commit messages.
- By contributing you agree that your work is licensed under Apache-2.0.

## Governance

<!-- governance:start v1 -->
This project follows the project standard in `docs/STANDARD.md`. That file is an exact copy from `mohanraj00/.github`. The standard owns the rules for builds, reviews, approvals and CI. A project exception to the standard is valid only when the standard records it.

The documents own these topics:

- `CONSTITUTION.md`: the purpose, the boundaries, the principles, the evidence rules, the contribution rules and the version log.
- `docs/STANDARD.md`: the builds, the reviews, the approvals and CI.
- `AGENTS.md`: the layout, the check command and the review guidelines.
- `CLAUDE.md` and `GEMINI.md`: imports only.

These rules apply to each change:

1. A harness does not review its own change. The Codex security review is the one exception, as the standard says.
2. The agents use the owner login. An agent never approves a PR and never merges a level 1 PR. An agent never adds the labels `accepted`, `security-reviewed`, `cross-reviewed` or `ready-for-review`.
3. The owner merges each level 1 PR.
4. Each tag, release, package publication, visibility change and outreach step needs a separate owner approval.
<!-- governance:end v1 -->

## Amendment

Change this constitution when the owner changes direction or evidence changes a decision. A change is a level 1 PR. Record the reason in the change, and add an entry to the version log.

Change the governance block only with a new version of the template in `mohanraj00/.github`.

## Version log

### Version 6, 2026-12-30

The Boundaries section permits one separate report: each number of a model answer must be printed in a passage that the answer cites. Reason: each application that lets a model write an answer from admitted passages needs this check, and today it writes the check itself (#941). A model answer is no extracted value, so the Purpose section did not cover it. The report is not a part of `admit`.

### Version 5, 2026-12-29

The Boundaries section permits two more optional inputs. With the first one, the dashes of SPEC 4.5 match each other in the label of a passage. Reason: two printed forms of one source use a hyphen and an en dash for the same section label, so the gate rejects a correct passage (#942). With the second one, a `string` field accepts a printed word such as `None`. Reason: a table can print this word as a heading, and the gate rejects it (#963). Each input is off by default, and it changes no existing receipt.

### Version 4, 2026-12-14

The Boundaries section permits one more change of the core: an optional input can add a check or a unit place. Reason: the fixed reading rules admit a wrong sign (#912) and a value on a doubted word (#911), and they refuse a unit that a column heading shows (#920). A new default needs spec 2.0. An optional input corrects these cases in 1.x and changes no existing receipt. The owner approved the rules on 2026-12-14 (#912).

### Version 3, 2026-11-29

A third module starts a process: `read/bound.py` runs each read of a PDF, markup or office file in a child process with a time limit and a memory limit. Reason: the counts of the readers do not cover each path inside the parser libraries. A security review found paths with no count, and a list of counts cannot be shown to be complete. One outer bound for each read covers them (#791).

### Version 2, 2026-11-12

The Boundaries section gets project text: fixed core reading rules, the profile as the unit of calibration, and two feedback channels. Reason: twelve spec versions added reading rules from the failures of each bench set, and the held-out miss rate stayed above 60%. The tracking issues are #639, #640, #642 and #643.

### Version 1, 2026-11-09

The first version. It moves the existing project rules from `README.md`, `AGENTS.md` and `CONTRIBUTING.md` into the sections of template v1, and adds the governance block. Reason: the project standard gives each project one constitution with the same sections and the same governance block.
