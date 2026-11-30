# Stability from 1.0

Release: 1.0.0 (spec 1.0).

This page says what a 1.x release keeps, what it can add, and what waits for 2.0.0. It covers
the public API, the record formats, the reason codes and the receipts. [SPEC §8](../SPEC.md#8-versions)
is the contract for versions. This page applies it, and it adds the rule for the public API.

## The versions of 1.0

The 1.0.0 release implements spec 1.0. Each release 1.y.z implements spec 1.0, and it verifies
each receipt of spec 1.0 (SPEC §8.6, rule 2). Spec 1.0 has the decisions of spec 0.13, which was
on main only and has no release.

| Version | Form | What changes it |
|---|---|---|
| Spec version | `MAJOR.MINOR` | Another receipt for a packet that the spec version accepts (SPEC §8.1). |
| Package version | `MAJOR.MINOR.PATCH` | From 1.0, its major number is the major number of the spec version (SPEC §8.2). |
| Format version | a positive integer | A change to a format that is not only an addition (SPEC §8.3). |

## The public API

The public API is these names:

- the names in `groundgate.__all__`, except `Judgment`;
- the name that each page in [docs/api/](api/) documents, except the experimental names below.

Each page in `docs/api/` gives the parameters, the result and the errors of its name. These are
also part of the public API. Each other module and each other name is internal. A release can
change an internal name with no notice.

| Change to a public name | Release |
|---|---|
| A new public name | next minor |
| A new optional parameter, with a default that keeps the earlier result | next minor |
| A corrected fault that changes no receipt and no format | next patch |
| A removed or renamed name | 2.0.0 |
| A changed signature: a removed or renamed parameter, a new required parameter, or another type of result | 2.0.0 |

## The formats

[SPEC §8.5](../SPEC.md#85-the-formats) lists each format and the text that defines it.
`tests/test_versions.py` fails when the code and that list do not agree. The rules of SPEC §8.3
apply to each format:

- A 1.x release can add to a format. It can add a member that a writer can leave out, or a value
  that an earlier release refuses. Each object that was valid stays valid, with the same meaning
  and the same digest.
- Each other change gives the format its next version, such as `facts@2` after `facts@1`. The
  earlier version keeps its name. The changelog says when a release stops reading or writing it.
- `reading-cache@1` is internal. A release can change it (SPEC §8.5).

## The reason codes

The reason codes are in SPEC §3, and `src/groundgate/codes.py` has one line for each code. A
receipt holds the code of each decision. So a code follows the rule of receipts (SPEC §8.4):

- A 1.x release can add a code that only a packet with a new optional input can get.
- A new code that a packet with no new input can get changes a receipt. It waits for spec 2.0.
- A removed or renamed code, or another meaning of a code, changes a receipt. It waits for spec
  2.0.

## Receipts

- A 1.x release gives the same receipt to each packet that an earlier 1.x release accepts. So
  each 1.y.z release verifies each receipt of spec 1.0.
- A change of the receipt of an accepted packet waits for spec 2.0, in package 2.0.0.
- A receipt of spec 0.13 or earlier does not verify in a 1.x release. The last release of its
  spec version verifies it (SPEC §8.6, rules 3 and 4). `verify` names that release. Spec 0.13 has
  no release, so for a receipt of spec 0.13 `verify` names no release.

Keep, with each receipt, the inputs of its packet. The receipt holds its spec version.

## Experimental parts

These parts are outside the rule for the public API. A 1.x release can change or remove them:

- the judgments: the `judgments` input of `admit` and `verify`, and `gg.Judgment`
  ([guide](guide.md#recorded-judgments));
- `groundgate calibrate` and its 7 formats in SPEC §8.5 ([calibrate.md](calibrate.md));
- the extract runner: `groundgate.extract` and its record `groundgate-run/6`;
- the readers: `groundgate.read`, `groundgate.read.document` and the layout format
  `groundgate_layout` ([extensions.md §11](design/extensions.md#11-stability-for-10)).

SPEC §8 still applies to the receipts and the formats of these parts. A release that changes the
receipt of an accepted packet takes a new spec version, also when the packet has judgments.

## Upgrade from 0.17.0

The 0.17.0 release implements spec 0.12. The 1.0.0 release implements spec 1.0. These are the
changes for the data that 0.17.0 wrote:

- **Two decisions.** A candidate of a `corroborate` proposer at a member of a rejected record now
  sends its record to review (`RECORD_MEMBER_REJECTED`, #736). A record with a null member whose
  cell in the row of the record has text now goes to review (`RECORD_MEMBER_UNREAD`, #820). Each
  other decision keeps its outcome, its codes and its values.
- **The digests.** The prefix of each digest is `groundgate/1.0:`, not `groundgate/0.12:`
  (SPEC §6). So each digest in a receipt of 1.0.0 differs from the digest that 0.17.0 gives to the
  same object. The order of the decisions in a receipt can also change, because the receipt sorts
  them by candidate digest.
- **Receipts.** `verify` in 1.0.0 does not verify a receipt of spec 0.12. It gives this problem:
  `receipt was decided under spec 0.12; this groundgate implements 1.0. groundgate 0.17.0
  implements spec 0.12: verify the receipt with that release (SPEC 8.6)`.
- **Run records.** The extract runner of 1.0.0 does not replay a record from 0.17.0. The record
  names the core spec 0.12.
- **Calibration.** A `calibrate` work directory that `sample` made with 0.17.0 has spec 0.12. The
  later steps refuse it. Sample again in a new work directory.

To verify a receipt of spec 0.12:

1. Keep the receipt with the inputs of its packet.
2. Install groundgate 0.17.0 in a separate environment, for example a new virtual environment.
   Do not install it in the environment of 1.0.0, because one environment holds one release.
3. Run `groundgate verify` of 0.17.0 in that environment, with the receipt and each input that
   `admit` got.

To get a receipt of spec 1.0 for the same packet, run `admit` of 1.0.0 again with the same
inputs. Keep the receipt of spec 0.12 if you must prove the earlier decision.

## See also

- [SPEC §8](../SPEC.md#8-versions): the spec version, the package version and the format
  versions.
- [CHANGELOG.md](../CHANGELOG.md): the spec version of each release, and each format that a
  release stops reading or writing.
- [SECURITY.md](../SECURITY.md): the release that gets security fixes. A release of an earlier
  spec version gets no corrections (SPEC §8.6).
