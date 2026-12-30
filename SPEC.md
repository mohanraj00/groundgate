# groundgate specification v1.0

Status: stable, for groundgate 1.0.0 and each later release 1.y.z (§8.6). Version string:
`groundgate/1.0`. groundgate 1.1.0 adds the `mass` vocabulary pack (§4.8). groundgate 1.3.0 adds
the optional policy member `extra_checks` (§2.4) and the optional field member `unit_heading`
(§2.3). groundgate 1.4.0 adds the extra checks `heading_unit_between` and `rejected_member`
(§2.4), the optional field member `unit_heading_page_start` (§2.3) and the optional completeness
member `audited` (§4.16). groundgate 1.5.0 adds the optional policy member `unicode` (§2.4)
and the optional field members `label_any_dash` and `printed_null_words` (§2.3). The release after 1.5.0
adds the number report of a cited answer (§4.21), which changes no decision and no receipt.

Spec 1.0 is the first stable spec version. Its decisions are the decisions of spec 0.13, which
was on main only and has no release, with one change (#820, #822, #824). A record with a null member whose
place in the row of the record has text goes to review (§4.12, `RECORD_MEMBER_UNREAD`). Such a
record gets the code, the member `unread` and the outcome `needs_verification`, and each value of
it that passed gets `RECORD_NOT_ADMITTED`. Each other decision keeps the outcome, the codes, the
values and the members that spec 0.13 gives it, and its receipt differs only in the version
string: the member `groundgate` is `1.0`, and each digest changes because its prefix holds the
version string (§6).

Spec 0.13 changed one decision of spec 0.12 (#736). A candidate of a `corroborate` proposer (§2.4) at a
member of a record that is rejected sends its record to review (§4.12, `RECORD_MEMBER_REJECTED`).
Each other decision of a packet keeps the outcome, the codes, the values and the members that
spec 0.12 gives it. For such a decision, the receipt differs only in the version string: the
member `groundgate` is `0.13`, and each digest changes because its prefix holds the version
string (§6). A record that the new rule changes gets the code, the member `rejected` and the
outcome `needs_verification`, and each value of it that passed gets `RECORD_NOT_ADMITTED`. A
packet with no `corroborate` proposer, or with no rejected candidate of one at a member, gets no
other change. A receipt of spec 0.12 still verifies and replays under the rules of spec 0.12,
with groundgate 0.17.0, the last release of spec 0.12. A release of spec 1.0 names that release
for a receipt of spec 0.12 and checks nothing more (§8.6). Spec 0.13 also gives the rule that retires a built-in
pack version (§4.8). It retires no version, so this rule changes no decision and no receipt.

Spec 0.12 was released with groundgate 0.14.0, in the `v0.14.0` tag. groundgate 0.15.0 adds §4.10 to
§4.17 to spec 0.12: the profile, the value kinds `date`, `record` and `passage`, closed
options and the packet members `pin`, `places`, `completeness` and `outline`. A packet that
uses none of them is decided as in 0.14.0 and gets the same receipt, so the version string does
not change. groundgate 0.16.0 adds §5.2, the `facts@2` export of a reviewed packet, §4.18,
the blind audit sample, and §4.19, the calibration events. groundgate 0.17.0 adds §4.20, the
review API. They change no decision and no receipt. Version string of spec 0.12: `groundgate/0.12`. Spec 0.11 was released with
groundgate 0.11.0 and is in the `v0.11.0` tag. Spec 0.10 is in the `v0.10.0` tag. Spec 0.9 is in the `v0.9.0` tag,
spec 0.8 in the `v0.8.0` tag, spec 0.7 in the `v0.7.0` tag, spec 0.6 in the `v0.6.0` tag, spec
0.5 in the `v0.5.0` tag, spec 0.4 in the `v0.4.0` tag, spec 0.3 in the `v0.3.0` tag, spec 0.2 in
the `v0.2.0` tag, and spec 0.1 in the `v0.1.0` tag. Any change to how
a candidate is decided is a new version with a new version string (§8). An implementation conforms if
it produces the outcome, codes and missing parts of every decision, the parts and the evidence
units where a vector gives them, the coverage findings, and the relation results where a vector
gives them, in every vector
under `conformance/vectors/`, and refuses every packet under `conformance/invalid/` with no
receipt.

## 1. Purpose

An extractor (an LLM, LangExtract, a human, a rules engine) **proposes** candidate facts about a
document. groundgate **decides** what happens to each one, deterministically:

| Outcome | Meaning |
|---|---|
| `admitted` | Every check passed and nothing needs a person. |
| `needs_verification` | Nothing failed, but at least one flag says a person should look. The decision carries the evidence location. |
| `rejected` | A check failed. The fact must not enter the dataset. |

Every run produces a **receipt**: the inputs' hashes, one decision per candidate with its reason
codes, coverage findings, and a hash of the whole. Re-running on the same inputs reproduces the
receipt byte for byte.

groundgate checks what can be checked mechanically: the value is present at the cited location,
with the right unit, and nothing nearby changes its meaning (a qualifier, a scale word, a
conflicting proposal). The extractor can cite more than the value: the sign, the scale, the unit,
the key and the field's own words, each at its own place (§4.6). It can also cite a reference that
the app supplies, an external source, or its own knowledge (§2.5). groundgate admits what checked
evidence supports, plus what the app's policy allows for evidence that it cannot check (§2.4), and
the receipt says which. The app can also state relations between fields, such as a total and its
parts, and a relation that fails sends its values to a person (§3.4). groundgate does **not**
judge whether the text means what the field claims.
Anything it cannot prove is flagged, not silently admitted. A model's answer can enter a decision
only as a recorded judgment (§2.6), never as a call: the decision stays a function of its inputs.

## 2. Inputs

### 2.1 Document

UTF-8 text in Unicode Normalization Form C. A document that is not NFC is an **invalid packet**:
the implementation raises an error and emits no receipt. Callers normalise before extracting.

`document_sha256` is the digest (§6) of kind `document` over `{"text": <text>}`.

A packet may give the **document source**: the URL that the app got the document from, a
non-blank string, or null. It goes into the receipt, and the policy can trust external sources on
its domain (§2.4).

A packet may also give a **source pin** (§4.14, #616): where the bytes of the document came
from. It goes into the receipt and changes no decision.

A packet may also carry **places** (§4.15, #614): the page and the box of each word of the
document, from a reader. With them, the receipt gives the page and the box of each value.

A packet may also carry **references**: other source texts that the app, not the extractor,
supplies. A reference can hold only the part of its source that matters.

```json
{"id": "irs-p17", "text": "...", "source": "https://www.irs.gov/publications/p17"}
```

`id` is a non-blank string, unique in the packet. `text` is a non-empty string in NFC. `source` is
a non-blank string or null (default). A reference can also have `set`, its position in the
document set (§4.13). Other keys, or a malformed reference, make the packet invalid. A reference's digest is of kind `reference` over `{"text": <text>}`.

A packet may also carry **packs**: the vocabulary packs and kind packs that the schema names
(§2.3, §4.8, §4.9), and the vocabulary packs that those kind packs need, as pack objects. Each
given pack must pass the checks of §4.8 and §4.9, or the packet is invalid.

A packet may also carry **doubt** (spec 0.12, #535): the spans of the document that a reader read
with a low confidence, as OCR does. It is a list of `{"start": s, "end": e, "confidence": c}`.
Each entry is a valid span of the document (§2.2), and `c` is a number in [0, 1]. The list is in
text order with no overlap: each span starts at or after the end of the span before it. The
default is `[]`. Other keys, or a malformed entry, make the packet invalid. These are the checks
of the `doubt` member of `document@1`, so an app copies that member as it is. `doubt_sha256` is
the digest of kind `doubt` over `{"doubt": <list>}`. A span can also be a place that the source
prints as struck, with the confidence 0: the reader reads the words well, but the source says that
they are no longer valid (#962). The rules for a doubt span do not change.

A packet may also carry **completeness** (#615): the statement of the reader that the text is
the complete reading of the source, or that parts of the source gave no text (§4.16). With
`partial` or `no_text`, a quote of the document that does not occur gets the code
`SOURCE_NOT_READ` (§3.1). It changes no other decision. A malformed completeness makes the
packet invalid.

A packet may also carry an **outline** (#638): the headings of the document, as a reader gives
them (§4.17). Only a `passage` field reads it. A malformed outline makes the packet invalid.

### 2.2 Offsets

A **span** is `{"start": s, "end": e}`: zero-based, half-open **UTF-8 byte** offsets into the
document, or into a reference for an item from that reference. A span is valid when `0 <= s < e <= len(bytes)` and both `s` and `e` fall on character
boundaries. Heuristic windows in §4 are measured in Unicode code points.

### 2.3 Schema

```text
{"fields": {"<name>": {
  "type": "number" | "integer" | "string" | "date" | "record" | "passage",
  "unit": "<unit code>" | null,
  "comparator": "eq" | "gt" | "ge" | "lt" | "le" | "approx" | "range",
  "minimum": "<decimal>" | "<date>" | null,
  "maximum": "<decimal>" | "<date>" | null,
  "formats": ["<date format>"],
  "options": ["<value>"] | null,
  "required": false,
  "multiple": false,
  "keys": ["<key>"] | null,
  "aliases": ["<words>"] | null,
  "columns": ["<words>"] | null,
  "markers": ["<words>"] | null,
  "unit_heading": false,
  "unit_heading_page_start": false,
  "description": "<text>",
  "template": "<pack id>/<field name>"
}},
 "units": {"<unit code>": {"prefix": ["<surface>"], "suffix": ["<surface>"]}},
 "checks": [{"id": "<name>", "check": "replace" | "unique" | "agree",
             "field": "<record field>", "member": "<member>", "compare": ["<member>"]}],
 "relations": [{"id": "<name>", "total": "<field>",
                "parts": [{"field": "<field>", "factor": "<decimal>"}],
                "tolerance": "<decimal>"}],
 "packs": [{"id": "<pack id>", "version": "<version>", "sha256": "sha256:..."}]}
```

Defaults: `type` `"number"`, `unit` null, `comparator` `"eq"`, bounds null, `required` false, `multiple` false,
`keys` null, `aliases` null, `columns` null, `markers` null, `options` null.

A field name (spec 0.11, #359) has 1 to 64 characters. Each character is a lowercase ASCII
letter, a digit or `_`, and the first character is a letter. So `net_sales` and `e` are names,
and `""`, `Net_sales`, `net sales`, `net-sales` and `2024_revenue` are not. The same rule
applies to the name of a field template in a kind pack (§4.9).

A `date` field (#612) holds a calendar date. Its rules are in §4.11: `formats` lists the
date formats that the field accepts, and `minimum` and `maximum` are dates in the normal form.
Only a `date` field has `formats`, and it must have it.

A `record` field (#613) holds an array of records. It has `members` in place of the other
members of a field, and its rules are in §4.12. `checks` lists the checks across the documents
of a set (§4.13).

`options` (#530) makes a `string` field **closed**: its value is one of a fixed list, such as
`monthly`, `quarterly` and `annual`. `options` is null or a list of 1 to 1,000 strings. No
option is blank, and no two options are equal after whitespace normalisation (§4.4). Letter
case counts: `Annual` and `annual` are two options. Only a `string` field can have options
that are not null, also as a member of a record (§4.12). A field template (§4.9) cannot give
options. Step 5 rejects a value that is not an option (§3). Each other check stays: the value
must still be in the cited text (step 10). After defaults, a field has the member `options`
only when its options are not null, so the digest of a schema with no options does not change.
Each other default of the list above is a member of each field after defaults, also of a
`passage` field (§4.17) and of a member of a record (§4.12). A `record` field after defaults has
`type`, `members` and `required`, and `description` when the field gives it. `units` is `{}` after defaults when the schema gives none.
The packet is invalid when `options` breaks one of these rules.

A `passage` field (#638) holds a citable section of the document, such as one numbered section
of a statute or one clause of a contract. Its rules are in §4.17. It has only `type`,
`required`, `multiple`, `description` and `label_any_dash`.
`label_any_dash` (groundgate 1.5.0, #942) is a boolean, default `false`. With `true`, the dashes of
§4.5 match each other in the label of the passage (§4.17). Only a `passage` field can have the
member, also when the member is `false`. After defaults, a field has the member only when it is
`true`, so the digest of a schema without it does not change.

`description` is optional; when present, it must be a non-blank string, with no length limit.
It has no effect on a decision, but is part of the schema digest.

`keys` makes a field **keyed**: its values belong to one of several conditions, such as the
indications of a drug, and each candidate names its condition. The keys are written in the
document's words (§4.5). `keys` is null or a non-empty list of strings, no key is blank, and no
two keys are equal after whitespace normalisation (§4.4) and the fold of each letter (§4);
otherwise the packet is invalid.
`aliases` are the field's names in the document's words, such as "loss from operations" for an
operating income field. A field item (§4.6) is checked against them. They follow the same rules as
`keys`: null or a non-empty list of strings, none blank, no two equal after whitespace
normalisation (§4.4) and the fold of each letter (§4).
`columns` (spec 0.12, #540) are the words of a column header that name the column of the field,
such as "Typ." or "Max.". `markers` (spec 0.12, #540) are the words next to a value that name
the field, such as "family" in "$800 family". Both follow the same rules as `keys`. A **column
word** of a field is a member of its `columns`, and a **marker word** is a member of its
`markers`. A mention of either is matched as a key mention is (§4.5). §4.6 reads them.
`unit_heading` (groundgate 1.3.0, #920) is a boolean, default `false`. With `true`, a unit item of
the field also passes at the heading cell of the value's column (§4.6, unit places). A field with
`true` must have a `unit`. Set it only for a field whose values have the unit of their column
heading. After defaults, a field has the member only when it is `true`, so the digest of a schema
without it does not change.
`unit_heading_page_start` (groundgate 1.4.0, #934) is a boolean, default `false`. With `true`, the
heading line of a heading cell can also be the first line of a page (§4.6, the heading cell on a
new page). A field with the member must have `unit_heading` `true`, also when the member is
`false`. Set it only when the documents of the application continue a table on the next page under
a repeated heading. Two tables with the same heading look the same to the gate, so the member is
the statement of the application that a repeated heading continues the table above it. After
defaults, a field has the member only when it is `true`.
`printed_null_words` (groundgate 1.5.0, #963) is a boolean, default `false`. With `true`, a value
such as `None` passes step 3 when the cited text is exactly that word (§3.1, a printed null word).
Only a `string` field can have the member, also when the member is `false`, and also as a member of a
record. Set it only for a field that holds printed words, such as the headings of a table, because
an extractor often writes `None` for a value that is not there. After defaults, a field has the member
only when it is `true`.
`units` extends and overrides the built-in table (§4.3). Each unit is an object with only
`prefix` and `suffix`, each a list of non-blank strings (spec 0.11, #423); an absent list is
empty.
`packs` names each vocabulary pack and kind pack that the packet reads besides the base pack
(§4.8, §4.9), by `id` and `version`. The schema does not have to name a vocabulary pack that a
named kind pack needs. An entry can also give `sha256`: then the given pack must have that digest. This
pin is optional. The schema never names the base pack, because it always applies. The schema
names a built-in pack such as `finance` (§4.8) the same way, but the packet never gives it: the
implementation holds it. The packet is
invalid when an entry has other keys, an entry names the base pack, two entries name one id
differently, a named pack is not given or built in, a named built-in pack has a version that is
not built in, a given pack is neither named nor needed, or a pin differs. The pack
table of §4.3 and the word lists of §4 are then the union of §4.8, and `units` still extends
and overrides that table.
`template` (spec 0.10, #335) takes a field template of a kind pack (§4.9). It is
`<pack id>/<field name>`, and the schema must name that kind pack in `packs`. The template fills
each of its members that the field does not give, before the defaults. A member that the field
gives wins, also `aliases`: the template does not add to the field's aliases. The packet is
invalid (L10) when `template` is not a string with a `/`, its pack is not a kind pack that the
schema names, the pack has no template of that name, or the field and the template both give a
`type` or both give a `unit` and the two differ. Null is a unit here, so a field with `"unit":
null` and a template in USD is invalid.
`schema_sha256` is the digest of kind `schema` over the schema object **after** templates and
defaults are filled in. Each field that takes a template keeps its `template` member. With packs,
the schema object holds `packs` as `{"id", "version", "sha256"}`, sorted by `id`, with the digest
of each given pack, also of each pack that a kind pack needs. So a changed pack changes
`schema_sha256`. With no pack, the schema object holds no `packs`.

`relations` (spec 0.10, #321) is a list of relations between fields, which step 13 checks (§3.4).
A relation is an object with only these members:

- `id`: a non-blank string. No two relations have the same `id`.
- `total`: the name of a field in the schema.
- `parts`: a non-empty list of objects with only `field`, the name of a field in the schema, and
  `factor`. `factor` is a decimal string or an integer that reads as a number (§4.1), as a bound
  is, and it is not zero. The default is `"1"`. A factor of `"-1"` subtracts the part. A factor
  such as `"0.001"` changes the unit of the part, for example from mg to g. A factor has at most
  1,000,000 digits before the decimal point (spec 0.12, #582).
- `tolerance`: a decimal string or an integer that reads as a number, not negative, in the unit of
  the total. The default is `"0"`. A tolerance has at most 1,000,000 digits before the decimal
  point (spec 0.12, #582).

The packet is also invalid when `relations` is not a list, a relation breaks the rules above, or:

- a field of the relation has the type `string` or `date`, or `multiple` true, or is a member
  field (§4.12);
- the total is also a part, or two parts name the same field;
- the field of a part has a `unit` other than the unit of the total's field, and the part gives no
  `factor`. Null counts as a unit here, so a part without a unit under a total in USD needs a
  factor;
- some fields of the relation have `keys`, and others do not.

After defaults, each part has its `factor` and each relation its `tolerance`. A schema with no
relations, or with an empty list, has no `relations` member after defaults, so its digest does not
change.

The packet is invalid when the schema is not an object with a `fields` object, has keys other
than `fields`, `units`, `relations`, `checks` and `packs`, or a field has a field name that breaks the
rule above, is not an object, has other keys, has a `type` or `comparator` not listed above, a
`unit` that is not a string or null, a bound that is not a decimal string or an integer that
reads as a number (§4.1, so `"1,000"` is accepted), or a `required` or `multiple` that is not a
boolean. A `date` field has its own rules for `formats`, the bounds, `unit` and `comparator`
(§4.11).

### 2.4 Policy

```json
{"min_confidence": null, "min_read_confidence": 1, "unit_window": 24, "reanchor": true,
 "judge": null,
 "sources": {"external": {"allow": [], "other": "review"}, "knowledge": "review"},
 "proposers": {}}
```

`sources` says what happens to a candidate that only evidence from outside the pinned texts
supports (§3.2). groundgate cannot check such evidence, so the app decides:

- `external.allow` is a list of non-blank strings. An external item whose URL matches an entry is
  admitted. `"*"` matches every URL. `"document-domain"` matches a URL whose host equals the host
  of the document source, and nothing when the packet has no document source. Any other entry
  matches a URL that starts with it, so write the entry with its final `/`.
- `external.other` is `review` or `reject`: what happens to an external item that matches no entry.
- `knowledge` is `admit`, `review` or `reject`.

The **host** of a URL is the text after its first `://` up to the first `/`, `\`, `?` or `#`, after the
last `@`, without a `:` and port, lower-cased. A host that starts with `[` (an IPv6 literal)
ends at its `]` and keeps its colons. A URL without `://` has no host, and a document source
without `://` has no host either, so `"document-domain"` then matches nothing.

`proposers` maps a proposer id (a non-blank string) to `admit` or `corroborate` (spec 0.12,
#509). The default is `{}`. A proposer that the map does not name, and a candidate with no
`proposer`, is `admit`. A `corroborate` proposer needs another proposer that agrees with it
(§3.3). Use it for a proposer whose error rate is not measured, such as the structure reader.

`proposer` is a claim of the party that writes the candidates. The core does not authenticate it,
and the core cannot tell who wrote a candidate. So `corroborate` gives no protection against a
party that can write candidates: that party can omit `proposer`, or add a candidate with another
`proposer`. Each candidate must still pass the checks. A caller that takes candidates from another
party must set `proposer` itself. The runner in `src/groundgate/extract/runner.py` (not part of
this specification) rejects a model reply that has a `proposer`, so a model cannot set one there.

`extra_checks` (groundgate 1.3.0, #911, #912) is an optional list of the names of extra checks (§3.3).
An extra check only adds a flag: it never admits or rejects a candidate, and it never changes the
evidence. Two exceptions apply: `heading_unit_between` makes a unit item fail at one unit place
(§4.6), so the candidate gets `UNIT_CITATION_INVALID`, and `rejected_member` adds a code to a record
line (§4.12). This release knows four names, `doubt_beside_value` (#911), `heading_unit_between`
(groundgate 1.4.0, #935), `rejected_member` (groundgate 1.4.0, #906) and `signed_currency`. An
unknown name, a name that occurs two times and a value that is not a list make the packet invalid.
An empty list is the same as no list. The policy object after defaults has the member only when the list has a name, with its names
in code point order. So the digest and the receipt of a policy without extra checks do not change.

`unicode` (groundgate 1.5.0, #953) is optional, and its only value is the string `"13.0"`. The rules
of this document read Unicode properties: the general category, the lowercase mapping and NFC. Each
Unicode version adds characters, so an implementation with a later version can read one packet
in another way. With `unicode`, the gate refuses each character that Unicode 13.0 does not settle,
so each implementation with Unicode 13.0 or a later version gives the same receipt. A character
is **settled** when Unicode 13.0 assigns it (its general category there is not Cn) and it is not
U+10FC, U+1734, U+AB69 or U+1171E. A later version changed these four: the Lowercase property of
U+10FC and U+AB69, which the sentence rule of §4.2 reads, and the general category of U+1734 and
U+1171E, which the lowercase mapping of a `Σ` before them reads. Each property of a settled character
is its property in Unicode 13.0.

- The packet is invalid when a character that is not settled is in the document, the document
  source, a reference, a judgment, the schema, a pack that the packet gives, or the policy. This
  also applies to the schema, the packs and the policy of a profile (§4.10).
- A candidate is malformed (§3, step 1) when such a character is in one of its strings, also in the
  name of a member or in an evidence item. The decision list `packs` (§5) then does not read the
  strings of that candidate. The other candidates keep their decisions.
- The document id, the pin, the places and the completeness are not checked. No rule reads the
  properties of their characters.

Without `unicode`, no character is refused, and the Unicode version of the implementation applies. Each
other value, also null, makes the packet invalid. The policy object after defaults has the member only
when the policy gives it, so the digest and the receipt of each other policy do not change.

`min_confidence` is null or a number in [0, 1], `unit_window` a non-negative integer, and
`reanchor` a boolean. Defaults fill in each member of the policy and of `sources` that is absent;
other keys or values make the packet invalid.

`min_read_confidence` is a number in [0, 1], default `1` (spec 0.12, #535). A doubt span (§2.1)
counts when its `confidence` is below it. With the default, each doubt span counts, so all
evidence on a word that a reader doubts goes to review (`READ_DOUBT`, §3.3). An app that sets a
lower limit owns that choice: groundgate has not measured one.

`judge` is null or names the one judge whose recorded judgments (§2.6) the decision reads, with
its thresholds:

```json
{"id": "jev", "digest": "jev-1.13.0",
 "clear": {"KEY_NOT_AT_VALUE": 0.9}, "doubt": {"field_match": 0.2}}
```

`id` and `digest` are non-blank strings. `digest` names one model version: the digest of the
weights, or the version that a hosted model reports. `clear` and `doubt` are optional and default to `{}`;
`clear` can hold only `KEY_NOT_AT_VALUE`, and `doubt` only `field_match`, each a number in [0, 1]
when present (null is invalid). Other keys
are invalid. With `judge` null, or with no threshold for a question, the decision is the same as
without judgments.

`policy_sha256` is the digest of kind `policy` over the policy object after defaults.

### 2.5 Candidate

```json
{"id": "c1", "field": "max_daily_dose", "value": "2000", "unit": "mg",
 "evidence": {"start": 120, "end": 128, "text": "2,000 mg"},
 "search_region": {"start": 0, "end": 1000}, "confidence": 0.93}
```

| Key | Required | Meaning |
|---|---|---|
| `field` | yes | Schema field name. |
| `value` | yes | A string, or a JSON integer. JSON numbers with a fraction are not allowed (use a decimal string). |
| `unit` | no | Unit code the extractor claims. |
| `key` | no | For a keyed field, the key the value belongs to. Ignored on a field without `keys`. |
| `evidence` | no | The evidence items the extractor gives, as a list. One item object counts as a list that holds it. |
| `search_region` | no | Span of the document within which quotes are found and re-anchoring may look (§3.1, §4.6). Default: the whole document. |
| `confidence` | no | Number in [0, 1]. |
| `proposer` | no | A non-blank string that names who proposed the candidate, for example a model or `structure` (spec 0.12, #509). The decision records it. |
| `id` | no | Caller's identifier, echoed in the decision as `candidate_id` when it is a string or an integer. For each other type, `candidate_id` is null (§5). |

Other keys are allowed and ignored by the checks (for example a model's own score); they are covered
by `candidate_sha256`, the digest of kind `candidate` over the candidate object as given.

A **JSON integer** is a JSON number with no fraction and no exponent in its text. So `1` is an
integer, and `1.0`, `1e0` and `-0.0` are not integers, although their values are whole. This applies
to `value`, to `id` and to each `start` and `end`. An implementation must read the difference from
the text of the packet. A language with one number type, such as JavaScript, loses it when it parses
the packet. Canonical JSON loses it too (§6, #954).

An **evidence item** is one piece of support for the value. Its `source` says where it comes from:

| `source` | Who supplies the text | Members | Trust |
|---|---|---|---|
| `document` (default) | the app | `role`, `start` and `end`, `text` | checked |
| `reference` | the app | `ref`, `role`, `start` and `end`, `text` | checked |
| `external` | the extractor | `url`, `retrieved`, `text` | quoted |
| `knowledge` | the extractor | `text` | stated |

- `role` is one of `value` (default), `sign`, `scale`, `unit`, `key`, `field`, `column` and
  `marker` (§4.6). The roles `column` and `marker` are new in spec 0.12 (#540).
- `ref` is the `id` of a reference in the packet. The item's offsets are in that reference.
- `start` and `end` are a span (§2.2). Give both or neither. Without them, `text` is a **quote**,
  and groundgate finds it (§4.6).
- `text` is the text that the item quotes. For `knowledge`, it is the extractor's statement, for
  example "The phase-out starts at $165,000 for married filing jointly (IRC §221)".
- `url` is the external page, and `retrieved` the date that the extractor read it, each a
  non-blank string.

```json
{"id": "c7", "field": "operating_income", "key": "2024", "value": "-105198000", "unit": "USD",
 "evidence": [{"text": "(105,198\n)"},
              {"role": "scale", "text": "(in thousands"},
              {"role": "unit", "text": "$"},
              {"role": "field", "text": "Loss from operations"},
              {"role": "key", "text": "2024"}]}
```

The **value item** is the document or reference item with role `value`. The other document and
reference items are **role items**. External and knowledge items are **outside items**.

`candidate.schema.json` in the package (`candidate_schema()` in the reference implementation) is
a JSON Schema for one candidate. Step 1 is the definition: the schema does not check that a `ref`
names a reference in the packet, that two document or reference items other than field items have
different roles, that a candidate cites at most 8 field items, or that an integer has no fraction
(`2.0`).

### 2.6 Judgments

A packet may carry a list of **recorded judgments**: answers that a judge (a model, or a person)
gave about one candidate before the decision. groundgate never calls a judge.

```json
{"candidate_id": "c1", "question": "key", "judge": {"id": "jev", "digest": "jev-1.13.0"},
 "answer": "heart failure", "p": 0.97}
```

| Key | Meaning |
|---|---|
| `candidate_id` | The `id` of exactly one candidate in the packet. |
| `question` | `key`: which of the field's keys the value belongs to. `field_match`: whether the text states the value as the field. |
| `judge` | `id` and `digest`, non-blank strings. |
| `answer` | `key` only: the chosen key as a string, or null for none of the keys. |
| `p` | For `key`, the probability of the answer. For `field_match`, the probability that the text states the value as the field. A number in [0, 1]. |

The packet is **invalid** when a judgment is malformed, names an id that no candidate or more than
one candidate has, or repeats a question for one candidate.

A judgment **applies** when its `judge` equals `policy.judge`'s `id` and `digest`, the policy has
a threshold for its question, and its candidate passed (§3.3). Other judgments change nothing.

## 3. Decision procedure

Checks run in this order. The first failing check **rejects** the candidate with its code and no
later check runs. `value` means the candidate's value parsed per its field type.

| Step | Code | Rejects when |
|---:|---|---|
| 1 | `CANDIDATE_INVALID` | The candidate is malformed (below). |
| 2 | `FIELD_UNKNOWN` | `field` is not in the schema. |
| 3 | `NULL_STRING_LITERAL` | `value`, trimmed and lower-cased, is `null`, `none`, `nil` or `n/a`. Not on a field with `printed_null_words` `true` when the candidate has a value item: the check for a printed null word (§3.1) then takes the place of this step. |
| 4 | `TYPE_INVALID` | `value` does not parse as the field type (§4.1). For a `string` field: `value` is not a string, or is blank after whitespace normalisation (§4.4). For a `date` field: `value` is not a date in the normal form (§4.11). |
| 5 | `RANGE_INVALID` | `value` is below `minimum` or above `maximum`. Not on a `date` field. |
| 5 | `DATE_OUT_OF_RANGE` | On a `date` field, `value` is before `minimum` or after `maximum` (§4.11). |
| 5 | `OPTION_INVALID` | The field has `options` (§2.3), and `value` after whitespace normalisation (§4.4) is not equal to an option after whitespace normalisation. Letter case counts. |
| 6 | `UNIT_INVALID` | The candidate's `unit` differs from the field's `unit` (both absent is a match). |
| 7 | `KEY_INVALID` | The field has `keys`, and the candidate's `key` is absent or not exactly one of them. |
| 7 | `RECORD_INVALID` | The field is a member field (§4.12), and the candidate's `record` is absent, not a string, or blank. |
| 8 | `NO_EVIDENCE` | The candidate has no value item and no outside item. |

Step 1 rejects when the candidate is not an object, `field` is not a string, `value` is missing or
not a string/integer, `unit`, `key` or `proposer` is not a string, `proposer` is blank (§4.4), `confidence` is not a number in [0, 1],
`search_region` is present but not an object with integer `start` and `end`, or `evidence` is
present but not an object or a list of objects. With the policy member `unicode` (§2.4), it also
rejects a candidate with a character that is not settled. It also rejects when an evidence item:

- has a `source` other than the four kinds, or a `role` other than the eight;
- is an outside item with a `role`, `start` or `end`, or a document or reference item with a `url`
  or `retrieved`;
- has a `ref` on an item that is not from a reference, or a reference item has no `ref` or a `ref`
  that names no reference in the packet;
- has only one of `start` and `end`, or one that is not an integer;
- has a `text` that is not a string, or has neither offsets nor a non-blank `text`;
- is external and lacks a non-blank `url`, `retrieved` or `text`, or is knowledge and lacks a
  non-blank `text`;
- has the same role as another document or reference item of the candidate, and that role is not
  `field`. A candidate can cite several field items, such as a row label and a column header
  (#300), but not more than 8. A ninth field item makes the candidate invalid, so that the work
  of one candidate stays bounded.

A member of the candidate itself whose value is null counts as absent. Inside an evidence item, a
null member is invalid.

After step 8, a candidate with a value item takes the **checked path**. A candidate with no value
item takes the **outside path**. On the checked path, outside items change nothing, and the receipt
does not list them.

### 3.1 The checked path

The value item's **text** is the document, or its reference. The checks read that text.

| Step | Code | Rejects when |
|---:|---|---|
| 9 | `SPAN_INVALID` | The value item's span, or `search_region`, is not a valid span (§2.2). |
| 9a | `SOURCE_NOT_READ` | The value item is a quote of the document, it does not occur in the text (§4.6), and the completeness of the packet has the status `partial` or `no_text` (§4.16). |
| 9a | `QUOTE_NOT_FOUND` | The value item is a quote, it does not occur in the text (§4.6), and `SOURCE_NOT_READ` does not apply. |
| 10 | `VALUE_NOT_IN_EVIDENCE` | No number token (§4.1) in the span equals `value` by one of its derived values (§4.6), and no part is missing (below), and the sign is not dropped (below). For `string` fields: the whitespace-normalised value is not a substring of the whitespace-normalised span text. For `date` fields: no date mention in the span gives `value` in any format of §4.11. |
| 10 | `DATE_FORMAT_UNDECLARED` | On a `date` field, no date mention in the span gives `value` in a format of the field, and a mention gives `value` in another format of §4.11. |
| 11 | `UNIT_NOT_IN_EVIDENCE` | The field has a unit, and no matching number token in the span has that unit at its location (§4.3). |

A candidate of a `passage` field takes the checks of §4.17 in place of steps 9a, 10 and 11:
`PASSAGE_NOT_AT_HEADING`, `PASSAGE_LABEL_MISMATCH`, `PASSAGE_CUT_SHORT` and `PASSAGE_OVERRUN`.

`search_region` limits the search for a quote and for re-anchoring in the document. It does not
apply to a reference.

**A part is missing** when no item supports a part that the value needs. Step 10 then does not
reject. The candidate continues at the first number token in the span for which one of these
holds, and the decision lists the part in `missing`:

- `sign`: the candidate has no sign item, and `value` equals the negative of a value of the token
  that step 10 tried.
- `scale`: the candidate has no scale item, the token has no scaled value, and `value` equals the
  token's value, with any sign applied, times 10^3, 10^5, 10^6, 10^7, 10^9 or 10^12.
- `sign` and `scale`: neither item is there, and `value` equals the negative of the token's value
  times one of those powers of ten.
- `scale`, from a heading: the candidate has no scale item, the token has no scaled value, the
  field's unit is not `%`, a heading scale reaches the token (§4.1), and the value matches the
  token without a scale. This is added to the parts above.

At a token, the sign alone is tried first, then the scale alone, then both.

**A dropped sign.** On a field whose unit is a currency unit (§4.3), the sign is **dropped**
when the candidate has no sign item, `value` is positive, no number token in the span equals
`value` by a derived value and no part is missing, and `value` equals the absolute value of a
derived value of a token whose value is negative by its leading `-` or `−`. Step 10 then does
not reject. The candidate continues at the first such token, and gets the flag
`SIGN_DROPPED`. If a heading scale reaches that token, `scale` is missing, as above. A sign item never makes a sign dropped (spec 0.12, #569).

Step 11 does not reject at a matching token where **no unit form is next to the token**: no
prefix of a unit in the table (§4.3) ends at the token's start (whitespace between them allowed),
and no suffix of one starts within `policy.unit_window` code points after the token without
crossing a sentence end. A per-unit counts as a form here, so "75 mg/m2" still rejects a value in
mg. With a unit item, the item then supplies the unit, and it is checked at the value (§4.6).
Without one, the decision lists `unit` in `missing`, unless the field check passes (§4.6) and
a form of the field's unit is at a unit place of the value, as a unit item there would
be: then the unit is not missing (#249). A heading unit (§4.3) makes the unit present only
through a unit item that holds it. A missing part adds the flag `PART_MISSING`, so the
outcome is at best `needs_verification`. At a token with a heading conflict (§4.3), no unit
form, unit place or unit item makes the unit present (spec 0.10, #365).

**Re-anchoring (steps 10–11).** When steps 10 and 11 do not pass at the cited span without a
missing part, `policy.reanchor` is true, and the value item has offsets and a non-blank `text`, the implementation finds every occurrence of `text` inside
`search_region`, or in the whole reference (whitespace runs in the quote match any whitespace run
in the text). If **exactly one** occurrence other than the cited span passes steps 10 and 11
without a missing part, that occurrence becomes the evidence, the decision records code
`EVIDENCE_REANCHORED`, and checking continues. Otherwise steps 10 and 11 run at the cited span,
where a part can be missing. So a cited span that passes only with a missing part still moves to
the one other occurrence that passes without one. At the cited span, a unit form at a unit place
can make the unit present (step 11); at another occurrence it does not, as in the choice of a
quote occurrence (§4.6, #249).

**A printed null word (groundgate 1.5.0, #963).** This check applies when the field has
`printed_null_words` `true` (§2.3), the value is one of the words of step 3, and the candidate has a
value item. It runs after step 11, on the evidence span. The value passes when both are true:

- the text of the span is equal to the value, both after whitespace normalisation (§4.4), and letter
  case counts;
- no letter or digit is directly before or directly after the word in the text.

Else the candidate is rejected with `NULL_STRING_LITERAL`. So `None` passes on a cell that prints
`None`. It does not pass on a span that holds more words, or on a part of `Nonetheless`. The gate
reads only the printed word. It does not know if the word means that a value is absent.

The value is at its supporting number token. For a `date` field, it is at its date mention
(§4.11). For a `string` field, it is at the first occurrence
of the value in the evidence span, where a whitespace run in the value matches any whitespace run
in the text (#140). The role items are then checked at the value (§4.6).

### 3.2 The outside path

On the outside path, the candidate's support is its outside items. groundgate cannot check them,
and `policy.sources` decides (§2.4).

1. An external item **holds the value** when its `text`, read as a text of its own with the whole
   text as the span, passes steps 10 and 11 without a missing part. These steps read the text as
   if no heading unit reaches a token (§4.3). A knowledge item always holds the value.
2. When no item holds the value, the candidate is rejected with `VALUE_NOT_IN_EVIDENCE`.
3. Each item that holds the value gets an **action**. An external item gets `admit` when its URL
   matches an entry of `external.allow`, and `external.other` when not. A knowledge item gets
   `knowledge`.
4. The **deciding item** is the first item, in list order, with the best action: `admit`, then
   `review`, then `reject`, and an external item before a knowledge item at the same action.
5. With `reject`, the candidate is rejected with `SOURCE_REJECTED`. With `review`, the decision
   gets the flag `EVIDENCE_QUOTED` for an external deciding item, or `EVIDENCE_STATED` for a
   knowledge item. With `admit`, it records `ADMITTED_BY_POLICY`.

**Heading conflict (spec 0.11, #367).** The deciding item can be external, and the first token at
which its text holds the value can have a heading conflict in that text (§4.3). Then the decision
lists `unit` in `missing` and gets `PART_MISSING`. The action does not change. So `admit` gives
`needs_verification` with `ADMITTED_BY_POLICY`, and `reject` still gives `SOURCE_REJECTED`. The
deciding item is chosen as if no heading unit reaches a token. groundgate does not read the text
of a knowledge item, so a knowledge item has no heading conflict.

When the deciding item is external, the flags `QUALIFIED_VALUE`, `SCALE_WORD`,
`DATE_AMBIGUOUS` and `KEY_NOT_AT_VALUE` read its text as the text. When it is knowledge, they do not apply.
`NON_VERBATIM_EVIDENCE`, `VALUE_DERIVED` and the role flags do not apply on the outside path.

### 3.3 Flags

A candidate that passes every step is then **flagged**. Each flag adds its code; any flag makes the
outcome `needs_verification`, no flag makes it `admitted`. A candidate **passed** when it was not
rejected by steps 1–11 or on the outside path.

| Code | Flags when |
|---|---|
| `NON_VERBATIM_EVIDENCE` | The value item has offsets and a `text` that differs from the span's text after whitespace normalisation and joining of line-break hyphenation (§4.4). |
| `QUALIFIED_VALUE` | A qualifier (§4.2) applies to the value in the text and its comparator differs from the field's `comparator`. Not on a `string` field. |
| `SCALE_WORD` | A scale word or a scale suffix (§4.1) follows the value, and the candidate's `value` is the number as written, not its scaled value. Not on a `string` field. |
| `DATE_AMBIGUOUS` | On a `date` field, the value is at an ambiguous date mention (§4.11): two formats of the field read the mention as two different dates, as `03/04/2025` with `D/M/YYYY` and `M/D/YYYY` (#612). |
| `PART_MISSING` | The decision lists a part in `missing` (§3.1). |
| `SIGN_DROPPED` | The sign is dropped (§3.1): a positive value on a field with a currency unit matches a token printed with a minus sign. A dropped sign adds no `sign` to `missing` (spec 0.12, #569). Also with the extra check `signed_currency` (below). |
| `SIGN_CITATION_INVALID` | The sign item fails its check (§4.6). |
| `SCALE_CITATION_INVALID` | The scale item fails its check. |
| `UNIT_CITATION_INVALID` | The unit item fails its check. |
| `FIELD_CITATION_INVALID` | The field has `aliases`, the candidate has field items, and none of them passes its check (§4.6). |
| `KEY_NOT_AT_VALUE` | The field has `keys`, and the candidate's `key` is not a key at the value (§4.5), and a passing key item does not put it there. |
| `KEY_CITATION_INVALID` | The key item fails its check. |
| `COLUMN_NOT_AT_VALUE` | The field has `columns`, no column item passes, and no passing field item holds a mention of a column word of the field (§4.6, spec 0.12). Also on a candidate with no field item and no column item. |
| `MARKER_OTHER_FIELD` | The field has `markers`, a competing word of the field is next to the token, and no marker word of the field is next to it (§4.6, spec 0.12). Also on a candidate with no marker item. |
| `READ_DOUBT` | The value item, or a role item that passes its check, is in the document and shares at least one byte with a doubt span (§2.1) whose `confidence` is below `policy.min_read_confidence`. The value item counts with its evidence span (§5): the found occurrence of a quote, or the re-anchored span. A role item counts with its span in `parts` (§5). A recorded judgment never removes this flag (spec 0.12, #535). |
| `PASSAGE_NOT_READ` | On a `passage` field, the reading is not complete, and a page that was not read can be in the section (§4.17, #672). A recorded judgment never removes this flag. |
| `EVIDENCE_QUOTED` | On the outside path, the deciding item is external, with the action `review`. |
| `EVIDENCE_STATED` | On the outside path, the deciding item is knowledge, with the action `review`. |
| `LOW_CONFIDENCE` | `policy.min_confidence` is set and `confidence` is below it. |
| `CONFLICTING_CANDIDATES` | Another candidate for the same non-`multiple` field, and on a keyed field the same `key`, also passed with a different canonical value. Set on every such candidate. |
| `NOT_CORROBORATED` | The candidate's proposer is `corroborate` in `policy.proposers`, and no candidate of another proposer agrees with it (below) (spec 0.12, #509). |
| `OTHER_SPAN` | The field is not `multiple`, and a candidate of another proposer, for the same `key` on a keyed field, passed with the same canonical value and an evidence span that does not overlap (below). At least one of the two proposers is `corroborate`. Set on both (spec 0.12, #509). |
| `RELATION_FAILED` | A relation that names the candidate's field fails at the candidate's key (step 13, §3.4). |
| `MODEL_DOUBT` | An applying judgment doubts the value (step 12). |
| `RECORD_NOT_ADMITTED` | The candidate is of a member field, and its record is not admitted (steps 14 and 15, §4.12). |

**The extra check `signed_currency` (groundgate 1.3.0, #912).** The policy must name it in
`extra_checks` (§2.4). On a field with a currency unit (§4.3), a candidate with a positive `value`
on the checked path gets `SIGN_DROPPED` when the token that supports the value is printed as a
negative amount in one of these ways:

1. **A minus before the currency.** A currency form of the field's unit (§4.3) ends before the
   token, with only whitespace between them, and a `-` or `−` (U+2212) stands directly before the
   form. No letter or number stands directly before the minus. So `-$95`, `−$95`, `-US$95` and
   `-USD 95` count. `- $95`, with a space after the dash, and `$85-$95` do not count.
2. **A cell with only brackets.** The token is in a slot (§4.6) of a line that holds a tab. The
   slot holds only a `(` before the token and a `)` after it, whitespace, and the scale word or the
   scale suffix of the token (§4.1). It can also hold one currency form of the field's unit before
   and one after each bracket. So a cell with only `($95)`, `$(95)` or `(95)` counts. `($95)` in a
   sentence does not count, because such brackets are often only punctuation.

The check also applies to a candidate with a sign item, because a positive value does not agree
with that sign. It reads the token that steps 10 and 11 chose and changes no other member of the
decision. Without the check, a positive value at such a token can be admitted.

**The extra check `doubt_beside_value` (groundgate 1.3.0, #911).** The policy must name it in
`extra_checks` (§2.4). The gate also reads texts that no item cites, for example the word "million"
after a cited `$5`. With this check, a candidate also gets `READ_DOUBT` when a doubt span that
counts for that flag shares at least one byte with one of these texts. The value item must be in
the document.

1. **The brackets**, when the value is negative and the token is not: the `(` and the `)` around
   the token (§4.6). A minus sign is part of the token, so the value item always cites it.
2. **The scale**: the scale word or the scale suffix of the token (§4.1).
3. **The unit form** next to the token (§4.3): the longest prefix form of the field's unit there,
   else the suffix form. When the unit is present only through a unit place (§4.6) and no unit item
   passes: each form of the field's unit at a unit place of the value.
4. **The qualifier** that gives the `comparator` of the field (§4.2), with the negation that inverts
   it. For `range`: the word `between` or the text between the two numbers of the range, each one
   that makes the range.
5. **The key**: each mention of the candidate's key that puts the key at the value (§4.5).

A doubt on another word flags nothing: the gate does not read it. The check changes no other
member of the decision.

**Agreement (spec 0.12, #509).** Two candidates have **another proposer** when their
`proposer` values differ. A candidate with no `proposer` counts as one more proposer, with no
name. A candidate **agrees** with another when both passed on the checked path, have another
proposer, the same field, the same `key` on a keyed field and the same canonical value, and
their evidence spans (§5) are in the same text (the document, or the same reference) and share
at least one byte. Two `corroborate` proposers can agree with each other. A candidate of the
same proposer never agrees, so a reader cannot confirm itself. A recorded judgment never removes
`NOT_CORROBORATED` or `OTHER_SPAN`. Neither flag applies on the outside path, because an outside
item has no span. With `proposers` empty, neither flag applies.

`EVIDENCE_REANCHORED`, `VALUE_DERIVED`, `KEY_CITED`, `ADMITTED_BY_POLICY` and `MODEL_CLEARED` are
informational: they never change the outcome. `VALUE_DERIVED` says that the value is a derived
value (§4.6), not the number as written or its scaled value. A passing role item never removes a
flag other than `KEY_NOT_AT_VALUE`, so it never admits a candidate that another check flags.

When the field has `keys`, the decision lists `key` in `missing` when it gets `KEY_NOT_AT_VALUE`
and the candidate has no key item. This adds no `PART_MISSING`, because `KEY_NOT_AT_VALUE` is
already a flag.

**Recorded judgments (step 12).** After the flags, each applying judgment (§2.6) acts on its
candidate. A judgment never overturns a rejection, and never admits a candidate that has another
flag.

- `key`, on a candidate flagged `KEY_NOT_AT_VALUE`, with `p` at or above
  `clear.KEY_NOT_AT_VALUE`: when `answer` is the candidate's `key`, the flag is removed and the
  decision records `MODEL_CLEARED`; otherwise the decision gets `MODEL_DOUBT` and the flag stays.
  On a candidate whose key item removed that flag (`KEY_CITED`, §4.6), a `key` judgment at that
  probability with another `answer` adds `MODEL_DOUBT`. Any other `key` judgment changes nothing,
  and the receipt still lists it.
- `field_match`, with `p` below `doubt.field_match`: the decision gets `MODEL_DOUBT`.

The outcome then follows the flags that are left, as above. When `MODEL_CLEARED` removes
`KEY_NOT_AT_VALUE`, `key` stays in `missing`. Step 13 (§3.4) runs after this step and can add
`RELATION_FAILED`. Steps 14 and 15 (§4.12, §4.13) run after step 13 and can add
`RECORD_NOT_ADMITTED`.

**Coverage.** For every `required` field with no candidate that is `admitted` or
`needs_verification`, the receipt lists `{"field": <name>, "code": "REQUIRED_FIELD_MISSING"}`.
Coverage is per field, not per key. For a `required` record field, the list has the entry when
the field has no record that is not rejected (§4.12). A member field is never in coverage.

### 3.4 Relations (step 13)

A relation (§2.3) says that the total equals the sum of its parts, each part times its factor. So
it checks a sum, a difference, a scale and a unit change across fields. Step 13 reads only the
values of the candidates that passed. It does not read the text again, and it never rejects.

Each relation is checked once for each **relation key**: null when its fields have no `keys`, and
otherwise each key that every field of the relation lists, compared as exact strings.

1. The relation **applies** at a relation key when each of its fields has at least one candidate
   that passed (§3.3) with that `key`, and the candidates of each field that passed with that key
   have one canonical value. On fields without `keys`, every candidate that passed counts. When
   the relation does not apply, it changes nothing. So a field with no value that passed, or with
   two values (`CONFLICTING_CANDIDATES`), stops the relation at that key.
2. Let T be the value of the total, and P and f the value and the factor of each part. The
   **difference** is T minus the sum of f × P over the parts.
3. The **allowance** is the relation's `tolerance`, plus half of the place of T, plus half of |f|
   times the place of P for each part. The place of a field's value is the smallest place of the
   candidates of that field that passed with the key (below).
4. The relation **holds** when the absolute value of the difference is at most the allowance.
   Otherwise it **fails**: each candidate that passed with the key, of each field of the
   relation, gets the flag `RELATION_FAILED`.

The arithmetic is exact, with no rounding. A field can be in several relations. A candidate gets
the flag once, when one or more of them fail.

**The digit limit (spec 0.12, #582).** When the difference or the allowance has more than
1,000,000 digits before the decimal point, the relation fails at that key. This is the same limit
as for a scaled value (§4.1, #580). Each candidate of the relation that passed with the key gets
`RELATION_FAILED`, and the receipt result has `difference` and `allowance` null. So a document
with a total of 1,000,001 nines and a part of 1 gives a decision, not an error, and its values go
to review.

The **place** of a candidate's value is one unit of its last written digit. On the checked path,
it is the place of the supporting number token (§3.1): 1 for a token with no `.`, or 10^-d for a
token with d digits after the `.`. When the token's value is not 0, this is multiplied by |value|
divided by |token value|, so a scale that the value takes from a scale word, a scale suffix, a
scale item or a missing scale (§3.1) also scales the place. On the outside path, the place is that
of the last digit of the canonical value. So "$1,250" with a scale item "(in thousands" and the
value 1250000 has the place 1000, "$1.25 billion" with the value 1250000000 has the place
10000000, and a knowledge item with the value 3.3 has the place 0.1. A total and its parts that a
document rounds to thousands can then differ by up to 500 for each value, and the relation still
holds.

A relation that holds admits nothing: it removes no flag and adds no code. A relation that fails
does not show which value is wrong, so all of its values go to review.

## 4. Text rules

**Case (spec 0.10, #356).** A rule of this section that matches case-insensitively compares the
word and the text letter by letter, by the **fold** of each letter. The fold of `ſ` (U+017F) is
`s`. The fold of `ı` (U+0131) and of `İ` (U+0130) is `i`. The fold of the Kelvin sign `K`
(U+212A) is `k`. The fold of each other letter is its Unicode lowercase mapping with no locale,
when that mapping is one code point. Otherwise the fold is the letter itself. Two letters match
when they have the same fold. So `THOUSAND`, `thouſand`, `bİllion` and `mıllıon` are scale words,
and "(ın thousands)" is a heading scale. `µ` (U+00B5) and `μ` (U+03BC) have different folds, and
so do `ς` (U+03C2) and `σ` (U+03C3). A character with no case matches only itself, or as the rule
says, as a whitespace run or a dash does. A match covers as many code points in the text as in
the word.

The rule applies to these words:

- the scale words, their final `s`, and the `in` of a heading scale (§4.1)
- the abbreviations, the qualifiers, the negations, the range connectors, `between` and `and`,
  and each word of a change phrase, `from` included (§4.2)
- the per-units, and the `in`, the scale word, its final `s`, the `of` and the names of a
  currency statement (§4.3)
- keys and aliases (§4.5, §4.6)
- the loss words, the gain words and the negations of a sign item (§4.6)
- the `in`, the `of` and the `per` of a scale form (§4.6, spec 0.11, #423)

A form whose cases are listed matches only as listed: the scale suffixes and the currency scales
(§4.1), and the codes of a currency statement (§4.3). The prefixes and suffixes of the unit table
(§4.3) match exactly.

### 4.1 Numbers

In the rules that make a value, a digit, and `\d`, is an ASCII digit, `0` to `9`. Other digits,
such as the Devanagari `२`, are not digits there, so `२०००` is not a number token and a candidate
value written in them is invalid. They wait for a locale input (#60). In the rules that only stop
a reading or add a flag (the per-unit check of §4.3, the range checks of §4.2 and the join before
a code in §4.2), `\d` is any Unicode decimal digit (general category Nd), so a number in other
digits can block a value but never make one. A **letter or number** is a character of Unicode
general category L or N.

A **number token** is a maximal match of `[-−]?\d[\d,]*(\.\d+)?` that is not preceded by a letter
or number, `.` or `,`, with one trailing `,` dropped. The match is no token when a number
character (general category N) other than `0` to `9` follows it, directly or after one `.` or `,`,
so ASCII digits next to other digits, as in `2,०००`, are no token. A leading `-`
or `−` (U+2212) counts only when it is not preceded by a letter or number. The token has a value when its digits are either
ungrouped (`\d+`), grouped in threes after the first group (`\d{1,3}(,\d{3})+`), or grouped the
Indian way, the last three digits and then pairs (`\d{1,2}(,\d{2})*,\d{3}`, so `2,00,000` is
200000 and `1,00,00,000` is 10000000); otherwise it has **no** value (`252,0000` never equals
252000 or 2520000, and `1,23,456,789` mixes the two groupings). The value is the digits without
the commas, so a string valid under both groupings, such as `25,000`, has one value. A token must
fit wholly inside the span that reads it. This includes its leading minus sign. For example, a
span of `100` inside `-100` reads no number (spec 0.12, #621).
When a field, sign or key check scans for intervening numbers (§4.5, §4.6), a token whose
leading minus sign is immediately before the scan still counts as a number in the scan.
The `000` of a currency scale (below) is no token, so `£000` and `£'000` are never an
amount of zero (spec 0.10, #313).

**Space groups (spec 0.12, #427).** On a line that holds a tab, a number token can also group its
digits in threes with a **group space** between the groups: one space (U+0020), no-break space
(U+00A0), thin space (U+2009) or narrow no-break space (U+202F). Such a token is a maximal match
of `[-−]?\d{1,3}(G\d{3})+(\.\d+)?`, where `G` is one group space, with the conditions before it of
a number token. A digit, a group space followed by a digit, or a `,` or `.` followed by a digit
directly after the match makes it no space-grouped token. A digit and a group space directly
before the match also make it none, so a match never starts inside a longer one. A number
character other than 0 to 9 directly after the match, or after one `.` or `,`, also makes it
none, as for a number token. A match that starts with the `000` of a currency scale is none, so
in `£000 456 789` the `000` is no token. Its value is the digits without the group spaces, so
`36 428 426` is 36428426. The match is one token, and the shorter tokens inside it are not read. A tab ends a token, so two cells never join:
`3 087 950\t2 845 032` is two tokens. Two group spaces, or a group of other than 3 digits after
the first, end the match: `1  234` and `12 3456` are two tokens each. On a line with no tab, a
space ends a token as before, so "6 857 593" in a sentence or a plain-text table is three tokens.
A span that starts or ends inside a space-grouped token reads no part of it, so `428 426` inside
`36 428 426` has no value.

A number token with a value that is followed by a **scale word** also has a **scaled value**. The
scale words are `thousand`, `million`, `billion`, `trillion`, `lakh` and `crore`, matched as whole
words, case-insensitively, after at most 2 whitespace code points. The scaled value is the value
times 10^3, 10^6, 10^9, 10^12, 10^5 or 10^7: "$1.25 billion" is 1250000000 and "4 lakh" is
400000. Like a unit, the scale word is read from the document, so it counts even past the end of
the span. A scale word with no number before it ("millions of") has no value. Case-insensitive
here is the rule at the start of §4. It also applies to the final `s` of a heading scale, a scale
item and a currency statement. So `THOUSAND`, `thouſand` (with U+017F), `bİllion` (U+0130) and
`mıllıon` (U+0131) are scale words (spec 0.10, #350, #356).

**The digit limit (spec 0.12, #580).** A scaled value has at most 1,000,000 digits before the
decimal point. This applies to each scale: a scale word, a scale suffix, a heading scale, a
currency statement and a scale item (§4.6). If a scale gives a value with more digits, the token
has no scaled value for that scale. Its value as written and its other readings do not change. So
a token of 999,990 nines followed by `trillion` has its value as written and no scaled value, and
`admit` gives a decision, not an error.

A **currency sign** is `$`, `€`, `£` or `₹`, the signs that §4.2 also lists. A number token with a
value also has a scaled value when a currency sign stands directly before it and a **scale
suffix** stands directly after it: `k` or `K` (10^3), `m` or `M` (10^6), or `bn`, `Bn` or `BN`
(10^9), with no letter or number directly after the suffix (spec 0.10, #301). So `€70,471m` is
70471000000, `£32.7bn` is 32700000000 and `$250k` is 250000. Nothing can stand between the sign,
the number and the suffix. A bare `m` can be a unit (metres), so `70 m` and `5m`, with no
currency sign, have no scaled value. `£5 m`, with a space before the `m`, and `£ 9m`, with a space
after the sign, have no scaled value either: the rule is strict, and a candidate with the scaled
value of such a number misses its scale (§3.1). `£5mm` has no scaled value, because a letter
follows the `m`.

A **currency scale** is a currency sign directly followed by `k`, `K`, `m`, `M`, `bn`, `Bn`, `BN`,
`'000`, `’000` or `000` (10^3), with no letter or number directly after it, such as `£m`, `$bn`,
`£'000` or `£000` in a column header. After a bare `000`, a `,` or a `.` and then a digit also
stop the form. So `£000s`, `£0001`, `£000,000` and `£000.5` are no currency scale, and `£ 000`,
with a space after the sign, is none either (spec 0.10, #313).

A **code scale** is a code of the currency table (§4.3) in capitals, or `R`, directly followed by
`k`, `K`, `m`, `M`, `bn`, `Bn`, `BN`, `'000` or `’000`, with no letter or number directly before it
and none directly after it. Its **currency** is the code, and the currency of `R` is `ZAR`. So
`SEKm` is SEK and 10^6, `CHF'000` is CHF and 10^3, and `R’000` is ZAR and 10^3. `MSEK`, `SEKmn`
and `sekm` are no code scale. A code scale is read only in a scale item (§4.6). It is no currency
scale, no heading scale and no heading unit, so it never gives a token a scale that no candidate
cites (spec 0.12, #568).

A **heading scale** is `in`, whitespace and a scale word (also with a final `s`) on a line that
holds no tab, such as "(in thousands)". A currency scale on any line, with or without a tab, is
also a heading scale, such as the header row `\t£m\t£m` (spec 0.10). It reaches the lines after it
that hold a tab, not its own line: blank lines
may stand between the heading and the first of them, and the first line after that holds no tab
ends the table. So it reaches a token on such a line. A line with spaces between its cells, as
from a plain-text table, holds no tab, so no heading scale reaches it (#152).

Candidate values parse the same way after trimming, and must be a single token. A candidate value
never uses space groups, so `"36 428 426"` is `TYPE_INVALID` (spec 0.12, #427). `integer` fields
additionally require an integral value. The **canonical value** is the decimal without grouping,
exponent, trailing fractional zeros or a trailing `.`, with `-0` written `0`.

### 4.2 Qualifiers

A qualifier applies when it appears between the value and the nearest of: the previous number
token, the start of the sentence, or 40 code points before the value (qualifiers *before*); or
between the value and the nearest of the next number token, the end of the sentence, or 40 code
points after it (qualifiers *after*). Sentences end at `.` or `;` followed by whitespace (a line
break counts), at `•`, or at a blank line (two line breaks with only spaces, tabs or carriage
returns between them). For the qualifier window only, a `.` that ends a listed abbreviation, as a
whole word, does not end a sentence when the first character after the whitespace is a lowercase
letter, a digit, `$`, `€`, `£` or `₹`, and the whitespace holds no blank line. Two of them also
join before any other character, when the whitespace holds no blank line: `u.s.` always, and `no.`
or `nos.` when the next word holds a digit or starts with two uppercase letters A to Z. So for
qualifiers "up to Rs. 50,000", "from 6 p.m. to 8 p.m.", "in the U.S. Tax Court" and "Docket No.
DEA-1086" are one sentence each, and "No. The fee" and "2 lb. (Heart failure" are two each. A wider qualifier window can only add a flag. Key scope (§4.5)
and the unit search (§4.3) still end the sentence at every such dot, because there a join would let
a key or unit of one sentence reach a value in the next. The abbreviations, case-insensitive: a.m.,
p.m., approx., ca., cf., e.g., i.e., etc., vs., viz., no., nos., p., pp., para., fig., figs., vol.,
rs., u.s., u.k., dr., mr., mrs., ms., jr., sr., st., inc., co., corp., ltd., est., min., max., hr.,
hrs., mo., mos., yr., yrs., wk., wks., wt., oz., lb. and lbs. Matching is case-insensitive on whole
words, letter by letter by the rule at the start of §4, so `U.ſ.` is the abbreviation `u.s.`
(#350, #356).
`from` is deliberately absent: "from 7 to 8" is already a range through its connector, and
"up from $236,000" is not a qualifier.

| Comparator | Before the value | After the value |
|---|---|---|
| `approx` | approximately, approx, about, around, nearly, roughly, generally, ~, ≈ | |
| `gt` | more than, greater than, above, over, exceed, exceeds, exceeding, > | |
| `lt` | less than, fewer than, below, under, < | |
| `ge` | at least, minimum of, no less than, ≥ | or more, or greater, or older, or higher, or above |
| `le` | up to, maximum of, at most, no more than, ≤ | or less, or fewer, or younger, or lower, or below |
| `range` | between | the value is followed by `to`, `through`, `thru`, `-` or `–` and then another number token, or is preceded by such a connector and a number token; between a connector and the next number token stand optional whitespace and then at most 4 characters that are not whitespace, such as `$`, so "30 to $45" is a range and "30 to US $ 45" is not; `and` counts as a connector when `between` stands before the first number in the same sentence (§4.5) with only whitespace and at most six words between them, each word a run of letters and combining marks (general categories L and M) of any length that starts with a letter, and each `between` of the sentence is tried, or when `between`, optional whitespace and at most 4 characters that are not whitespace stand directly before the first number; so "between the ages of 18 and 65" and "between $18 and $65" are ranges, and "between the minimum and maximum permitted adult ages 18 and 65" (seven words) is not; one word of up to 12 characters with no digits (a unit or scale word) may stand between the first number and `to`, `through`, `thru` or `and`, so both ends of "30 mg to 45 mg" and "$1 million to $2 million" are a range; a `-` is not a connector when the whitespace before it holds a tab and a digit directly follows it, because it is the sign of the number in the next table cell, so with `\t` for a tab "-3415\t-2980" is not a range, and "10\t-\t20", "10\t- 20", "10 -20" and "$10\t-$20" are ranges (spec 0.12, #586) |

Where two qualifiers overlap in the text, only the longer one applies: "no more than" is `le`,
not also `gt`, and "no less than" is `ge`, not also `lt`.

A negation directly before a `gt`, `lt`, `ge` or `le` qualifier in the *before* column inverts
it: `gt` becomes `le`, `le` becomes `gt`, `lt` becomes `ge`, and `ge` becomes `lt`. The
negations are `not`, `cannot` and `can't` (with `'` or `’`), optionally followed by `be`, with
only whitespace between them and the qualifier, in the same sentence. The negation may lie
outside the 40-code-point window as long as the qualifier is inside it. So "must not be more
than $7,000" and "may not exceed $19,000" are `le`, and "cannot be less than $1,200" is `ge`.
In "not required if the balance is more than $600", the `not` is not directly before the
qualifier, so the value stays `gt`.

A change is not a range. When the first number of a range pair follows `from`, and a change word
stands before `from` in the same phrase, the second number is the new value and is not a range
end. The change word and `from` are in the same phrase when one of these is true:

- only whitespace stands between them, as in "increased from";
- at most six words stand between them, separated only by whitespace, and the first of them is
  a determiner, or `in`, `of` or `to` followed by a determiner, as in "reducing the annual fee
  from" or "an increase in the late fee from". The determiners are the, a, an, its, their, this,
  that, these and those. Every other word between them is made of letters, with `-`, `'` or `’`
  allowed between two letters, and is not one of these: about, above, across, after, among, at,
  before, below, between, by, during, for, from, in, into, on, over, per, since, through, to,
  under, until, with, within, range, ranges, ranged, ranging, vary, varies, varied, varying.

So a digit, punctuation, a preposition or a range word between them ends the phrase, and so
does a missing determiner: in "increased body weight from 20 to 40 kg", `increased` describes
the weight, and 40 stays a range end.

The change words are increase, increases, increased, increasing, decrease, decreases, decreased,
decreasing, raise, raises, raised, raising, reduce, reduces, reduced, reducing, reduction,
reductions, lowers, lowered, lowering, rise, rises, rose, risen, rising, fall, falls, fell,
fallen, falling, drop, drops, dropped, dropping, grow, grows, grew, grown, growing, change,
changes, changed, changing, decline, declines, declined, declining, adjust, adjusts, adjusted,
adjusting, adjustment, adjustments, revise, revises, revised, revising, revision and revisions.
`lower` is not one: it is also an adjective, as in "lower doses from 2 to 4 mg". The first number
keeps its range reading: it is the old value, and a field that takes it should be looked at. So
in "increased from $70,000 to $72,000", $72,000 is unqualified and $70,000 is a range. "run from
7 to 8 hours" has no change word, so both numbers stay a range.

### 4.3 Units

Built-in unit table (a schema's `units` extends or overrides it):

| Code | Prefix | Suffix |
|---|---|---|
| `USD` | `$`, `US$` | `USD`, `dollars` |
| `EUR` | `€` | `EUR`, `euros` |
| `GBP` | `£` | `GBP` |
| `INR` | `₹`, `Rs.`, `Rs` | `INR`, `rupees` |
| `%` | | `%`, `percent` |
| `mg`, `mcg`, `g`, `kg`, `mL`, `L` | | the code itself |
| `hours`, `days`, `weeks`, `months`, `years`, `minutes` | | the code, its singular, and `-<singular>` |

A unit **is at** a number token when a prefix ends at the token start (whitespace between them
allowed), or when the first suffix after the token end is one of the unit's suffixes, starts
within `policy.unit_window` code points, lies wholly inside the token's sentence, and is not a
per-unit. A prefix that starts with a letter or digit does not count when a letter or digit
stands directly before it. A suffix match that starts with an ASCII letter or digit does not count
after another ASCII letter or digit of the text after the token, and one that ends with an ASCII
letter or digit does not count before one. So `Rs` is not at the 500 in "MRs 500", `g` is not at
the 5 in "5 grams", and `mg` is at the 500 in "500mg".
The first suffix is the match of any suffix of any unit in the table, built-in or the schema's,
that starts earliest, the longest one at a tie; a later match never counts. So `mg` is not at the
10 in "10 mcg (maximum 500 mg)", because `mcg` comes first, and `hours` is not at the 2 in
"Infuse 2 L in 4 hours". A number without a unit of its own still takes the next one: `mg` is at
the 25 in "25 or 50 mg". It is a **per-unit** when it is followed, after optional whitespace, by `/` or `per`, an
optional number, and a body-size or volume unit: `kg`, `kilogram`, `lb`, `pound`, `m2`, `m²`,
`m^2`, `square meter` or `square metre`, `mL`, `dL`, `L`, `liter` or `litre` (plurals included,
case-insensitive, not followed by an ASCII letter or by `ſ`, `ı`, `İ` or the Kelvin sign, the
four letters with a fold of their own in §4). A letter outside these, such as `é`, does not end
the per-unit: `mg` is not at the 10 in "10 mg/kgé" (#363). So `mg` is not at the 10 in "10 mg/kg (maximum 500
mg)", nor at "1.6 mcg/kg/day", "75 mg/m2", "2 mg per kilogram" or "250 mg/5 mL". A time
denominator keeps the unit: "200 mg/day" is mg. A weight-based dose needs its own unit code, such
as `mg/kg` with the suffix `mg/kg`. A unit code with no prefixes and no suffixes, because it is
not in the table or because the schema gives it empty lists, is at every token (the check is
vacuous).

**Heading units (spec 0.10, #315).** A **heading unit** is a currency header or a currency
statement.

A **currency header** is a currency scale (§4.1) on any line. Its **form** is its currency sign
with the letters directly before it, as `£` in `£m`, `US$` in `US$000` and `HK$` in `HK$'000`.

A **currency statement** is `in`, whitespace, optionally a scale word (also with a final `s`),
whitespace, `of` and whitespace, and then a currency name of the table below, all on one line
that holds no tab. Examples are "presented in Australian dollars" and "(in millions of Canadian
dollars". Each word is matched whole and case-insensitively, and a whitespace run matches any
whitespace run on that line. Each name also matches in the singular. Each code also matches as a name of its row, in
capitals only.

| Code | Currency names | Sign |
|---|---|---|
| `USD` | `US dollars`, `U.S. dollars`, `United States dollars` | `$` |
| `AUD` | `Australian dollars` | `$` |
| `CAD` | `Canadian dollars` | `$` |
| `HKD` | `Hong Kong dollars` | `$` |
| `NZD` | `New Zealand dollars` | `$` |
| `SGD` | `Singapore dollars` | `$` |
| `EUR` | `euros` | `€` |
| `GBP` | `pounds sterling`, `sterling` | `£` |
| `INR` | `Indian rupees` | `₹` |
| `LKR` | `Sri Lankan rupees` | |
| `JPY` | `Japanese yen`, `yen` | |
| `CNY` | `Chinese yuan`, `yuan`, `renminbi` | |
| `CHF` | `Swiss francs` | |
| `KRW` | `Korean won`, `South Korean won` | |
| `SEK` | `Swedish kronor` | |
| `NOK` | `Norwegian kroner` | |
| `DKK` | `Danish kroner` | |
| `ZAR` | `South African rand` | |
| `BRL` | `Brazilian reais` | |
| `MXN` | `Mexican pesos` | |

The currency table is this table and the `heading_units` of the packet's packs (§4.8). A currency
with no sign is allowed by no currency header. Two currencies can share a sign, as six share `$`.
A lone-sign header then allows each of them, and only a statement or a prefix in the unit table
settles the heading currency (spec 0.11, #368).

A **currency form** of a unit is a prefix or a suffix of the unit in the unit table. For a code
of the currency table, it is also a currency name of its row, or the code in capitals, matched
as in a currency statement (whole words, case-insensitively, also in the singular). So `€`,
`EUR` and `euros` are currency forms of `EUR`, and `Canadian dollars` and `CAD` are currency
forms of `CAD` (spec 0.11, #423).

A heading unit **reaches** a token as a heading scale does (§4.1).

A heading unit **allows** unit codes. A currency statement allows the code of its name. A currency
header whose form is a lone sign allows the codes of that sign in the table above, and each unit
that has the sign as a prefix in the unit table. A currency header with a longer form allows each
unit that has the form as a prefix in the unit table. It is **unknown** when no unit has that
prefix, as `HK$` is when the schema gives no unit with it. An unknown header allows no code and
is skipped below. A `$` with a letter directly before it is never read as a lone `$`.

The **heading currency** of a token is the field's unit when both of these hold:

1. Each heading unit that reaches the token, other than an unknown header, allows the field's
   unit.
2. A currency statement reaches the token, or a currency header reaches it whose form is a
   prefix of the field's unit in the unit table.

So `$m` under "presented in Australian dollars" gives `AUD`. `$m` alone gives `USD` by its
built-in prefix, and never `CAD`. `$m` under a statement of another currency, or two statements
of two currencies, give no heading currency. groundgate never chooses between them.

**Heading conflict (spec 0.10, #365).** A **currency unit** is a code of the currency table
above, or a unit with a prefix in the unit table that ends with a currency sign (§4.1). A token
has a **heading conflict** when the field's unit is a currency unit, and a heading unit that
reaches the token, other than an unknown header, does not allow the field's unit. When two
heading units that reach a token do not agree, one of them does not allow the field's unit, so
the token has a heading conflict.

At a token with a heading conflict, the field's unit is never present:

- A form of the field's unit next to the token does not put the unit at the token (step 11).
  Step 11 then reads the token as a token with no unit form next to it. A form of another unit
  next to the token still rejects the candidate, as before.
- A form at a unit place of the value does not make the unit present (§3.1, #249).
- A unit item fails its check (§4.6).

So the decision lists `unit` in `missing` and gets `PART_MISSING`, or it gets
`UNIT_CITATION_INVALID` when the candidate has a unit item. The outcome is at best
`needs_verification`. A heading conflict never rejects a candidate.

A heading conflict does not change which occurrence of a quote is the evidence (§4.6), and it
does not change if re-anchoring moves the evidence (§3.1). These choices are made as if no
heading unit reaches the token. Then the heading conflict applies at the evidence. On the
outside path, a heading conflict at the deciding item lists `unit` in `missing` (§3.2, spec 0.11,
#367).

So under "presented in Australian dollars" and `$m`, a value in `USD` goes to review, and a value
in `AUD` can be admitted. Under "presented in US dollars" and `$m`, a value in `USD` can be
admitted. A value in `%` in that table has no heading conflict, because `%` is not a currency
unit.

### 4.4 Whitespace normalisation

Collapse every whitespace run to one space and trim. For the verbatim comparison only, also delete
`-` followed by a line break and optional whitespace (line-break hyphenation).

A **line break** in this specification is U+000A. A carriage return (U+000D) is whitespace, not a
line break.

### 4.5 Keys

A **key mention** is an occurrence of one of a field's keys in the document: matched
case-insensitively, with each whitespace run in the key matching any whitespace run, each dash
in the key matching any dash, and not preceded or followed by a letter or digit. The **dashes**
are `-` (U+002D), `‐` (U+2010), `‑` (U+2011), `‒` (U+2012) and `–` (U+2013) (spec 0.10, #317).
A dash in the key that stands between two letters (general category L) also matches a dash,
then optional spaces and carriage returns, one line break, and optional spaces and carriage
returns. So "Out–of–pocket" and "out-of-\npocket" are mentions of "out-of-pocket". The minus
sign `−` (U+2212) and the em dash `—` (U+2014) are not dashes here, and each matches only
itself: a minus is the sign of a number (§4.1). A whitespace run in the key never matches a
dash, and a dash never matches a whitespace run, so "out of pocket" is no mention of
"out-of-pocket". A line break inside a word that has no dash in the key does not join it.
Where two mentions overlap and one contains the other, only the longer counts. A mention is in
a sentence (§4.2) when it lies wholly inside it.

The value is at its supporting number token (§3 steps 10–11), or, for a `string` field, at its
first occurrence in the evidence span (§3.1). On the outside path, the evidence span is the deciding
item's whole text. The **keys at the value** are the keys mentioned in the value's
sentence, except in a table sentence (below). When the sentence mentions none, they are the key
of the nearest mention that ends at or before the value's start, or no key when there is no such
mention or when a label line lies wholly between the end of that mention and the start of the
value's sentence. A label line does not stop that key when no page break (`\f`) stands between
the mention and the value, the value's line holds a tab before the value, and each line after
the mention's line, up to and including the value's line, holds at most one number token after
its first tab: a table with one number column under a title such as "As of September 30, 2025"
(#250). The candidate's `key` must be one of them.

A **label line** is a line with a blank line (§4.2) or the start of the text before it and a
blank line after it. It holds at most 12 words (runs of non-whitespace) and no `.` or `;`
followed by whitespace, where its own line break counts, so it does not end with `.` or `;`. Such a line names what follows in its own words,
such as "Treatment of DVT and PE:" or "Adults", and a short form of a condition is not a key
mention. So the key of an earlier heading does not reach past it, and a value under it goes to
review.

There is no other heading detection. A heading kept as a line of text is a mention like any
other, so in "2.2 Heart Failure\n\nThe starting dose is 5 mg", 5 mg is at heart failure, and so
is a value in a later sentence under that heading, until another key is mentioned or a label line
comes. A sentence that mentions
two conditions puts its values at both.

Rows of a flattened table with no sentence end between them are one sentence. A **table
sentence** is a sentence that mentions 2 or more keys of the field and holds 3 or more
line breaks, or a sentence with a key mention in a separate header before the value.
A separate header line must mention at least 2 distinct keys, and either hold a tab or be made
only of key mentions and whitespace. A run of
separate key-only lines also counts as a header. So does a run of at least two distinct keys
with only whitespace and no key break between them, if any line touched by the run holds a tab.
An optional label before the run or a non-key slot after it does not make that run prose.
A **mixed header block** also counts: at least two key-bearing physical lines that together
mention at least two distinct keys, with a tab on at least one of those lines. At most one blank
line may separate successive key-bearing lines. A line without tabs must contain only key
mentions and whitespace. A tabbed line may have a label or non-key text, but a number token
outside its key mentions ends the block. This recognizes a trailing non-key slot even when it
interrupts the whitespace-only run between keys. This covers short tables with one data row.
In a table sentence, the keys at a value are the keys mentioned on the value's own line
(from the line break before it, or the start of the sentence, to the line break after it, or the
end of the sentence), and no key when that line mentions none. So a table with one row on each
line keeps its row keys, and a table flattened to one cell on each line sends its keyed values to
review. The nearest earlier mention does not apply inside a table sentence.

Two adjacent blank lines are a **key break** (spec 0.9): three line breaks with only spaces,
tabs or carriage returns between them. A key break stops an earlier key mention from reaching
a value by the nearest-mention rule, and stops the column rule from using an earlier header.
A key on the value's own line still applies. A reader can isolate an unaligned numeric-only row
with two blank lines on both sides. One blank line between separate cells keeps the column rule.

A nearest mention on a tabbed line with at least two distinct keys does not act as a prose
heading. Neither does a mention in a header made only of keys and whitespace. Here that header
is a run of key mentions with only whitespace and no key break between them, and only whitespace
on the first line before the run and on the last line after it. A run touching a tabbed line
is also a header when it has a label before its first key or non-key text after its last key.
A mention in a mixed header block cannot act as a prose heading either. A value below such a
header needs the column rule, even after one blank line ends the header's sentence.

A key item (§4.6) can put the key at the value in a table. This is the **column rule**. It
applies when the keys at the value are none, the candidate has a passing field item at the row
(§4.6), and a passing key item. With several such field items, the rules below read the first
one in list order (#300). Let the **header** be the longest run of key mentions of the field
that holds the key item's mention, where only whitespace and no key break stands between two
mentions of the run.
The key item's mention is the n-th of the header. The column rule puts the key at the value when
all of these hold:

1. The header ends before the field item starts. If its first key lies on a line with tabs,
   it starts in that line's first data slot. The slot before the first tab is a data slot when
   it holds exactly one key mention and whitespace, and otherwise is the row label. A first
   slot that holds a key plus other text, or several keys, is ambiguous and stops the rule.
   Only spaces and carriage returns may stand before the key in that first data slot. A leading
   unknown or empty header slot therefore stops the column rule instead of shifting the known keys.
   If any line of the header run holds a tab, all its key mentions must lie on one physical line,
   with exactly one tab between each adjacent pair. An empty slot between keys, several keys in
   one slot, or a mix of tabbed and separate-line header cells stops the rule. A mixed header
   block stops the rule even when non-key text splits its key mentions into separate runs.
   A non-key column after a one-line run does not change the known keys' ordinals.
2. No key mention of the field lies between the end of the header and the start of the field item,
   and no key break lies between the end of the header and the value.
3. No number token lies on the field item's line, after the field item and before the value, with
   no tab between the end of the field item and the start of the token. This stops the rule at a
   footnote marker, such as the `1` in "Sales (1)". It also stops the rule after the first column
   when only spaces stand between the field item and the row's first number token. A tab after
   the field item, as `groundgate read` writes HTML and PDF tables, or cells on their own
   lines, keep the rule.
4. When the field item and value are on the same line, a tab stands between the item's end
   and the value. A row kept as plain text cannot take a column key, including its first number.
   A field followed by cells on separate lines keeps the column rule.
5. Between the end of the field item and the value, the **cells** are the number tokens, the lone
   dashes (`-`, `–` or `—` with whitespace or a line end on both sides in the text), the
   **empty unit cells**, and the **empty tab slots** below. An empty unit cell is a prefix of the
   field's unit with whitespace or a line end on both sides, where the next character after the
   whitespace is not the start of a number token or `(`, and comes before the value. Each
   occurrence counts, also where two overlap, as `a a` twice in `a a a` (spec 0.7). An empty tab
   slot is the text after a tab and before the next tab or line end on that same line, when it
   holds only spaces and carriage returns, or nothing. It counts once, also at the end of a line.
   The text before the first tab is the row label, even when it is empty. A prefix-only slot
   immediately before a number keeps the existing numeric cell count. A slot that holds only a
   prefix of the field's unit, followed on its line by a slot that is empty or holds a lone dash,
   is not a cell: the next slot holds the cell of that column, as in `$\t\t$\t200` (spec 0.9).
   The value's token is the n-th cell from the field item.
6. Each tabbed line crossed from the field item through the value must be unambiguous. Read its
   slots after the first tab. Each slot must hold exactly one cell, or hold only a prefix of the
   field's unit that is not itself a cell. More than one cell in a slot, a cell that crosses a
   tab, or a nonempty slot with no cell or unit prefix makes the line ambiguous. An ambiguous
   line cannot supply a column key, including at its first number. An item on the value's own
   line that names its key still applies by the ordinary key rule.

So a cell that shows a dash for zero, or a `$` with no number, still counts, and a second header
between the two moves the value out of the rule.

### 4.6 Evidence items

**Finding an item.** An item with offsets is at its span, which must be valid in its text. An item
without offsets is a quote. Its **occurrences** are the matches of its `text` in its text, where
each whitespace run in the quote matches any whitespace run.

The quote is trimmed of whitespace at both ends first.

- For the value item, the occurrences are those inside `search_region` (document only). When the
  candidate has a field item and the field has `aliases`, only the occurrences where the field
  check passes (below) count, if there is one, with the token that steps 10 and 11 find there when a part
  may be missing (#249); otherwise all of them count. Of those, the first where steps 10 and 11
  pass without a missing part is the evidence. Here a unit form at a unit place does not make the
  unit present (step 11): an occurrence with the unit next to the value comes first. When there
  is no such occurrence, the evidence is the first of those, and steps 10 and 11 run there. When
  there is no occurrence, step 9a rejects.
- For a role item, the occurrence is the one that holds the value's token, or, for a `string`
  field, the value's first occurrence in the evidence span; else, for a unit item,
  the last one that ends at or before the value at a unit place of the value (below), where
  occurrences that overlap count too, as `$$` twice in `$$$`; else the
  last one that ends at or before the value; else the first one after the value.

An item's **text** is its `text`, or, when it has offsets and no `text`, the text at its span in
its own source (the document or its reference).

A role item **fails** its check when it is not found, when its span is not valid, when its `text`
is not verbatim-equal to the span's text (as `NON_VERBATIM_EVIDENCE` compares them), or when its
`source` and `ref` differ from those of the value item. On a `string` field, every role item other
than a key or field item fails. Otherwise it passes when its role's check holds:

| Role | Passes when |
|---|---|
| `sign` | The item holds **brackets around the value**: a `(` before the token with only whitespace and prefixes of the field's unit between them, and a `)` after it with only whitespace between them. Or it holds a **loss word** (a `sign.loss` word of the packs that the packet reads; the base pack gives none, and the built-in pack `finance` of §4.8 gives `loss`, `losses`, `deficit`, `deficits`) with no negation (`no`, `not`, `without`) directly before it, only whitespace between, and at most 4 words (runs of letters) between the loss word and the token. A loss-word item ends at or before the token in the value's sentence (§4.5), and from the start of the item to the token there is no number token, no line break, no tab and no **gain word** (`income`, `gain`, `gains`, `profit`, `profits`, `earnings`). Each word is matched whole and case-insensitively. |
| `scale` | The item holds a scale form (below). Or the item holds a currency scale (§4.1), as in "£m" (spec 0.10). It ends at or before the token. No scale word, also with a final `s`, lies between its end and the token, and no currency scale or code scale (§4.1) with a power of ten other than the item's scale (below) lies there. So the second `£m` of the header row `\t£m\t£m` does not stop an item on the first. If the first scale of the item's text, read alone, is a code scale, the text around the item must hold that code scale. So `SEKm` cut from `MSEKm` fails (spec 0.12, #568). |
| `unit` | The item holds a prefix or suffix of the field's unit as a whole (with no letter or digit directly before a form that starts with one, and none directly after a form that ends with one). Then either the field's unit is at the token (§4.3), so the item repeats it, or the field check passes (below), the item ends at or before the token, no unit form is next to the token (§3.1), and the item is at a unit place of the value (below). Or the item holds a heading unit (§4.3) that reaches the token, the field check passes, the item ends at or before the token, no unit form is next to the token, and the token's heading currency is the field's unit (spec 0.10). Or the field's unit has no prefix and no suffix in the unit table, so it is at every token (§4.3), and the item holds a currency name of the field's unit or its code (§4.3). The item then repeats the unit (spec 0.11, #423). In each case, the token has no heading conflict (§4.3, spec 0.10, #365). |
| `field` | The field has `aliases`, the item holds a mention of one of them (matched as key mentions are, §4.5, in the whole text, so a mention inside a longer mention does not count), and the item ends at or before the token. Then one of these holds: no letter (general category L) lies between the item's end and the token (the item is at the **row**); the item is a **label cell** for the token (below); the item is a **row label** for the token (below, spec 0.12); or the item is in the value's sentence with no number token between its end and the token, and the token is not after the end of a label slot that holds the item. |
| `key` | The item holds a key mention of the candidate's `key` (a mention of the whole text, §4.5). |
| `column` | The field has `columns`, and the item is a column item for the token (below, spec 0.12). |
| `marker` | The field has `markers`, and the item is a marker item for the token (below, spec 0.12). |

**Scale forms (spec 0.11, #423).** A scale item holds a **scale form** when it holds one of
these:

1. `in`, whitespace, optionally a currency form of the field's unit (§4.3) and optional
   whitespace, and a scale word (§4.1), as in "(in thousands" or "(in € million)";
2. a scale word, whitespace, `of`, whitespace, and a currency name of the field's unit or its
   code (§4.3), as in "(millions of Canadian dollars";
3. a currency form of the field's unit, optional whitespace, and a scale word, as in
   "EUR million" or "DKK million". Of the currency forms of the field's unit that end at the
   same place, the form is the longest one, also when it starts before the item. The form does
   not count when `per` or `/` stands before it, with only whitespace between. So in
   "tCO2e/US$ million" the form is `US$`, and the `$` inside it does not count.
4. a code scale (§4.1) whose currency is the field's unit, as in "SEKm" for a value in SEK or
   "R’000" for a value in ZAR (spec 0.12, #568).

Each scale word also matches with a final `s` (spec 0.11, #423).

**Several field items.** A candidate can cite more than one field item, for example the row label
and the column header of a table cell (#300). Each field item is checked on its own, as the table
says. The **field check** passes when one of them passes. A unit item, a unit at a unit place
(§3.1) and the choice of a quote occurrence read the field check. The decision gets
`FIELD_CITATION_INVALID` only when no field item passes. A candidate with one field item passes
the field check when that item passes.

**Label cells.** On a line that holds a tab, the **label slot** is the text from the start of the
line to the first tab, and the **answer slot** is the text after the first tab, up to the next
tab or the end of the line. A reader writes a table row this way, so a question cell and its
answer cell read "What is the overall deductible?\tIn-Network: Individual $850". A field item
that lies wholly in a label slot is a label cell for a token in the answer slot of the same
line when all of these hold (spec 0.10, #316):

1. No number token lies between the end of the item and the token.
2. At most 4 words stand in the answer slot before the token. A word is a run of non-whitespace,
   and the run that holds the token does not count.
3. No sentence end (§4.2) lies in the answer slot before the token.
4. No mention of an alias of a field of the schema lies in the answer slot before the token.

A field item in a label slot reaches a token after that slot only at the row, as a label
cell or as a row label. The sentence rule does not carry it into a later slot or onto a later line, because a tab
and a line break do not end a sentence, and the next cell or row can hold another value. A
label cell is not at the row, so the column rule (§4.5) does not use it. A line with no tab has
no label slot, and its field items keep the sentence rule.

**Slots (spec 0.12, #540).** The **slots** of a line are the parts between its tabs. Slot 0 is
the text before the first tab, and a line with no tab has one slot. So slot 0 is the label slot,
and slot 1 is the answer slot.

**Column items.** A column item is a **column item** for the token when all of these hold:

1. It holds a mention of a column word of the field and lies wholly in slot n of its line, the
   **header line**, with n of 1 or more.
2. The token lies wholly in slot n of the value's line. That slot holds only the token,
   whitespace and forms of the field's unit (§4.3). So "35" and "35 V" pass, and "6...35" fails.
3. The header line comes before the value's line, and the two lines have the same number of
   slots. Each line between them is not blank and has that number of slots. No page break
   (`\f`) stands between them.
4. No other slot of the header line holds a mention of a column word of the field.
5. No line between them holds a mention of a column word of any field of the schema. Slot n of
   each line between holds a number token or no letter. So a second header stops the rule, also
   when its words are not column words, as "Nom.". A dash for an empty cell does not stop it.

A field item is a **row label** for the token when it lies wholly in slot 0 of the value's line,
it holds a mention of an alias of the field, it ends at or before the token, and a column item of
the candidate passes. Text and numbers in the other slots of the line then do not stop it. A row
label is not at the row, so the column rule (§4.5) does not use it.

**The column of the field.** When the field has `columns`, the value must be in a column of the
field. This holds when a column item passes, or when a passing field item holds a mention of a
column word of the field, as "Typical supply current" holds "Typical". Otherwise the decision
gets `COLUMN_NOT_AT_VALUE`. So on a line with no tab, no column item passes, and a right value
there goes to review unless its field item holds a column word.

**Marker items.** A mention is **next to** the token when one of these holds:

1. **Before**: it ends before the token, on the same line and in the same slot, and only
   whitespace, `(`, `)` and prefixes of the field's unit (§4.3) stand between its end and the
   token. So "Family $0" and "IND $1,500" have the marker before the value.
2. **After**: it starts after the token, on the same line and in the same slot, and only
   whitespace and suffixes of the field's unit stand between the token and its start. So "$800
   family" has the marker after the value.

So a `/`, a `;` or a word between them breaks it. In "$400 person/$800 family", "person" is next
to $400 only, and "family" is next to $800 only.

A **competing word** of a field is a marker word of another field of the schema that is not also
a marker word of this field, after whitespace normalisation (§4.4) and the fold of each letter.
So when `deductible_family` and `out_of_pocket_family` both list "family", "family" is not a
competing word of either, and their aliases tell them apart.

A marker item is a **marker item** for the token when it holds a mention of a marker word of the
field, that mention is next to the token, and no mention of a competing word of the field is next
to the token.

When a marker item passes, a field item that is a label cell for the token passes without rule 1
of label cells, so number tokens can lie between the item and the token. Rules 2, 3 and 4 stay,
and one more rule holds: after the first number token of the answer slot, each run of letters
(general category L) before the token lies in a mention of a marker word of a field of the
schema, or in a form of the field's unit. So in
"In-Network: $400 person/$800 family", the field item passes for $800, because "person" is the
only run of letters between, and in "Individual $0 / Family $0" the field item passes for the
second $0. In "In-Network: $800 family Out-of-Network: $1600 family", the word
"Out-of-Network:" stands between, so the field item fails for $1600.

When the field has `markers`, a competing word of the field is next to the token, and no marker
word of the field is next to it, the decision gets `MARKER_OTHER_FIELD`. This holds also with no
marker item. So $800 of "$800 family" as `deductible_individual` goes to review.

A column item on a field without `columns`, and a marker item on a field without `markers`, fail
and change nothing: they add no flag. So a schema with no `columns` and no `markers` decides as
in spec 0.11.

The scale and the sign of a token are its **parts**. A token is **negative** when the candidate
has a sign item, or, on a field with a unit, when brackets enclose it in the text, as the sign
check reads them. The token's **derived values**
are its value, and its scaled value if it has one. When the candidate has a scale item whose text
holds a scale word (also with a final `s`), a currency scale or a code scale (§4.1, spec 0.12), the
item's **scale** is the factor of the first of them in that text. A token with no scaled value then has only its value times the
item's scale: the number as written is not a derived value (#242). When the token
is negative, each of these also has its negative (minus its absolute value). A failing sign or
scale item still gives its part: the decision then has the item's flag.

**Unit places.** A unit item that the field's unit at the token does not repeat must hold a form
of the unit (as a whole) at a **unit place** of the value, one of these (#164):

1. **Line**: the form is on the value's line. Or it is a prefix that ends, with only whitespace
   between, at the `(` of brackets around the value (as the sign check reads them).
2. **Caption**: the form is on a line that holds no tab and no number token, and that line
   reaches the value's line. After it, blank lines may stand, then lines that are not blank and
   each hold a tab or no number token, up to the value's line, which holds a tab.
3. **Column**: the form's line and the value's line hold a tab, neither line is ambiguous under
   the column rule (§4.5, rule 6), and each line between them is not blank and holds a tab or no
   number token. The **cells of a line** are the cells of the column rule (§4.5, rule 5) after
   the first tab of the line. For an empty cell at the end of the line,
   the next character is the first one after the line end that is not whitespace. The form is a
   prefix that ends at the start of the n-th cell of its line, or a suffix that starts after the
   end of the n-th cell, with only whitespace between them. The value's token is the n-th cell
   of its line. A cell ends at the end of the longest number token, dash or empty cell that
   starts at its start. An empty tab slot cannot be a unit form's source cell: a unit in an
   earlier slot does not supply that blank column.

The place is that of the form, not of the item: an item that starts on a caption and holds a `$`
on a table line is at the place of that `$`.

On a field with `unit_heading` (§2.3, #920), a unit item can also be at one more unit place:

4. **Heading cell**: the item holds the form of a clear heading cell above the value. The
   **heading line** holds a tab and comes before the value's line. The start of the text, a blank
   line or a line with no tab is directly before it. The form and the token are in the same slot
   (as column items count slots, below the field check), and not in the first slot. The slot of the
   value holds only the token and whitespace. The heading line, the value's line and the lines
   between them follow rules 3 and 5 of column items. The cell is **clear** in two cases. It holds
   only the form and whitespace. Or it ends with the form in brackets, it has no other bracket, and
   the text before the brackets holds no form of another unit of the unit table. In a heading cell,
   a form of four or more letters, such as `percent`, also matches by the fold of each letter
   (§4), so `Percent` is that form.

So `Percent`, `Rate (%)`, `USD` and `Price (USD)` above the value give the unit, and
`Percent of change (points)` and `Percent change ($)` do not. The heading cell does not make the
unit present without a unit item (§3.1).

**The extra check `heading_unit_between` (groundgate 1.4.0, #935).** The policy must name it in
`extra_checks` (§2.4). Then the heading cell also needs this: slot n of each line between the
heading line and the value's line holds no form of another unit of the unit table. A form there
matches as a form of a clear cell does: a form of four or more letters matches by the fold of each
letter, and a form that starts or ends with a letter or a digit has no letter or digit directly
beside it at that end. A form of another unit that lies within a form of the field's unit does not
count. So a row with `%` between a `USD` heading and the value stops the heading cell, and a row
with `$` does not. Without the check, rule 5 of column items lets a cell with no letter
stand between, as in spec 1.0, so a `%` row does not stop it. The check changes only the heading
cell. It does not count in `Receipt.unset_checks`.

**The heading cell on a new page (groundgate 1.4.0, #934).** On a field with
`unit_heading_page_start` (§2.3), the heading line can start with one page break (`\f`): the page
break is the start of the line. Then these rules apply in place of the page break rule and the rule
of the line before the heading line, and each other rule of the heading cell stays:

1. **The page break.** The `\f` at the start of the heading line does not stop the heading cell.
   Each other page break stops it: a second `\f` on the heading line, a page break on a line
   between, and a page break on the value's line before the token. So the value is on the page of
   the heading line.
2. **The line before.** The line directly before the heading line is the last line of the page
   before. When the heading line starts the text, or the line before is blank or holds no tab,
   this rule passes. When the line before holds a tab, the heading line must **continue a
   table**:
   - one or more **data rows** stand directly before the heading line;
   - the first line before them that is not a data row is an **earlier heading**: its text is the
     text of the heading line, character for character, with one difference only: either line, or
     each of the two, can start with one `\f`;
   - the earlier heading has no other page break, and it passes this rule as a heading line: it
     starts the text, the line before it is blank or holds no tab, or the earlier heading starts
     with `\f` and continues a table by this rule;
   - no doubt span that counts (§2.4, `min_read_confidence`) shares a byte with an earlier heading.
3. **The lines between.** Each line between the heading line and the value's line is a data row.
   This rule is stricter than rules 3 and 5 of column items, which still apply.
4. **The row label.** A field item of the candidate that passes lies wholly in slot 0 of the
   value's line.

A **data row** of a heading line is a line with the number of slots of the heading line, no page
break and no mention of a column word of any field of the schema. Its slot 0 holds a character that
is not whitespace, and each other slot holds one number token and whitespace only. So a row with an
empty cell, a dash, a unit form or a word in a slot after slot 0 is not a data row. A heading line
that starts with `\f` fails without the member, as in spec 1.0. A heading line with no page break
keeps the rules above, also with the member. The rules apply when the gate finds the place of a
unit item that is a quote with no offsets, and when it checks the unit item.

So a `$` on the first row of a table applies to the same column in the rows below it, up to a
blank line or a line with a number and no tab. It also applies to a row of counts in that column
when the field check passes there. In a table with one cell on each line, a unit item on another
line than the value fails.

A field item without `aliases` is not checked: it adds no flag, and it does not pass, so a unit
item of that candidate fails unless the field's unit is at the token. A key item that passes puts its
key at the value only by the column rule (§4.5). The decision records `KEY_CITED` when that removed
`KEY_NOT_AT_VALUE`. A recorded `key` judgment that applies, at or above `clear.KEY_NOT_AT_VALUE`,
and names another key adds `MODEL_DOUBT` to a decision with `KEY_CITED`.

### 4.7 The base vocabulary pack

The word lists of §3 and §4 are data in one file, the base vocabulary pack `en` 1.1.0:
[`src/groundgate/packs/en/1.1.0.json`](src/groundgate/packs/en/1.1.0.json). Its lists are the scale
words and suffixes, the currency signs and scales, the unit table, the per-units, the qualifier
words and their negations, the range words, the change words, the abbreviations, the gain words, the
negations before a loss word, the currency names of a currency statement (§4.3), and the null
literals. It gives no loss word of §4.6: the built-in pack `finance` gives them (§4.8). The rules of §4 read each list as plain words,
never as patterns, with the fixed rules of §4: whole words, the same case rules and the same
windows. The pack also writes the singular forms of the currency names: `Swedish krona`,
`Norwegian krone`, `Danish krone`, `Brazilian real`, `Mexican peso` and `Swiss franc`.

The digest of the base pack is

`pack_sha256 = "sha256:" + hex(SHA-256("groundgate-pack/1:" + type + "\0" + JCS(pack)))`

where `type` is `vocabulary` and JCS is §6. The prefix names the pack format, not the spec
version. For this spec version the base pack is `en` 1.1.0, with the digest
`sha256:15fb3c027b33e5aa83561ef894053a54f7c7e469825960c50266c6d0f03e6f0c`.
An implementation loads a base pack with this digest, and refuses to run with another one. The base
pack applies to every packet, and the receipt does not name it: the spec version names it.

The digest reads the pack **after defaults**: each absent list is empty, `description` is `""`,
`status` is `[]`, and a currency of `heading_units` with no `sign` has the sign null.

### 4.8 Vocabulary packs

An app can give its own vocabulary packs (§2.1). A pack only adds words to the base pack: the
format has no member that removes, replaces or turns off a word, a check or a limit. A vocabulary
pack is one JSON object in format 1:

| Member | Meaning |
|---|---|
| `groundgate_pack` | The pack format, `1`. |
| `type` | `"vocabulary"`. |
| `id` | Lowercase letters and digits, with single `-` between them, at most 64 characters. The id of an app's own pack holds `-x-` and a name, for example `words-x-myapp`. |
| `version` | `MAJOR.MINOR.PATCH`, each a non-negative integer with no leading zero. |
| `description` | Optional text. It is in the digest and has no effect on a decision. |
| `status` | Optional rows `{"kind", "field", "code", "status", "documents", "bound", "limit", "results"}`, with `status` `draft` or `measured`. |
| the lists | The word lists of the base pack. Each one is optional. |

The lists have the shape of the base pack: `scale.words`, `scale.suffixes` and `scale.currency`
are objects from a word to a power of ten; `units` is an object from a unit code to
`{"prefixes", "suffixes"}`; `qualifiers.before` and `qualifiers.after` are objects from a
comparator (`approx`, `gt`, `lt`, `ge`, `le`, `range`) to phrases; `heading_units` is an object
from a code of three capitals to `{"names", "sign"}`; every other list is a list of words. A pack
other than the base pack cannot give `qualifiers.negations`, `ranges.pair`, `changes.words`,
`changes.determiners`, `sentence.join_always` or `sentence.join_before_code`: a word there
cancels a flag for every field.

A scale suffix matches in three forms: as given, with a first capital, and in capitals, as `bn`,
`Bn` and `BN`. A matched form has the power of the scale suffix or the currency scale that is equal
to its lowercase mapping. If there is none, it has the power of the suffix that gives the form, as
`SS` of the suffix `ß`. If two suffixes give it, the first one in code point order counts
(groundgate 1.5.0, #955).

A word is plain text, never a pattern. The rules of §4 escape it and read it with their fixed
rules: whole words, the same case rules and the same windows. A list with no word matches
nothing.

The packet is invalid when a given pack fails one of these checks:

| Check | The packet is invalid with |
|---|---|
| L1 closed format | a member that the format does not list, a `groundgate_pack` other than `1`, or a `type` other than `vocabulary` or `kind` (§4.9) |
| L2 data only | a value that is not a string, an integer in [-(2^53-1), 2^53-1] (§6), null, a list or an object; a boolean or a number with a fraction is not data |
| L3 words | a word that is not NFC, is blank, has whitespace at an end, holds a line break or a tab, or has more than 64 code points; a scale word, a null literal or an abbreviation that is not in lowercase; an abbreviation with no dot at its end; a currency sign that is not one code point other than a letter, a number, a separator or a control character |
| L4 size | a pack file of more than 1 MiB, before it is parsed; a JSON nesting depth of more than 8, where the pack object has depth 1; more than 256 KiB as canonical JSON; a list or an object of more than 2,000 entries |
| L5 add only | a list that only the base pack can give |
| L6 no conflict | after the union: a phrase in two comparator lists; a scale word or form with two powers; a power other than 3, 5, 6, 7, 9 or 12; a scale suffix that is also a unit suffix in one of its cases; a unit form under two unit codes; a loss word that is also a gain word; a qualifier phrase from a pack that holds a phrase of another comparator, or is held in one; a currency name under two codes; two signs for one currency |
| L7 ids and versions | an id or a version with the wrong form; a given pack with the id of a built-in pack; an app's own id with no `-x-`; one id in two versions; two copies of one id and version with two digests |
| L8 status | a malformed row; a `measured` row in a pack that is not built in |
| L11 digest | nothing to refuse: the implementation computes each digest, and never reads one from a pack |
| L12 no text | a member that holds document text, a span, a value or an evidence item. L1 refuses each one. |

L6 compares two words after whitespace normalisation and the fold of each letter (§4). A
qualifier phrase holds another phrase when the other phrase matches in it by the rule of §4.

The qualifier rule of L6 keeps the reading of the base. §4.2 applies the longer of two qualifiers
that overlap. So a pack phrase "less than or equal to" as `le` hides the base phrase "less than"
as `lt`, and a pack phrase "more" as `lt` sits in the base phrase "more than" as `gt`. Both are
invalid.

A **built-in pack** ships with the implementation, like the base pack, but applies only when the
schema or a kind pack names it (§2.3, §4.9). The packet never gives it, and L7 refuses a given pack
with its id. An implementation loads a built-in pack with its digest, and refuses to run with another
one. The receipt names it in `packs` with its digest, as it names a given pack. These are the
built-in packs of this spec version. Each file is `src/groundgate/packs/<id>/<version>.json`.

| Id | Version | Type | Needs | Digest |
|---|---|---|---|---|
| `finance` | `1.0.0` | vocabulary | | `sha256:822c91124cbd23f29e683873975d4f3f85f2207dbbb02ca3664f0ef74848162b` |
| `electronics` | `1.0.0` | vocabulary | | `sha256:af8570f97b8e06fcceae56949a6e3b5ffab4992413cf8b6f474b6239989dbc5b` |
| `mass` | `1.0.0` | vocabulary | | `sha256:14aca11f5bf44dc174e2c4ceda23d8e2c39f282e9a4891224632fc59933dd1dd` |
| `us-10k` | `1.0.0` | kind | `finance` | `sha256:ea4115fd9215c89b78369cd1291cf8482cb185602e037c076a8c17c8edbab102` |
| `us-government-reports` | `1.0.0` | kind | `finance` | `sha256:604297bba0b9543fae9d3099eaa6a810f2bdb0fcd0cf5f527d6903b374e44974` |
| `annual-reports` | `1.0.0` | kind | `finance` | `sha256:ca2433ec6dd249581310c977b29a54b4c70aa65acd3561701285a2f4ccf150e7` |
| `component-datasheets` | `1.0.0` | kind | `electronics` | `sha256:3b0ac7d8b1dff0f25a33078c668739086b027704e75b7d4deba9a6ebf9c27538` |
| `benefit-summaries` | `1.0.0` | kind | | `sha256:a01109e7c7a72e248012161d8fe16b1937a77e09c328a6cdcbfd0e9d41ebe3d2` |

A built-in version is **retired** when the list below names it. Only a new spec version retires a
built-in version (§8.1), because a schema that names it was valid and becomes invalid. The packet
is invalid when its schema names a retired version, or when a kind pack that it names needs one. A retired
version stays in the table above. A receipt of an earlier spec version that names it verifies in the
last release of that spec version (§8.6). The spec version that retires a version names it in the list, gives
the reason in the changelog, and adds vectors for the refusal. These vectors are written by hand
before the code.

Retired built-in versions of this spec version: none.

No built-in pack has a status row, so each route that it gives is `draft`. `electronics` gives
the unit forms of `C`, `V` and `mA` (§4.3). The kind packs give field templates (§4.9) and no
words.

groundgate 1.1.0 adds `mass`, which gives the unit `t` with the suffixes `t`, `metric ton`,
`metric tons`, `tonne` and `tonnes`.

`finance` gives the loss words of §4.6. A loss word only helps to admit a value: without `finance`, a sign item that holds
only a loss word fails, and the decision goes to review. The currency names of a currency
statement (§4.3) stay in the base pack, because they can stop an admit.

The union takes the base pack, then the other packs that the packet reads. Two words are one entry when they are
equal. In each list, the words of the base keep their order, and the words that the packs add
follow, longest first, then by code point. So the order of the packs never changes a match.

### 4.9 Kind packs

A kind pack (spec 0.10, #335) gives knowledge about one kind of document: field templates, and
the vocabulary packs that the kind needs. It holds no words. A word goes in a vocabulary pack,
and the kind pack names that pack in `needs`. A kind pack is one JSON object in format 1 with the
members `groundgate_pack`, `type` (`"kind"`), `id`, `version`, `description` and `status` of
§4.8, and these:

| Member | Meaning |
|---|---|
| `needs` | Optional. A list of `{"id", "version"}`: the vocabulary packs that the kind needs. |
| `fields` | Optional. An object from a field name to a template. A template holds only `type`, `unit`, `comparator`, `aliases` and `description`, with the rules of §2.3. |

After defaults, an absent `needs` is `[]` and an absent `fields` is `{}`. The digest is the digest
of §4.7 with the type `kind`. A template has no defaults of its own: a field fills them after it
takes the template (§2.3). So L9 checks only the members that a template gives. A template with
no `type` is valid, and the field that takes it gives the type or gets the default `number`.

The packet reads each vocabulary pack that the schema names, and each pack in the `needs` of each
kind pack that the schema names. The packet must give each one. A pack that is named twice in one
version is read once. A `needs` entry has no pin. To pin a needed pack, the schema names it in
`packs` with its `sha256` (§2.3). The union of §4.8 takes the vocabulary packs only.

The checks L1, L2, L3, L7, L8, L11 and L12 of §4.8 apply to a kind pack, and L4 applies with one
more limit. The packet is also invalid when a kind pack fails one of these checks:

| Check | The packet is invalid with |
|---|---|
| L4 size | more than 200 field templates |
| L7 ids and versions | a `needs` entry with an id or a version of the wrong form; a `needs` entry and the schema, or two `needs` entries, that name one id in two versions |
| L9 kind pack | a `needs` that is not a list of objects with only `id` and `version`; a `needs` entry that names the base pack, the pack itself, an id twice, a kind pack or a pack that is not given or built in; a `fields` that is not an object; a template name that breaks the field name rule of §2.3; a template member other than the five above; a template that breaks a rule of §2.3 |
| L10 schema | a `template` that breaks a rule of §2.3, or a field that breaks a rule of §2.3 after it takes its template |

### 4.10 Document-family profiles

A **profile** (#639) holds the terms, the policy and the route status of one document family. It
is the unit of calibration: a measure qualifies one version of one profile. A profile adds no
reading rule and changes no decision. The rules of §3 and §4 stay as they are, and the gate reads
the profile's schema, policy and packs as if the packet gave them.

A profile is one JSON object in format 1:

```json
{"groundgate_profile": 1, "id": "invoice", "version": "1.0.0", "description": "...",
 "kind": {"id": "invoice-x-example", "version": "1.0.0"},
 "packs": [],
 "schema": {"packs": [{"id": "invoice-x-example", "version": "1.0.0"}], "fields": {}},
 "policy": {"judge": {"id": "j", "digest": "j-1", "clear": {"KEY_NOT_AT_VALUE": 0.95}}},
 "routes": [{"field": "total", "route": "checked", "status": "measured",
             "date": "2026-11-12", "documents": 60, "bound": "0.0605"}],
 "gold_sha256": "sha256:..."}
```

| Member | Meaning |
|---|---|
| `groundgate_profile` | The profile format, `1`. |
| `id` | Lowercase letters and digits, with single `-` between them, at most 64 characters. |
| `version` | `MAJOR.MINOR.PATCH`, as the version of a pack (§4.8). |
| `description` | Optional text. It is in the digest and has no effect on a decision. |
| `kind` | Optional. Null, or `{"id", "version"}` of the kind pack of the family. |
| `packs` | Optional. The pack objects that the schema names or needs and that are not built in (§2.1). |
| `schema` | The terms: a schema of §2.3. |
| `policy` | Optional. The admission policy and the judge thresholds: a policy of §2.4. |
| `routes` | Optional. The route table. |
| `gold_sha256` | Optional. Null, or the digest of the gold set of the last measure. |

After defaults, `description` is `""`, `kind` is null, `packs` is `[]`, `policy` is `{}`,
`routes` is `[]` and `gold_sha256` is null.

A **route** is one way that a field gets admitted: `checked`, when the checks of §3.1 admit the
value, or `cleared`, when a judge clears `KEY_NOT_AT_VALUE` (§3.3). A route row is
`{"field", "route", "status", "date", "documents", "bound"}`. `status` is `draft` or `measured`.
`date` is the day of the last measure, as `YYYY-MM-DD`. `documents` is the count of gold
documents of that measure. `bound` is the one-sided 95% upper bound of the admitted error rate on
that route, as a decimal string in [0, 1]. A draft row can give the last measure, and a measured
row must give it. A route with no row is `draft`. The status has no effect on a decision in this
spec version. It records which routes a measure qualified.

The gold set digest names the documents and labels of the last measure. The measure tool defines
how it reads the gold set (#640). groundgate checks only the form of the digest.

A packet can give a profile in place of its schema, its policy and its packs. A packet that
gives a profile and also a schema, a policy or a pack is invalid. The packet is also invalid when
its profile fails one of these checks:

| Check | The packet is invalid with |
|---|---|
| P1 closed format | a profile that is not an object or is not JSON data, a member that the format does not list, a `groundgate_profile` other than `1`, or no `schema` |
| P2 id and version | an id or a version with the wrong form |
| P3 description | a description that is not a string |
| P4 terms | a `packs` that is not a list, a `policy` that is not an object, or a schema, a policy or a pack that breaks a rule of §2.3, §2.4, §4.8 or §4.9 |
| P5 kind | a `kind` that is not null or an object with only `id` and `version`, or that names no kind pack that the schema names |
| P6 routes | a `routes` that is not a list; a row that is not an object or has another member; a `field` that the schema does not have; a `route` other than `checked` or `cleared`; a `status` other than `draft` or `measured`; two rows for one field and route; a `date` that is not a real day as `YYYY-MM-DD`; a `documents` that is not an integer in [1, 2^53-1]; a `bound` that is not a decimal string in [0, 1]; a `measured` row with no `date`, `documents` or `bound` |
| P7 gold set | a `gold_sha256` that is not null or `sha256:` and 64 lowercase hex digits, or a `measured` row with a null `gold_sha256` |
| P8 size | a profile file of more than 4 MiB, before it is parsed; a JSON nesting depth of more than 32, where the profile object has depth 1; more than 4 MiB as canonical JSON; more than 2,000 route rows |

The digest of a profile is

`profile_sha256 = "sha256:" + hex(SHA-256("groundgate-profile/1:" + JCS(body)))`

where `body` is the profile after defaults with `schema`, `policy` and `packs` replaced by
`schema_sha256` (§2.3) and `policy_sha256` (§2.4), and with the route rows sorted by `field`,
then by `route`. A row keeps only the members that it gives. The schema digest holds the digest
of each pack (§2.3). So a new term, threshold, pack, route row or gold set gives a new profile
digest, and a new spec version gives one too. The prefix names the profile format.

A built-in kind pack (§4.8) loads as an example profile: one field for each template, with the
template, and no route row. Its id and version are the pack's, and its description says that no
route is measured. `groundgate.profile.built_in_profile(id)` in the reference implementation
gives it.

An implementation that reads profiles also gives the receipt `profile` member and the outcome and
codes of each decision in every vector under `conformance/profiles/`, and refuses every packet
there that expects an error.

### 4.11 Dates

A `date` field (#612) holds a calendar date. The date kind adds no reading rule for numbers: the
rules of §4.1 to §4.9 do not read a date mention, and a `date` field reads no number token.

**The normal form** of a date is `YYYY-MM-DD`: four digits of the year, `-`, two digits of the
month, `-`, two digits of the day. It names a real date of the Gregorian calendar, from
`0001-01-01` to `9999-12-31`. So `2024-02-29` is a date, and `2025-02-29`, `2025-7-1` and
`0000-01-01` are not. A candidate `value` on a `date` field is a string in the normal form, and
the canonical value is that string.

**Formats.** `formats` is a non-empty list of distinct format names from this table:

| Name | Example | The mention |
|---|---|---|
| `YYYY-MM-DD` | `2025-07-01` | The normal form. |
| `D/M/YYYY` | `1/7/2025`, `01/07/2025` | The day, `/`, the month, `/`, the year. |
| `M/D/YYYY` | `7/1/2025` | The month, `/`, the day, `/`, the year. |
| `D.M.YYYY` | `1.7.2025` | The day, `.`, the month, `.`, the year. |
| `D Month YYYY` | `1 July 2025`, `1st Jul. 2025` | The day, whitespace, the month name, whitespace, the year. |
| `Month D, YYYY` | `July 1, 2025`, `Jul 1 2025` | The month name, whitespace, the day, an optional `,`, whitespace, the year. |

In these formats, the year is four digits. The day is one or two digits, and the month in a
numeric format is one or two digits, so `01` and `1` are the same. The digits are 0 to 9 only.
Whitespace is a run of one or more whitespace code points (§4.4), so a mention can cross a
line break. In the two named formats, the day can have its English ordinal suffix directly
after it: `st` for 1, 21 and 31, `nd` for 2 and 22, `rd` for 3 and 23, and `th` for each other
day. A wrong suffix, as in `1th`, makes no mention. The **month name** is the English name of
the month (`January` to `December`) or its abbreviation (`Jan`, `Feb`, `Mar`, `Apr`, `May`,
`Jun`, `Jul`, `Aug`, `Sep`, `Sept`, `Oct`, `Nov`, `Dec`), and an abbreviation can have a `.`
directly after it. The month name and the ordinal suffix match case-insensitively (§4).

**Mentions.** A **date mention** is a part of the text that matches a format of the table and
names a real date, as the normal form does. So `31/02/2025` is no mention in `D/M/YYYY`. At the
start and at the end of a mention, the next code point outside it is not a letter or a number:
a code point of the Unicode general category L or N. Also, the mention does not follow a number
and then a `-`, `/` or `.`, and it is not followed by a `-`, `/` or `.` and then a number. So `2025-07-01` is no mention in `12025-07-01`, in
`2025-07-01T10:00` or in `2025-07-01-2`. These code points are read in the whole text, also
outside the span. A mention is **in the span** when it starts and ends in the span. One part of
the text can be a mention in several formats: `03/04/2025` is 3 April in `D/M/YYYY` and 4 March
in `M/D/YYYY`. A mention **gives** the date that its format names.

A mention in a format of the field is **ambiguous** when another format of the field reads the
same part of the text as a mention of another date. So with `D/M/YYYY` and `M/D/YYYY`,
`03/04/2025` is ambiguous, and `03/03/2025` and `13/04/2025` are not. With one of them only, no
mention is ambiguous.

**Step 4.** A `value` that is not a string in the normal form is `TYPE_INVALID`.

**Step 5.** `minimum` and `maximum` are null or a date in the normal form, and they are
inclusive. A `value` before `minimum` or after `maximum` is rejected with `DATE_OUT_OF_RANGE`.
`RANGE_INVALID` does not apply to a `date` field.

**Step 10.** The step reads the date mentions in the span:

1. When a mention in a format of the field gives `value`, the step passes. The value is at the
   first such mention, by its start, that is not ambiguous. When each one is ambiguous, the value
   is at the first one, and the decision gets `DATE_AMBIGUOUS` (§3.3).
2. Otherwise, when a mention in a format of the table that the field does not list gives
   `value`, the candidate is rejected with `DATE_FORMAT_UNDECLARED`.
3. Otherwise, the candidate is rejected with `VALUE_NOT_IN_EVIDENCE`.

The value is at its mention: the mention is the place of the value for a key, a field item, a
column item and a marker item (§4.5, §4.6). The column rules, the marker rules and
`MARKER_OTHER_FIELD` read the mention as the token. A `date` field has no unit, so step 11 passes. A
sign, scale or unit item on a `date` field fails its check, as on a `string` field. No
qualifier and no scale word applies to a date, so `QUALIFIED_VALUE` and `SCALE_WORD` do not
apply. On the outside path (§3.2), an external item holds a date value when step 10 passes in
its text, and `DATE_AMBIGUOUS` reads the text of the deciding item.

**The schema.** The packet is invalid when a `date` field has no `formats`, `formats` is not a
non-empty list of distinct names of the table, a bound is not null or a date in the normal
form, `unit` is not null, or `comparator` is not `eq`. It is also invalid when a field of
another type has `formats`. After defaults, a `date` field has `formats` as given, and a field
of another type has no `formats` member, so its digest does not change.

```json
{"fields": {"effective_from": {"type": "date", "formats": ["YYYY-MM-DD", "D Month YYYY"],
                               "minimum": "1990-01-01", "maximum": "2100-12-31"}}}
```

With the text "in force from 1 July 2025", the candidate value `2025-07-01` with the value item
`1 July 2025` is admitted. The value `2025-01-07` is rejected with `VALUE_NOT_IN_EVIDENCE`, and
the value `2101-01-01` with `DATE_OUT_OF_RANGE`.

### 4.12 Records (step 14)

A `record` field (#613) holds an array of records, for example the rows of a table. Each member
value is decided by steps 1 to 12 as the value of a field. Step 14 reads the decisions, and it
reads the text only to find the place of a null member (below).

```json
{"fields": {"items": {"type": "record", "required": true, "members": {
  "code": {"type": "string", "required": true},
  "description": {"type": "string"},
  "unit_price": {"type": "number", "unit": "USD", "required": true}}}}}
```

A `record` field has only the members `type`, `members`, `required` and `description`.
`members` is an object of 1 to 64 **members**. A member name follows the rule of a field name
(§2.3). A member is a field object with the rules of §2.3, and these limits: it has no `template`,
its `keys` is null, its `multiple` is false, and its `type` is not `record`. The `required` of a member says
that each record needs a value of that member. The `required` of the record field says that the
receipt needs at least one record that is not rejected (Coverage, §3.3). The packet is invalid
when a `record` field or a member breaks these rules.

The **member field** of the member `code` of the record field `items` is `items.code`. A
candidate for a member names the member field in `field`, and gives `record`: the id of its
record, a non-blank string that the extractor chooses. Two candidates with the same member field
and the same `record` give values of one member of one record. The record ids are compared as
exact strings, and they are scoped to the record field.

- Step 7 rejects a candidate of a member field whose `record` is absent, not a string, or blank
  (§4.4), with `RECORD_INVALID`. On a field that is not a member field, `record` is ignored, as
  other keys are (§2.5). So no candidate of an older packet changes its decision.
- A record field is not a field that takes values: a candidate whose `field` names a record
  field gets `FIELD_UNKNOWN`.
- A member field is never in a relation (§2.3, §3.4): the packet is invalid.
- `CONFLICTING_CANDIDATES` and `OTHER_SPAN` do not apply on a member field, because each record
  has its own values. Step 14 checks two values of one member of one record.

**The records.** The records of a record field are the record ids of the decisions of its
member fields that have a `record` (§5), rejected decisions also. For each record, step 14
reads the decisions of its member fields that passed (§3.3). The **value** of a member is the
one canonical value of these decisions, or null when no decision of that member passed or when
they give two canonical values. The **text** of a decision is the document, a reference by its
`ref`, or, on the outside path, its own text that no other decision shares. The record codes
are, in this order:

| Code | When |
|---|---|
| `RECORD_MEMBER_MISSING` | A required member has no decision that passed, or the record has no decision that passed. |
| `RECORD_MEMBER_CONFLICT` | Two decisions of one member passed with two canonical values. |
| `RECORD_SOURCE_MIXED` | The decisions that passed are in two or more texts. |
| `RECORD_MEMBER_REJECTED` | A decision of a member is rejected, and its candidate has a `proposer` that the policy maps to `corroborate` (§2.4). Spec 0.13, #736. With the extra check `rejected_member` (below), also when a decision of a member is rejected and no decision of that member passed, for each proposer. |
| `RECORD_MEMBER_UNREAD` | A member of the record is null, and the text shows a character that is not whitespace at its place in the row of the record (below). Spec 1.0, #820. |

`RECORD_MEMBER_REJECTED` reads the rejected decisions of the record also, the decisions with
the code `RECORD_INVALID` excepted, because they have no record. A proposer such as the structure
reader proposes a value at each cell with text. When the gate rejects that value, for example as
`n/a` (`NULL_STRING_LITERAL`, §4 step 3), the cell has text and the record has no value of that
member. So the record goes to review. The `rejected` member of the record line (§5) gives the
code of each such decision. A cell with no candidate gives no code: its member stays null. A
rejected candidate of an `admit` proposer, or with no `proposer`, gives no code either. The rule
below reads such cells.

**The extra check `rejected_member` (groundgate 1.4.0, #906).** The policy must name it in
`extra_checks` (§2.4). Then a rejected decision of a member also gives `RECORD_MEMBER_REJECTED`
when no decision of that member passed, for each proposer and for a candidate with no `proposer`.
So a reader of an admitted record never sees a null member that hides a proposed value that the
gate rejected. A member with a decision that passed gets no code from this check, because two
candidates for one member, one right and one wrong, are a normal case. The `rejected` member of
the record line gives the codes of these decisions too. A decision with `RECORD_INVALID` has no
record, so it gives no code. The check does not change which member is open in the rule below. It
does not count in `Receipt.unset_checks`.

**A null member at a cell with text (spec 1.0, #820).** Step 14 checks each record that has no
`RECORD_MEMBER_MISSING` and no `RECORD_SOURCE_MIXED`, and whose text is the document or a
reference. An **open member** is a member with no decision that passed and no rejected decision
of a `corroborate` proposer. A **blank line** is a line that holds only whitespace.

1. The **places** of a value are spans of its text. For a number or an integer, they are the
   number tokens (§4.1) of its evidence item that give the value at step 10. For a string, they
   are the occurrences of the value in its evidence item, where a whitespace run matches any
   whitespace run (#140). Otherwise the place is the span of its evidence item. Most values have
   one place (#822, #824).
2. The **row** of a record is the one line of its text that holds each place of each value of the
   record. A line goes from the line break before it, or the start of the text, to the line break
   after it, or the end of the text.
3. The **slots** of a line with a tab are the texts between its tabs: slot 0 is the text before
   the first tab, and a slot can be empty. The slots of a line with no tab are the text before its
   first cell, then each cell. A **cell** is a number token (§4.1) or a lone dash (§4.5, rule 5).
   Such a line has no slots when a character that is not whitespace lies between two cells or
   after the last cell. A place is in a slot when it lies wholly in that slot.
4. The **sibling rows** of a row are the rows of the other records of the same record field in
   the same text, with the same number of slots as the row, and with no blank line between the
   two lines. In a sibling row, each value of a member that has one place gives the index of the
   slot that holds its place. A value with two or more places gives no index. The **column** of a
   member is that index when one or more values give an index and all give the same one.
5. When no value of a sibling row gives an index for a member, the gate reads the **header**:
   the nearest line above the row, with no blank line between, that has the same number of slots
   and names two or more members. A line **names** a member at slot k when slot k is the one slot
   of the line that holds a mention of an alias of the member, matched as key mentions are
   (§4.5), and slot k holds no mention of an alias of another member. The column of the member is
   then k. Otherwise the column is not known. The gate never reads the order of the members in
   the schema.
6. A value with two or more places has its **place** in the slot of the known column of its
   member: the one of its places that lies in that slot. So a value that repeats across the cells
   of its evidence item is read at its own cell (#824).
7. The check stops, and the record does not change, when the row is not found, when a place is
   not wholly in one slot, when a value of the record is not in the slot of the known column of
   its member, or when a value with two or more places has no known column or has not exactly one
   place in the slot of that column.
8. An open member with a known column k is **unread** when slot k of the row holds a character
   that is not whitespace, and no value of the record has its place in slot k. The record then
   gets `RECORD_MEMBER_UNREAD`, and the record line gives the member `unread` (§5).

An empty slot, a row or a column that the gate cannot find, a slot that the gate cannot tell
from a slot of another member, and a member that the source gives in prose give no code. So a
null member says that the source has no text at its place, or that the gate could not find the
place. A dash, `n/a` or a footnote mark in the slot is text, so its record goes to review.

The checks of the document set (§4.13, step 15) can add `SET_REPLACES_NOTHING`,
`SET_DUPLICATE` and `SET_CONFLICT`, in this order, after the codes above. The record
**outcome** is then:

1. `rejected` when its codes hold `RECORD_MEMBER_MISSING`.
2. Otherwise `needs_verification` when it has a code, or a decision that passed is
   `needs_verification`.
3. Otherwise `admitted`.

So a record is admitted only when each required member has an admitted value, each value
that passed is admitted, no candidate of a `corroborate` proposer at a member is rejected, and no
null member is unread. With `rejected_member`, also no null member has a rejected candidate. After step 15, each decision that passed, of a record that is not
admitted, gets the flag `RECORD_NOT_ADMITTED` (§3.3). So a value of an incomplete or doubtful
record never stays admitted alone.

**What an admitted record says (#709).** This paragraph changes no decision. Each member value
of an admitted record that is not null passed the checks of its member field. A null member
says that no value of that member passed, and that the gate found no text at its place in the row
(spec 1.0, #820). When the gate cannot find the row or the column, a null member does not say
that the cell in the source is empty.
The gate checks each member value alone. It does not check that the member values of one record
come from the same row. The gate reads only the records that the candidates name. So it does not
check that the records are all the rows of a table. An app that needs the whole table, or an empty cell, gets that from
the structure of the table, or sends the table to review (#736). With a `corroborate`
proposer that reads the structure, a cell with text that has no value goes to review
(`NOT_CORROBORATED` and `RECORD_MEMBER_REJECTED`).

### 4.13 Document sets (step 15)

A **document set** (#613) is the document and the later documents that amend it, such as a price
list and its corrigendum. The document has the position 0. A reference (§2.1) with the member
`set` is a later document of the set at that position. `set` is an integer from 1 to 1,000,000.
No two references have the same `set`. A reference without `set` is not in the set. The packet
is invalid when `set` breaks these rules.

```json
{"id": "corrigendum-1", "text": "Corrigendum. Item B-200: the unit price is $14.00.", "set": 1}
```

The schema member `checks` is a list of **checks** across the documents of the set:

```json
{"checks": [{"id": "corrigendum", "check": "replace", "field": "items", "member": "code"},
            {"id": "one_code", "check": "unique", "field": "items", "member": "code"}]}
```

A check is an object with only these members:

- `id`: a non-blank string. No two checks have the same `id`.
- `check`: `replace`, `unique` or `agree`. The list of kinds is closed.
- `field`: the name of a `record` field of the schema.
- `member`: the name of a required member of that field.
- `compare`: only and always on `agree`. A non-empty list of member names of the field, with no
  member two times, and not `member`.

The packet is also invalid when `checks` is not a list. After defaults, the checks are as given.
A schema with no checks, or with an empty list, has no `checks` member after defaults, so its
digest does not change.

Step 15 reads the **set records** of each check: the records of its field that are not rejected
(§4.12), whose text is the document or a reference in the set, and whose value of `member` is
not null. The position of a set record is the position of its text. Two set records **match**
when they have the same value of `member`.

1. Each `replace` check runs first. A set record is **replaced** when a set record at a higher
   position matches it. A set record at a position above 0 that matches no set record at a lower
   position gets `SET_REPLACES_NOTHING`: the later document changes a record that the set does
   not have.
2. Each `unique` check then reads the set records that no `replace` check of the same field
   replaced. Two or more of them that match each get `SET_DUPLICATE`.
3. Each `agree` check reads the same set records. A group of matching set records at two or more
   positions fails when one `compare` member has two different values that are not null. Each record of
   the group gets `SET_CONFLICT`.

A replaced record keeps its outcome: it is a true record of its document. The receipt shows it
with `replaced` true (§5). The checks never read the text, and a check that holds admits
nothing.

With the price list "B-200 Bracket $12.50" in the document and the corrigendum above at `set` 1,
the corrigendum record of `B-200` replaces the price list record, and `one_code` holds. Without
the `replace` check, the two records match, and each gets `SET_DUPLICATE`.

### 4.14 Source pins

A **pin** (#616) records where the bytes of the document came from. It changes no decision. The
receipt holds it, so each admitted fact shows the copy of the source that it was read from.

A pin is one JSON object in format 1:

```json
{"groundgate_pin": 1, "source_sha256": "sha256:...",
 "url": "https://example.org/standard.pdf", "retrieved": "2026-11-09",
 "edition": "2024 revision 2", "origin": "fetched", "label": null}
```

| Member | Meaning |
|---|---|
| `groundgate_pin` | The pin format, `1`. |
| `source_sha256` | `sha256:` and the 64 lowercase hex digits of SHA-256 over the bytes of the source file. |
| `url` | Optional. Null, or the URL of the source. |
| `retrieved` | The day that the bytes were retrieved or supplied, as `YYYY-MM-DD`. |
| `edition` | Optional. Null, or an edition marker of the source, for example `2024 revision 2`. |
| `origin` | `fetched`, when a tool got the bytes from `url`, or `supplied`, when a person supplied the copy. |
| `label` | Optional. Null, or a label of a supplied copy that is not the official copy, for example `unofficial copy`. |

After defaults, `url`, `edition` and `label` are null.

The packet is invalid when its pin fails one of these checks:

| Check | The packet is invalid with |
|---|---|
| S1 closed format | a pin that is not an object, a member that the format does not list, a `groundgate_pin` other than the integer `1`, or no `source_sha256`, `retrieved` or `origin` |
| S2 digest | a `source_sha256` that is not `sha256:` and 64 lowercase hex digits |
| S3 day | a `retrieved` that is not a real day as `YYYY-MM-DD` |
| S4 origin | an `origin` other than `fetched` or `supplied` |
| S5 texts | a `url` that is not null or a non-blank string of at most 2,048 characters; an `edition` or a `label` that is not null or a non-blank string of at most 200 characters; a `fetched` pin with a null `url`; a `fetched` pin with a `label` |
| S6 document source | a packet that gives a document source (§2.1) and a pin whose `url` is not equal to it |

groundgate checks only the form of the pin. It does not read the source bytes, so it does not
check `source_sha256` against them. A store that holds the bytes can do that check.

Starting with release 1.1.0, `groundgate store check` compares a non-null `edition` marker
with the `text@1` of each reading of the packet. It puts the marker and the reading text in
NFC (§5.2). For both texts, it replaces each whitespace run with one space, removes
spaces at the two ends, and uses the case fold of §4. Starting with release 1.5.0, each dash of
§4.5 then counts as `-` in both texts (#942). If the result for the marker does not
occur in the result for the reading text, the check reports `edition_marker_missing`. The
edition check skips a packet with no reading or a null `edition`. It skips a reading if
`forget` removed its text. This check is a store check, not a rule of a decision. It changes
no receipt and no conformance vector, and the spec version stays 1.0. An implementation
that keeps no store does not give it.

The digest of a pin is

`pin_sha256 = "sha256:" + hex(SHA-256("groundgate-pin/1:" + JCS(pin)))`

where `pin` is the pin after defaults. So another URL, day, edition, origin, label or source
digest gives another pin digest. The prefix names the pin format.

An implementation that reads pins also gives the receipt `pin` member of each vector under
`conformance/pins/`, and refuses every packet there that expects an error.

### 4.15 Places and locators

**Places** (#614) give the page and the box of each word of the document, as a reader of a PDF
gives them, also after OCR. With places, the receipt gives a **locator** for each decision, so a
reviewer or an app can show the exact place on the page. Places change no outcome and no code,
with one exception: the flag `PASSAGE_NOT_READ` of a passage in a reading that is not complete
(§4.17).

Places are a list. Each entry is a list of 7 integers:

`[start, end, page, x0, y0, x1, y1]`

| Member | Meaning |
|---|---|
| `start`, `end` | The span of the word in the document: UTF-8 byte offsets, as a span of §2.2. |
| `page` | The page number, from 1 to 1,000,000. |
| `x0`, `y0`, `x1`, `y1` | The box of the word on the page, in hundredths of a PDF point, from the top left corner of the page. `x0` is at most `x1`, and `y0` is at most `y1`. Each is from 0 to 2^31 - 1. |

A coordinate is an integer, never a number with a fraction: 72.5 points is `7250`. The list is
in text order with no overlap: each entry starts at or after the end of the entry before it. It
has at most 2,000,000 entries. A list that is empty is valid.

The packet is invalid when its places are not a list, have more than 2,000,000 entries, or have
an entry that is not a list of exactly 7 integers, whose span is not a valid span of the
document, that starts before the end of the entry before it, whose page is not from 1 to
1,000,000, or whose box breaks a rule of the table. A boolean is not an integer.

`places_sha256` is the digest (§6) of kind `places` over `{"places": <list>}`.

**The locator** of a decision is `{"page": p, "box": [x0, y0, x1, y1]}`, or null. A decision has
a locator that is not null when its `source` is `document`, its `evidence` is not null, and one
or more entries share a byte with the evidence span. Then:

1. `page` is the page of the first of those entries, in list order.
2. `box` covers each of those entries that is on that page: the lowest `x0`, the lowest `y0`,
   the highest `x1` and the highest `y1`.

So a value that goes over a line break gets one box that covers both lines. A value that goes
over a page break gets the box of its words on the first page. A decision of a reference or of
an outside source has a null locator, because the places are of the document.

An implementation that reads places also gives the `locator` of each decision and the
`places_sha256` of each vector under `conformance/places/`, and refuses every packet there that
expects an error. A vector there can also have a `completeness` and an `outline`.

### 4.16 Completeness of a reading

**Completeness** (#615) is the statement of a reader about its reading: the text is all of the
source, or parts of the source gave no text. A partial reading must not look complete. The gate
cannot see the source, so it does not make this statement. It checks the form, keeps the
statement in the receipt, and uses it at step 9a and for the flag of a passage (§4.17).

```json
{"status": "partial", "missing": [{"page": 7, "reason": "ocr_off"},
                                  {"page": 8, "reason": "ocr_off"}]}
```

| Member | Meaning |
|---|---|
| `status` | `complete`, `partial` or `no_text`. |
| `missing` | The pages of the source that gave no text: a list of `{"page": n, "reason": r}`, in page order. |
| `audited` | Optional (#879). The pages whose text layer the reader compared with OCR of the page image: a list of page numbers, in page order. |

`page` is an integer from 1 to 1,000,000, and each page is higher than the page before it. A
boolean is not an integer. `reason` is one of:

| Reason | Meaning |
|---|---|
| `ocr_off` | The page has no text layer and has an image, and OCR was off. |
| `ocr_no_text` | OCR read the page and found no text. |
| `no_text_layer` | The page has marks, and it has no text layer and no image. |

A page with no marks is a blank page, and it is not missing. A selection of pages is an option
of the reading. It does not make the reading partial.

The status follows from the document and from `missing`:

1. `no_text`: the document is empty after whitespace normalisation (§4.4). `missing` can be
   empty, as for a text file with no text.
2. `partial`: the document is not empty, and `missing` has one or more entries.
3. `complete`: the document is not empty, and `missing` is empty.

**The audit of the text layer (#879).** A text layer can give other characters than the page
shows. A reader can compare the two, and it gives each word that does not agree as a doubt span
(§2.1) with the confidence 0. Then `audited` lists each page that it compared, so the receipt
shows that the audit ran, also when no word is in doubt. The list is empty when the audit was on
and no page had a text layer. Without the member, the reader compared no page. `audited` changes
no decision: only the doubt spans do. A page of `audited` gave text, so it is not in `missing`.

The packet is invalid when its completeness is not an object with `status`, `missing`, optionally
`audited`, and no other member, the status is not one of the three, `missing` is not a list, an
entry is not an object with exactly `page` and `reason`, a page or a reason breaks the rules above,
`audited` is not a list of pages that follows the same rules, a page is in both lists, or the status
is not the status that rules 1 to 3 give.

At step 9a, a quote of the document that does not occur gets `SOURCE_NOT_READ` when the status
is `partial` or `no_text`: the reason can be the reading and not the extractor. A quote of a
reference keeps `QUOTE_NOT_FOUND`, because the completeness is of the document. A packet with
no completeness, or with `complete`, keeps `QUOTE_NOT_FOUND`.

### 4.17 Passages

A `passage` field (#638) holds a citable section of the document: a heading and the text under
it, up to the next heading that is not below it. The gate admits a passage only when the cited
span is exactly that section. The value of the candidate is the **label** of the section, such
as `4.2`.

```json
{"fields": {"section": {"type": "passage", "multiple": true}}}
```

A passage field has only `type`, `required`, `multiple`, `description` and `label_any_dash`
(§2.3). The packet is
invalid when a passage field has `formats` or `template`, or has `unit`, a bound, `keys`,
`aliases`, `columns` or `markers` with a value that is not null, or has a `comparator` that is
not `eq`. Null and `eq` are the defaults that the schema with defaults has (§2.3), so that schema
stays valid. The packet is also invalid when a passage field is a member of a record (§4.12)
or a field of a relation (§3.4).

**The outline.** The gate does not find headings in the text. A reader gives them in the packet
member `outline`, a list with one entry for each heading:

`{"start": s, "end": e, "level": n}`

`start` and `end` are a valid span of the document (§2.2): the text of the heading. `level` is
an integer from 1 to 6, and 1 is the highest level. A boolean is not an integer. The list is in
text order with no overlap: each entry starts at or after the end of the entry before it. It
has at most 1,000,000 entries. The packet is invalid when the outline is not a list, has more
entries, or has an entry that is not an object with exactly these three members or that breaks
one of these rules. These are the `heading` nodes of `document@1`. `outline_sha256` is the
digest (§6) of kind `outline` over `{"outline": <list>}`.

**The section** of a heading starts at the start of the heading. Its limit is the start of the
next entry of the outline whose level is the same or a lower number, or the end of the document
when there is no such entry. The section ends at the last character before the limit that is
not whitespace. So the headings below a heading, and their text, are in its section.

**The checks.** The candidate passes steps 1 to 9 as a `string` field does: the value is a
string that is not blank, and its canonical form is the value after whitespace normalisation
(§4.4). A passage candidate with no value item is rejected with `NO_EVIDENCE`, also when it has
an outside item: no policy admits a passage from an outside source. Then these checks run in
order, and the first that fails rejects the candidate:

| Code | Rejects when |
|---|---|
| `PASSAGE_NOT_AT_HEADING` | The value item has no offsets, or it is from a reference, or its span does not start at the `start` of an entry of the outline. A packet with no outline has no entry. |
| `PASSAGE_LABEL_MISMATCH` | The heading at the start of the span does not have the label (below). |
| `PASSAGE_CUT_SHORT` | The span ends before the end of the section. |
| `PASSAGE_OVERRUN` | The span ends after the end of the section. |

**The label.** Split the text of the heading and the value at whitespace into words. From each
word, remove each `§` and `(` at its start and each `.`, `:` and `)` at its end, then drop a
word that is empty. Fold each letter (§4). The heading has the label when the value has one or
more words, and the words of the value are equal, in order, to the words of the heading that
start at its first word or at its second word. So `4.2` is the label of the headings
`4.2 Fees`, `Section 4.2. Fees` and `§4.2 Fees`. It is not the label of `4.2.1 Late fees` or
`14.2 Fees`, and `Fees` is not the label of `Article 2 Fees`.

**The dashes of a label (groundgate 1.5.0, #942).** Two printed forms of one source can use two dash
characters for the same label. When the field has `label_any_dash` `true` (§2.3), each dash of §4.5
in a word of the value or of the heading counts as `-` in the compare above. The words are the
same words as without the member: the split and the removal of the marks come first. So `N-P` is the
label of a heading that prints `N–P` with an en dash, and `4-6` is the label of a heading that
prints the range `4–6`. The minus sign `−` (U+2212) and the em dash `—` (U+2014) match only
themselves. The rule of §4.5 for a dash before a line break does not apply. The value in the
decision keeps the dash of the candidate. Without the member, each dash matches only itself.

Items with a role, `search_region`, re-anchoring and the role checks of §4.6 do not apply to a
passage, and its decision has no parts. If the value item has a `text` that is not exactly the
text of the span, code point by code point, the decision gets the flag `NON_VERBATIM_EVIDENCE`.
`LOW_CONFIDENCE`, `READ_DOUBT` and `CONFLICTING_CANDIDATES` apply as for each field.

**A reading that is not complete (#672).** A page that gave no text has no words in the
document. So a section can have a part on that page, and the span does not show it. When the
packet has a completeness (§4.16) whose status is not `complete`, a passage that passes the
four checks gets the flag `PASSAGE_NOT_READ` if a page that was not read can be in its section.
The places of the packet (§4.15) answer this:

1. The packet has no places, or no entry of the places shares a byte with the span. Then the
   gate cannot find the pages of the section, and the passage gets the flag.
2. Else `first` is the page of the first entry, in list order, that shares a byte with the
   span. `next` is the page of the first entry that starts at or after the end of the span, if
   there is such an entry. The passage gets the flag when a page of `missing` is higher than
   `first` and, if there is a `next`, lower than `next`.

So a section that starts on page 1 and continues on page 3 gets the flag when page 2 is in
`missing`. The last section of the document gets the flag when a page after its first page is
in `missing`. A section on one page whose next heading is on that page gets no flag. This rule
rejects no passage: the flag sends it to review, where a person compares the section with the
source. A packet with no completeness, or with `complete`, gets no flag from this rule.

**The receipt.** The `evidence` of the decision is the span of the passage. Each decision of a
passage field also has the member `passage_sha256`: the digest (§6) of kind `passage` over
`{"text": <the text of the span>}` when the outcome is not `rejected`, else null.

**What an admitted passage says (#709).** This paragraph changes no decision. An admitted
passage is the span from its heading to the end of its section, and the outline gives the
sections. The gate checks the start, the label and the end of the span. It does not check the
text between them. So a note, a citation or other text that the outline does not mark as a
heading is in the passage. To end a section before such text, the reader gives an outline entry
at the start of that text (#735).

### 4.18 Blind audit sample

A **blind audit** (#643) labels a random sample of the documents that the gate decided with a
profile (§4.10). The labeler gets the document and the field, and never the proposed value. Only
a blind audit label and a gold set label count for the bound of a route. A review answer and the
decision of an outside approver are not labels, because that person saw the proposal. This
section changes no decision.

**The audit log** (format 1) is a UTF-8 text file with one canonical JSON object (§6) on each
line, in the order in which the app wrote the lines. Each line ends with a line feed. An entry
is one of two kinds:

```json
{"entry": "document", "document": "inv-0007", "profile": "sha256:...", "items": 4}
{"entry": "rate", "profile": "sha256:...", "rate": "0.02"}
```

- A document entry says that the gate decided the document `document` with the profile whose
  digest is `profile` (§4.10). `items` is the count of the admitted values of its receipt, an
  integer in [0, 2^53 - 1]. Two admitted decisions with one field, one key and one value are one
  admitted value. A document name starts with a letter or a digit, and then has only letters,
  digits, `.`, `_` and `-`, at most 128 characters. A name has one document entry only.
- A rate entry sets the audit rate of the profile digest `profile` from its line on. `rate` is
  `"0.1"` or `"0.02"`.

The log is invalid with a line that is not canonical JSON, an entry that is not an object, a
member that its kind does not list, a member that is missing or has another form, or a second
document entry for one name. A profile digest is `sha256:` and 64 lowercase hex digits. An
invalid log gives no pick.

**The pick.** The inputs are a seed, which is a string, and the audit log. For each profile
digest the pick keeps a rate, at first `0.1`, and a count of picked items, at first 0. A new
profile version has a new digest, so it starts again at `0.1` with no picked item. The pick
reads the entries in log order:

1. A rate entry sets the rate of its digest.
2. A document entry is picked with the reason `minimum` when the count of picked items of its
   digest is less than 30.
3. If not, it is picked with the reason `rate` when H / 2^64 is less than the rate of its
   digest. H is the first 8 bytes, as a big-endian integer, of SHA-256 over
   `groundgate-blind-audit/1:` and the canonical JSON of `[seed, profile, document]`. The
   comparison is in integers: with the rate n / 10^d, the entry is picked when
   H · 10^d < n · 2^64.
4. A picked document adds its `items` to the count of picked items of its digest.

The pick is the list of the picked documents in log order, each as
`{"document", "profile", "rate", "reason"}`, with the rate of the digest at that entry. It is a
function of the seed and the log only, so a replay gives the same documents. A pick is a whole
document: each field of it gets a task.

**The audit task** of a picked document is one object for each field of the schema of the
profile that is not a member field of a record (§4.12), and for a field with `keys`, one for
each key. The tasks are in code point order of the field, then of the key.

```json
{"groundgate_audit_task": 1, "document": "inv-0007", "profile": "sha256:...",
 "field": "total", "key": null}
```

A task has these members only. It gives no value, no unit, no evidence, no candidate and no
outcome, and it is the same for a field with an admitted value and a field with none.

**The audit label** (format 1) is the answer of one labeler to one task:

```json
{"groundgate_audit_label": 1, "document": "inv-0007", "profile": "sha256:...",
 "field": "total", "key": null, "value": "90", "labeler": "ana", "date": "2026-11-15"}
```

`value` is the right value in the canonical form of the receipt `value`, as a string, or null
when the document has no value for the field. `labeler` is an NFC string with a character that
is not a space. `date` is a real day as `YYYY-MM-DD`. A record is invalid with a member that
this format does not list, a member that is missing, or a member with another form. So a
review answer or the decision of an approver is not an audit label. A label file has one
canonical JSON label on each line, as the audit log has its entries. The last label of one
document, field and key counts.

**The label tasks in a store.** The review step (§4.20) asks the audit tasks of a picked
document as label tasks. A label task is a `task@1` of the packet of the document with the
mode `audit` and a slot with no decision (docs/design/review.md §5.5). It has no choice, no
code and no place. So it is the same for a field with an admitted value and a field with none,
and no other task has this form. The packet does not name the profile, so the profile must
decide the text and the candidates of the packet to the decisions of the packet receipt, and
give the log entry of the document. A label task takes the verdicts `correct`, `not_in_document`
and `unsure`. For a closed set field, `correct` names one option of the field (§4.20, #696). Its
answer settles no slot and changes no decision and no receipt. The last answer of each reviewer
gives one audit label:

- `correct`: `value` is the canonical value of the decision of the correction. The gate decides
  the correction with no other candidate of the packet. A correction that the gate rejects, or
  that has a code that the answer does not keep, gives no label.
- `not_in_document`: `value` is null.
- `unsure`: no label.

`labeler` is the reviewer, `date` is the UTC day of the answer `time`, and `profile` is the
digest of the log entry. When two reviewers give different values, the task gets no label. An
answer of the review step stays a suggestion: only this mapping makes a label of it. The
answers own the labels of their tasks. `groundgate calibrate audit labels` takes out a label of
a label task that the current answers do not give, and keeps the other labels of the file.

A label counts for a measure of a profile only when its `profile` is the digest of that
profile, and its document is in the pick of the seed and the log. A label with another profile
digest does not count. A label of a document that is not in the pick, or whose digest is not
the digest of the log entry of its document, stops the measure.

A document text counts one time in a measure. A labelled audit document does not count when its
text is the text of a gold set document of the measure, or the text of a labelled audit
document that comes before it in the log.

**The rate rule.** A measure of a profile version decides each labelled document with that
profile version, as its digest names it in the log. It does not decide them with a profile that
the measure changes, for example a draft with another clear threshold. The measure gives each
route (§4.10) its count of admitted values with a label, its count of admitted values with no
label, its bound and its status, from the gold set labels and the audit labels together. After
the measure, the rate of the profile digest is `0.02` when all of these hold:

- the audit labels of the measure cover 30 or more admitted values;
- one or more routes have an admitted value;
- each route with an admitted value has a label for each of its admitted values, and a bound
  below the target. A route whose admitted values all have no label is such a route, and it
  does not pass.

If not, the rate is `0.1`. The app writes the result to the log as a rate entry. So the rate
decreases to 2% while the bound of each route stays below the target, and it increases again to
10% when a bound passes the target or the profile version changes.

The vectors in `conformance/audit/` give the pick of a seed and a log, the tasks of a document,
valid and invalid labels and logs, the labels of the answers to a label task, and the rate of a
measure.

### 4.19 Calibration events

A **calibration event** (#642) records one decision of an outside approver about one fact that
the gate admitted with a profile (§4.10): an approval, a rejection or a correction. An approver
is a person or a program outside groundgate that sees the exported facts (§5.1, §5.2). This
section changes no decision.

An event is a suggestion only. The approver saw the proposed value, so an event is not a label
and never counts for the bound of a route (§4.18). A tool can propose a draft change of a
profile from events. A person or a policy accepts or refuses each draft.

**The event** (format 1) is one object:

```json
{"groundgate_calibration_event": 1, "decision": "correct", "profile": "sha256:...",
 "packet_sha256": "sha256:...", "receipt_sha256": "sha256:...", "fact_sha256": "sha256:...",
 "field": "total", "key": null, "value": "90", "corrected": "95", "actor": "person",
 "origin": {"system": "approvals", "id": "d-0001"}, "date": "2026-11-15"}
```

| Member | Meaning |
|---|---|
| `groundgate_calibration_event` | The event format, the integer `1`. |
| `decision` | `approve`, `reject` or `correct`. |
| `profile` | The digest of the profile version of the facts (§4.10): the `profile.sha256` of the receipt (§5), when it has one. |
| `packet_sha256` | The `packet@1` store key of the export (§5.1). |
| `receipt_sha256` | The `citation.receipt_sha256` of the fact. |
| `fact_sha256` | The digest (§6) of kind `fact` over the fact object of the export, as it is. |
| `field`, `key` | The field and the key of the fact. `key` is null for a field with no keys. |
| `value` | The value of the fact, as the export gives it. |
| `corrected` | The right value in the canonical form of the receipt `value`, for `correct`, or null if the right value is null. Null for `approve` and `reject`. |
| `actor` | `person` or `program`: the kind of the approver that decided. |
| `origin` | `{"system", "id"}`: the name of the approver system and the id of the decision in it. |
| `date` | The day of the decision, a real day as `YYYY-MM-DD`, or null if the approver system does not give the day. |

A digest is `sha256:` and 64 lowercase hex digits. `field` is a string with one or more
characters. `key` is null or a string with one or more characters. `value` is a string.
`corrected` is null or a string for `correct`. A string has at most 65536 characters and is not
equal to `value`. `corrected` is null for the other decisions. `system` and `id` are NFC strings with a character that is not a space, with at most
128 and 256 characters. An event is invalid with a member that this format does not list, a
member that is missing, or a member with another form. A string with a lone surrogate (an
escape from `\ud800` to `\udfff` with no pair) has no UTF-8 form, so it makes the event invalid.
An event is invalid if its canonical JSON with a null `corrected` has more than 64 KiB. So an
event has at most 64 KiB and the canonical JSON of 65536 characters, at most 448 KiB in all.

groundgate checks the form of the digests only. The fact digest names the fact that the approver
saw. A replay of the packet (§5.1) gives the fact again.

**The events log.** A store (docs/design/store.md) keeps the events of one profile digest in one
log, the `events` log of that digest. Each record of the log is an event and the chain members
of the store. A record whose `profile` is not the digest of its log, or that is not an event
without its chain members, makes the log invalid. The first event with an `origin` counts. A
later event with the same `origin` is a copy, and it does not count.

The vectors in `conformance/events/` give valid and invalid events, and the events of one log
that count.

### 4.20 Review API

The **review API** (#649) gives the review step over HTTP. A program reads the open tasks of a
store and writes answers, as a person does on the review page (docs/design/review.md). The
formats `task@1` and `answer@2` are those of that design. This section changes no decision and
no receipt.

**Version and compatibility.** The API is `groundgate-review/1`. Each path starts with `/v1/`,
and each JSON response has the member `"api": "groundgate-review/1"`. A later release of
version 1 can add an operation, a member of a response, a request member that a client can
leave out, and an error code. It does not remove or rename an operation, a member or an error
code, and it does not change the type or the meaning of one. Such a change is version 2, under
`/v2/`. So a client ignores a response member that it does not know, and it reads an error code
that it does not know by its HTTP status.

The service keeps no state outside the store. It reads the store again for each request.
An answer request can append one answer record. Its start values are the store, a
`review-policy@1` object for `agree` and the leads, and the issuers or the static token. It also
makes one random key at its start, for the task IDs below. The key is in memory only.

**The claim.** Each request has one header `Authorization: Bearer <claim>`, with one space. A
claim is three parts with `.` between them: a header, a payload and a signature, each in
base64url (RFC 4648 §5) with no `=`. The header and the payload are JSON objects in UTF-8. The
signature is HMAC-SHA-256 over the ASCII bytes of the first two parts and the `.` between them,
with the secret of the issuer. This is the JWS compact form of RFC 7515 with `HS256`.

The service has a list of issuers. Each issuer has a name and a secret of 32 bytes or more.
`now` is the time of the service in whole seconds since 1970-01-01T00:00:00Z. The check goes in
this order, and the first step that fails gives the error:

1. A request with no `Authorization` header gives `no_claim`.
2. These give `bad_claim`: two `Authorization` headers; a value that is not `Bearer`, one
   space and the claim; a claim of more than 4096 bytes; a claim that does not have three
   parts; a part that is empty or is not base64url with no `=`; a header or a payload that is
   not a JSON object; a header whose `alg` is not `HS256`; a header with a member other than
   `alg` and `typ`; a `typ` other than `JWT`.
3. An `iss` that is not the name of an issuer of the service gives `unknown_issuer`.
4. A signature that is not the signature of step 2 with the secret of that issuer gives
   `bad_claim`. The comparison takes the same time for each signature.
5. An `aud` other than the string `groundgate-review` gives `bad_claim`.
6. An `exp` that is not an integer gives `bad_claim`. An `exp` of `now` or less gives
   `expired_claim`.
7. An `nbf` that is not an integer, or that is more than `now`, gives `bad_claim`. A claim can
   leave `nbf` out.
8. `sub` is the **actor**. A `sub` that is not a string in NFC of 1 to 128 characters with a
   character that is not a space gives `bad_claim`. So does a `sub` with a lone surrogate.

The check ignores each other member of the payload. An integer is a JSON number with no
fraction and no exponent. The service keeps no list of the claims that it saw, so a claim is
good for each request until its `exp`. The issuer chooses a short time.

**The static token.** For a local run, a service can have one static token in place of the
issuers. The token has 32 to 512 characters from `A` to `Z`, `a` to `z`, `0` to `9`, `-`, `.`,
`_` and `~`. The request sends it as `Authorization: Bearer <token>`. Step 1 applies. Two
headers, or a value that is not `Bearer`, one space and the token, give `bad_claim`. The actor
is the reviewer name that the person gave at the start. Such a service is for one local user:
each holder of the token answers as that name.

**Requests.** The service binds to `127.0.0.1` only. It checks each request in this order: the
`Host` header, the claim, the path, the method, and then the query or the body. A `Host` other
than `127.0.0.1:<port>` gives `wrong_host`. So a request with no claim gets no data and no
word on a path. A POST has `Content-Type: application/json`, a `Content-Length` of digits only,
and a body of at most 65536 bytes that is one JSON object. The service checks them in this
order. A task ID in a path is `task:` and 64 lowercase hex digits, as it is, with no percent
escape. Only the list takes a query. A query on another path gives `bad_request`.

**Errors.** An error is a response with the HTTP status of its code and this body:

```json
{"api": "groundgate-review/1", "error": {"code": "expired_claim", "message": "the claim expired"}}
```

`message` is text for a person, and a release can change it. `correction_rejected` and
`codes_not_kept` add `codes` to the error object, a list of reason codes. A response with status
401 has the header `WWW-Authenticate: Bearer`, and a response with status 405 has `Allow`.

| Code | Status | Cause |
|---|---|---|
| `wrong_host` | 421 | The `Host` header is not `127.0.0.1:<port>`. |
| `no_claim` | 401 | The request has no `Authorization` header. |
| `bad_claim` | 401 | The claim or the static token fails a step above. |
| `unknown_issuer` | 401 | The service does not have the issuer of the claim. |
| `expired_claim` | 401 | The claim is past its `exp`. |
| `not_found` | 404 | No operation has this path, or the ID names no task of the API. |
| `not_assigned` | 403 | The task is a task of the API, but not in the group of the actor. |
| `method_not_allowed` | 405 | The path has an operation, but not for this method. |
| `bad_request` | 400 | The query, the cursor or the body does not have the form of the operation. |
| `unsupported_media_type` | 415 | The body of a POST is not `application/json`. |
| `length_required` | 411 | A POST has no `Content-Length` of digits only. |
| `body_too_large` | 413 | The body has more than 65536 bytes. |
| `bad_answer` | 400 | The answer breaks its task. |
| `correction_rejected` | 409 | The gate rejects the correction. `codes` has its codes. |
| `codes_not_kept` | 409 | The correction has a code that `codes_kept` does not have. `codes` lists each one. |
| `parts_disagree` | 409 | The value does not agree with the scale or the sign in the text. |
| `log_refused` | 409 | The answer log cannot take the record, for example when another writer holds it. |
| `server_error` | 500 | The service failed. The response gives no store data. |

**The tasks of the API** are the `task@1` objects of the store that their packet gives, when
the receipt of the packet matches its inputs. A calibrate label task (docs/design/review.md
§11) is not a task of the API in version 1, and it gets no task ID.

A task with the mode `audit` is a **blind task**. The actor gets the document, the field and
the key, and never the proposed value (§4.18). No response gives its value, its unit, its
evidence, its places, its codes, its item or its question, and no response gives the outcome of
the gate for its slot. This applies before and after the answer.

A label task of the blind audit (§4.18) is a blind task of the API. It holds no decision, so it is the same for a field with an admitted value and a field
with none. Its answer is a label: it settles no slot, so it never makes a task of the review
group open or not open. `groundgate calibrate audit tasks` writes the label tasks of a packet
before its review tasks, as the order below requires.

**Groups.** The answer to a blind task is independent only when its actor gets nothing that
depends on the hidden candidates of the packet. The other tasks of a packet can give such data.
For example, a code of a choice of a review task can come from a relation (§3.4) with a hidden
candidate, and so can the outcome of the check of a correction. So the service gives each actor
one group of the tasks of a packet:

- Each blind task of the packet is a group with one task.
- The other tasks of the API of the packet are one group, the **review group**. A model text
  task is in the review group.

The **group of an actor** for a packet comes from the answer logs of the packet in the store:

1. If the answer log of the actor has a record for a task of the API of the packet, the group
   is the group of the task of the first such record.
2. If not, the group is the first blind task, in the order below, that has fewer than `agree`
   other actors with a record for it whose verdict is not `unsure`. `agree` is the member of
   the review policy of the service.
3. If no blind task agrees with step 2, the group is the review group.

The order of the blind tasks of a packet is the code point order of the field, then of the key
with null first, then a label task before another blind task, then of the task ID. A packet can
have a label task and an ordinary audit task for the same field and key. The ordinary audit task
exists only for an admitted value, so an actor who got it and then got the label task would know
that before the label. With the label task first, an actor gets the ordinary audit task only
after the label task has `agree` actors, and never gets the label task after it (#766).

The actor gets only the tasks of its group. The list gives no other task of the packet. A
request for another task of the API, for its document or for an answer to it, gives
`not_assigned`. The service compares the ID of the request with the ID of each task of the API
before it reads the group, as for `not_found`.

The steps read only the store, so the service keeps no other state. The rule holds after an
answer, and after a later answer that replaces it:

- The first record of the actor fixes the group. A log keeps each record, so a later record
  does not change the group.
- Before its first record, an actor can get another group at a later request, but only from a
  blind task to a blind task after it in the order, or to the review group. Step 2 counts
  records, and a log keeps each record, so the count never goes down. A blind task gives no
  data that depends on a hidden candidate, so a change from it takes no such data to the next
  group. With the same or a lower `agree`, an actor in the review group stays in that group.
- The service takes the lock of the answer log of the actor (§7) before it reads the group for
  an answer, and keeps it until the append. So two answers of one actor at the same time
  cannot go to two groups. The second one gives `log_refused`.
- If the service cannot read an answer log of the packet, the actor has no group for the
  packet at that request. The list gives no task of the packet, and each task of the API of
  the packet gives `not_assigned`. A read can see a torn last line while another writer
  appends (§9), and a log left out would remove the records of its actor from the count of
  step 2.

**The stored value of `agree`.** Before the service takes a request, it checks the recorded
value of `agree` in the store.

- With `--first-agree N`, `groundgate review api` records N only if the store has no
  record and N equals `agree` in the policy for this start. Otherwise, the service stops
  with an error. To make the first record on a store with an answer log, the operator
  must use this option and give the value that the store used before.
- Without `--first-agree`, if the store has no record and no answer log, the service
  records the policy value. If the store has an answer log and no record, the service
  stops with an error. The error says that the store has answers and no recorded `agree`.
- If the store has a record and the operator starts without `--first-agree`, the service
  records the new value if it is the same or lower. If the new value is higher, the service
  records it only when the store has no answer log. If an answer log stops the start, the
  error gives the recorded value and the new value.

These checks include empty answer logs. If the service cannot read or validate the record,
it stops with an error. If a start requires a check for answer logs and the service cannot
do the check, it stops with an error. A refused start makes no change to the record.

The store object has kind `review-api-state@1`. Its value is a JSON object with only the
member `agree`, an integer of 1 or more. In the folder store, `state/review-api` holds the
key of the current object as ASCII, with no line break. The service writes the object first
and replaces the key file in one step. The folder store permits one review API server at a
time. The server holds `state/review-api.lock` from before the check until it stops.
If a crash leaves this file in the store, the next start stops with an error.
Delete this file only when no review API server runs on this store.

To use a higher `agree` on a store with an answer log, start with a new store. This keeps the
old answers and their record of `agree` together. A task read writes no record. The service
cannot tell which actors already read the review group. A higher value could give those
actors a blind task of the same packet.

A new blind task of a packet could go to an actor who got the review group. So the review group
of a packet never comes before its blind tasks:

- `groundgate review tasks` writes each task with the mode `audit` before the other tasks. It
  writes no new task with the mode `audit` for a packet that has a task in the store with
  another mode. It stops with an error before a write. A new audit sample needs a new packet.
  Run one `review tasks` at a time for a packet.
- The service lists the objects of the store two times for each request. The second listing
  starts after the first one ends. The tasks of the API are the tasks of the first listing,
  and each task with the mode `audit` that only the second listing gives. A listing reads each
  object folder at a different time, so it can give a task without a task that the writer
  wrote before it. If the first listing gives a task of the review group, its blind tasks were
  in the store before the second listing started.

The cost is more actors. With `agree` 1, the first actor of a packet with one blind task gets
the blind task, and the next actor gets the review group. With a static token, the one actor
gets the blind tasks first. `review serve` gives each task, with the value of an audit task.

A task is **open** for an actor when it is in the group of the actor, the actor has no answer
to it, and, for a task that is not blind, no answer settles its slot under the review policy of
the service (docs/design/review.md §6). A blind task stays open until the actor answers it.
Whether an answer settles its slot comes from the resolution, and the resolution reads each
candidate.

**The check of a correction of a blind task** reads no other candidate of the packet. The
service runs the gate again for a correction (docs/design/review.md §6.2). For a correction of
a blind task, the `admit` call has only the candidate of the correction. As for each
correction, it leaves out the candidates of the slot of the task. It also leaves out every other
candidate of the packet, also the candidates of the review group. A candidate of a review task is hidden from an actor of a blind task, and a relation
(§3.4) can join it to the blind field. A failed correction writes no record, so an actor could
try a value again and again. Thus the outcome of the check depends on no hidden candidate, also
while `review tasks` has written only some of the tasks of a packet. Example: the text is
`Total 10. Total 20. Part 10. Part 20.`, the integer fields are `total` and `part`, the schema
has the relation `total = part`, and the task of `total` is blind. A correction of `total` with
the span of the first `10` gives 201 when the hidden value of `part` is 10, and also when it is
20. This is true when the task of `part` is blind, and also when it is a review task.

The resolution still reads each candidate (docs/design/review.md §6.2). So a correction of a
blind task that the API takes can count as no answer in the resolution, for example when the
relation fails with the hidden candidate. Then it removes the admitted value, as an answer that
does not count does (docs/design/review.md §6.3, point 7), and the slot stays open.

**No key of the store.** A key of the store is `sha256:` and the 64 hex digits of a hash of an
object. The object of a blind task holds the proposed value, and so does its packet. The key of
each other task of that packet is a hash over the packet key. With one of these keys, a person
could make the object for each guess of the value and compare the hashes, with no request. So
no response gives a key of the store, and none gives a hash over data of the store:

- Each task has a **task ID**: `task:` and the 64 lowercase hex digits of HMAC-SHA-256 over the
  ASCII bytes `groundgate-review-task/1:` and then the task key, with the random key of the
  service. The key has 32 bytes. A task ID is good only while that service runs.
- A task key is not a task ID. A path with a task key gives `not_found`, and a cursor or a body
  with a task key gives `bad_request`.
- The service does not look for the ID of a request in the store. It makes the ID of each task
  of the API and compares each one with the ID of the request. So each ID that names no task
  needs the same reads of the store, and the time of the response tells nothing of the store.
- The `body` of a task leaves out each member whose value is a key of the store, at each depth:
  its `packet`, and the `key` of the `model_text` of a model text task. A list item that is a
  key of the store is null.
- The response of an answer gives no packet key and no entry hash, and its `record` has no
  `task`.
- An error message gives no key of the store.

**No index of the receipt.** A `task@1` object names each choice by its `decision`, the index
of a decision in the receipt, and its `slot` lists these indexes. The receipt sorts its
decisions by `candidate_sha256` (§5). So the indexes of one task tell where each other candidate
of the packet is in that order, and the candidate of a blind task is one of them. A person
could test a guess of the proposed value against these indexes. So no response gives an index
of the receipt:

- The `slot` of a `body` has no `decisions`.
- Each choice of a `body` has `choice` in place of `decision`: the number of the choice in its
  task, from 1, in the order of the task.
- An answer names a choice by that number, and the service finds the decision.
- The `record` of an answer response has `choice` in place of `decision`.

**GET /v1/tasks** lists the open tasks of the actor. The order is the code point order of
`document`, then of the field, then of the key with null first, then of the task ID. The order uses
only members of the list. The query can have `limit`, an integer from 1 to 200 in digits only, and
`cursor`. Without `limit`, the limit is 50. A query member that is not one of these two, or that
occurs two times, gives `bad_request`.

```json
{"api": "groundgate-review/1", "actor": "ana",
 "tasks": [{"task": "task:...", "document": "inv-0007", "mode": "review", "field": "total",
            "key": null}],
 "next": null}
```

`task` is the task ID. `document` is the document id of the receipt (§5) as text for a person, or
an empty string. `next` is the cursor of the next page: a string when more open tasks come after
the last task of this page, and null if not. A client sends it back as it is, in `cursor`. The
cursor is the ID of the last task of the page, and the next page starts after that task in the
order. A cursor that is not the ID of a task of the API gives `bad_request`. A cursor can name a
task that is not in the group of the actor now, because the group of an actor with no record
can change between two pages. A task that gets an answer between two requests leaves the list,
and one walk never gives a task two times.

**GET /v1/tasks/{task}** gives one task of the group of the actor, open or not.

```json
{"api": "groundgate-review/1", "task": "task:...", "document": "inv-0007", "mode": "review",
 "field": "total", "key": null, "definition": "The total of the invoice.", "options": null,
 "answered": null, "body": {"format": "task@1", "...": "..."}, "statements": null}
```

`definition` is the description of the field in the schema, or null. `options` is the list of
the options of a closed set field (§2.3) in schema order, and null for each other field. A blind
task gives it too. The list comes from the schema, not from a candidate, so it tells nothing of
the proposed value. One case is different (#769). An audit task with a decision is only for an
admitted value, and for a closed set field with one option the gate can admit only that
option. So that task and its options together tell the value. `review tasks` makes no audit
task for such a field. A store of an earlier release can have one. The service still gives that
task, because the first record of an actor fixes its group, and a task that leaves the API
would give that actor a second blind task of the packet. A label task of the blind audit
(§4.18) for such a field stays a task of the API. It has no decision, so it is the same for a
field with an admitted value and a field with none. `answered` is the verdict of
the latest answer of the actor to this task, or null. `body` is the `task@1` object of the store
without each key of the store and each index of the receipt, with its question, its choices, its
evidence and its places. For a blind task, `body` is null.

Each choice of a `body` also has `source` and `ref`, from its decision in the receipt (§5).
`source` is `document` when the `evidence` of the choice is a span of the document. It is
`reference` when the evidence is a span of a reference of the packet, and `ref` is then the id
of that reference. If not, `ref` is null. A client reads the `evidence` span against the
document text only when `source` is `document`: the same offsets of the document are other text
for a `reference` choice. The document response gives the text of each reference that a choice
cites (see below).

`statements` is null, except for a model text task (docs/design/review.md §7). Such a task holds
no model text, so the response gives each statement of its `model-text@1` input, in order:

```json
{"text": "Revenue was $4.2 million.", "cites": [{"start": 18120, "end": 18160}]}
```

`text` is the text of the statement. `cites` holds each span of the document that the statement
cites, and it can be empty.

**GET /v1/tasks/{task}/document** gives the text of the document of the task. Each span of the
task with the source `document`, and each span of an answer, is in UTF-8 bytes of this text
(§2.2).

```json
{"api": "groundgate-review/1", "task": "task:...", "document": "inv-0007", "text": "...",
 "references": [{"ref": "price-list", "text": "Limit: $7,000 or $8,000."}]}
```

`references` (#702) has one `{"ref", "text"}` for each reference of the packet that a choice of
the `body` of the task cites with the source `reference`, in the code point order of `ref`.
`ref` is the id of the reference, and `text` is its text. The `evidence` span of such a choice
is in UTF-8 bytes of that text. A reference that no choice cites is not in the list. The list is
empty for a blind task, because its `body` is null, and for a task with no choice, for example
a model text task. A client of an earlier release of version 1 ignores the member.

**POST /v1/answers** writes one answer of the actor. The body has `task`, a task ID, and
`verdict`, and it can have these members:

| Member | Form | For |
|---|---|---|
| `choice` | An integer from 1, or null | `choose`: the number of the choice in the task. |
| `span` | `{"start", "end"}` in UTF-8 bytes | `correct` and `adjust_span`: the place of the right value. |
| `value` | A string of at most 1000 characters, or null | A correction: the value, if the service must not read it from the span. |
| `parts` | A list of at most 8 objects `{"role", "start", "end"}` | A correction: the role items (§4.6). A role is `sign`, `scale`, `unit`, `field` or `key`. |
| `codes_kept` | A list of reason codes | A correction: each code that the actor saw and kept. |
| `parts_seen` | A boolean | A correction: true after `parts_disagree`, to keep the value. |
| `statements` | A list, or null | A model text task: one `{"statement", "verdict"}` for each statement, in order. `statement` is its index from 0, and `verdict` is `supported`, `unsupported` or `unsure`. |
| `reason_seen` | A boolean | The measures: true when the actor saw the `codes` of the task before the answer. Without it, false. |
| `keys`, `ms` | Integers from 0 to 2^31 - 1 | The measures. Without them, 0. |
| `failure` | A string, or null | The cause of a wrong value: `character`, `table_structure`, `reading_order`, `missing_region`, `hidden_text`, `place` or `extractor` (docs/design/review.md §5.3). The record has the member only when the body gives a cause. |

A body with another member, or with a member of another form, gives `bad_request`. A correction with
no `span` gives `bad_answer`. So does an answer that is not a correction and has a `span`, a
`value`, a part or a kept code, an answer with `statements` to a task that is not a model text task,
and an answer with a `choice` that is not the number of a choice of the task. An answer with a
`failure` gives `bad_answer` when its verdict is `confirm` or `unsure`, or when the task is blind,
because such an answer does not say that a shown value is wrong. The service makes the
record from the body as `groundgate review serve` does, with the actor as the `reviewer`, with
`person:` and the actor as the proposer of a correction, and with the time of the service. It reads
the value of a correction from the span when `value` is null or absent. It checks the answer against
its task, and it runs the gate again for a correction (docs/design/review.md §6.2). Thus the same
store, the same answer and the same time give the same record through the API and through the page
of `groundgate review serve`, when the two take the answer. For a blind task, the check of the API
leaves out more candidates (see above), so the API and the page can take different answers. The
record is `answer@2` when the verdict is `wrong`, and `answer@1` if not.

A blind task takes only `correct`, `not_in_document` and `unsure`. Each other verdict speaks of
a value that the actor did not get, and it gives `bad_answer`. So does a `choice`. For a blind task,
`parts_disagree` comes only from the text and the value of the actor, and never from the
proposed value.

A blind task of a closed set field names one option with `correct` (#696). `value` is the option,
and `span` is the place in the text that gives it. With no `value`, the service reads the value
from the span. The gate checks the candidate of the actor as each other correction of a blind
task. So a value that is not an option of the field gives `correction_rejected` with the code
`OPTION_INVALID` (§3, step 5), and the value must be in the text of the span (step 10). A
closed set task that is not blind still takes no `correct`, because its choices give the
options that the gate found. No response gives the proposed option: the `body` and the
`record` of a blind task stay null.

The response has the status 201:

```json
{"api": "groundgate-review/1", "actor": "ana", "task": "task:...",
 "record": {"format": "answer@1", "...": "..."}}
```

`record` is the new record of the answer log of the packet and the actor, without its `task`
and without the three members that the store adds. Each of these four is a key of the store or
a hash over one. The record has `choice`, the number of the choice or null, in place of its
`decision`. For a blind task, `record` is null, because the candidate of a correction can
hold the unit of the proposed value. The store has the full record.

The vectors in `conformance/review-api/` give claims and static tokens with the actor or the
error, the response members of a task, a task ID, the statements of a model text, the
references of a document response, pages of
the list, answer bodies, the group of an actor, the checks of `agree` at start, the candidates
that the check of a correction leaves out, requests that the service refuses, and the status
of each error code.

### 4.21 Numbers of a cited answer

An application can give a model some passages and get an answer in words. The **number report**
(#941) says if each number of that answer is printed in a passage that the answer cites. It is apart
from the admission: it reads no packet, it changes no decision and no receipt, and no model is in it.

The report compares printed numbers. It does not say that a number is about the right thing. In "you
can borrow 2 books", a passage with "2 loans" supports the 2, because no rule knows the word after the
number. A number of one sentence can also find support in a passage that only another sentence cites. So
an application that knows the citations of each sentence makes one report for each sentence.

**The input.** An object with exactly these members:

| Member | Value |
|---|---|
| `answer` | The text of the answer. |
| `passages` | A list of objects with exactly `id` and `text`: only the passages that the answer cites. The list can be empty. |
| `language` | `"en"`, the language of the number words. It is the only value in this format version. |

An `id` matches `[A-Za-z][A-Za-z0-9._:-]{0,127}`, and no two are equal. Each text is a string that is not
blank, is NFC, and holds only settled characters (§2.4) and no lone surrogate. The answer has at most
65,536 UTF-8 bytes. The list has at most 128 passages, and their texts have at most 262,144 UTF-8
bytes together. All the texts have at most 10,000 expressions (below) together. Another input is invalid and gives no report. The text is never folded with NFKC, because
NFKC changes a number: `10²` becomes `102`.

The rules below read the base vocabulary (§4.7) and no other pack. A word matches as a whole word and
case-insensitively (§4). Each offset is a byte offset (§2.2) in the answer or in the text of its passage.

**Steps before the numbers.** These steps apply in this order to the answer and to each passage:

1. **Emphasis.** Each `*` and `_` at an edge of a run (below), also between the other code points that the
   core leaves out there, is removed. So `**$5**.` is read as `$5.`, and `2*3` does not change.
2. **Markers**, in the answer only. `(ID)` and `[ID]` with the `id` of a passage are markers, and so is
   a list of such IDs in one pair of brackets, with `,` or `;` and optional spaces between them, as
   `(P1, P2)`. The rules below read a marker as one space.
3. **Lists.** A `-` or `+` at the start of a line, after optional spaces and before a space, is read as a
   space. One to three digits and then `.` or `)`, at that place and before a space and more text on the
   line, are a **label**. A label is read as a space, so it is no number.
4. **Number words.** `zero`, `two` to `nineteen`, `twenty`, `thirty`, `forty`, `fifty`, `sixty`,
   `seventy`, `eighty` and `ninety` are read as their digits. So is one of the last eight, then `-` or one
   space, then `one` to `nine`: `twenty-one` is 21. Another `one` is read as 1 only when optional
   whitespace or a `-`, and then a scale word (§4.1), a unit form after a number, a count word, a fraction
   word or a time mark (all below) come after it. Each other `one` is no number, because "one of the books" does not
   count.

The report lists each label and each `one` that is no number in `not_checked`, so nothing is dropped
without a sign.

**Runs and cores.** A **run** is a maximal sequence of code points that are not whitespace. The **core** of a
run is the run without these code points at its start: `(`, `[`, `{`, `"`, `'`, `“`, `‘`, `«`, `~`, `≈`,
`<`, `>`, `≤` and `≥`, and without these at its end: `)`, `]`, `}`, `"`, `'`, `”`, `’`, `»`, `.`, `,`,
`;`, `:`, `!` and `?`. One exception: if `(` is directly before a core and `)` is directly after it,
both stay in the core, because `(5)` can be a footnote or a negative amount.

**Compact ranges.** A run is divided into two runs when its core is a `number` (below), one `-` or `–`, and a
`number`, and when neither token has a sign or starts with `0` and a digit. So `3–5` is a range of 3 and 5,
as "3 to 5" is. `555-0123` and `1-2-3` are not divided. A run that comes after a number run (below) is also
divided when its core is a time mark (below) with an optional `.`, one `-` or `–`, and a text that starts with
a digit 0 to 9 and has no other `-` or `–`. So "6 p.m.-8 p.m." is read as "6 p.m. - 8 p.m.".

**Joined runs.** Two runs next to each other are joined when one row of this table holds. Nothing that the
core leaves out stands between them, and no blank line does. A **number run** has a number character
(general category N) in its core.

| First run | Second run | Example |
|---|---|---|
| a number run | a count word: `hundred`, `hundreds`, `dozen`, `dozens` | "two hundred" |
| a number run | a fraction word: `half`, `halves`, `third`, `thirds`, `quarter`, `quarters`, `fourths`, `fifths`, `sixths`, `eighths`, `tenths`, `hundredths`, `thousandths` | "two thirds" |
| a number run | a time mark: `am`, `pm`, `a.m`, `p.m`, `o'clock`, `o’clock` | "6 p.m." |
| a number run | `/`, `×` or `÷` | "5 / 7" |
| `/`, `×` or `÷` | a number run | "5 / 7" |
| a number run | `k`, `m`, `mn`, `bn` or `tn`, in any case | "5 bn" |
| a number run | a core that is digits, `/` and digits, or that starts with a number character that is no digit | "2 1/2" |
| a number run | a core that starts with exactly three digits, after one group space (§4.1) | "6 857 593" |
| a number run | `and`, then `a`, `one` or `1`, then a fraction word: the four runs are joined | "2 and a half" |
| a month name (§4.11), and the `.` of an abbreviation | a number run | "July 2025", "Jan. 5" |
| a count word, or a scale word (also with a final `s`) | a core of one to three digits, or `and` and then such a core | "2 thousand and 5" |
| a number run | a scale word that is joined to the run after it | "2 thousand and 5" |
| a number run | a scale word with a final `s` | "5 thousands" |
| a number run | a month name | "1 July" |
| `minus`, `negative` or `point` | a number run | "minus 5" |
| a number run | `point` | "2 point 5" |
| a core that ends with a currency symbol (general category Sc) and is no unit prefix | a number run | "HK$ 5" |
| a number run | a core that is a currency symbol other than a currency sign (§4.1) | "5 ¥" |

**Expressions.** Each number character outside a marker and a label is in exactly one expression. The
rules apply from the start of the text, and the first one that applies takes the expression:

1. **`date`.** A date mention in any format of §4.11. If two formats read it as two dates, it is a `form`.
2. **`number`.** The run is joined with no other run, and its core is, in this order and with nothing
   more: an optional unit prefix (§4.3), a number token with a value (§4.1), an optional scale suffix
   or scale word (§4.1), and an optional unit suffix or currency sign.
3. **`form`.** Each other case. The expression is all the joined runs, from the start of the first core
   to the end of the last one, such as `1/2`, `2nd`, `1-2-3`, `§4.2`, `A4`, `10:30`, `-$5` or `July 2025`.

A count word, a scale word with or without a final `s`, `half`, `halves` or `twice` that is a core, or a part
of a core between hyphens, is also a `form`, if it is in no other expression and is not the scale of a `number`.

**The unit** of an expression comes from these **unit forms**. A `date` has no unit. A unit form here
matches case-insensitively (§4), and not only as the unit table writes it: `5 MG` has the unit `mg`.

- Before it: the unit prefix in the core of a `number`, and a run that is a unit prefix or a code of the
  currency table (§4.3). Such a run is read to its end, so `Rs.` is one.
- After it: a unit suffix, also `dollar`, `euro`, `rupee` and `per cent`, a currency name, or a code of the currency
  table, in the core of a `number` or at the start of the run after the expression and its
  scale. The longest one counts. A currency sign that is the whole of that place also counts.

A form in another run counts only if nothing but whitespace with no blank line is between it and the
expression. With no unit form, the unit is null. If an expression has forms of two different units, or if a
per-unit (§4.3) follows its last form, it is a `form` from its first unit form to the end of the last one
or of the per-unit, and its unit is null. If the last run of such a form has a number character, the form
goes to the end of its core.

**A changed word.** A **joining code point** is one that is not ASCII and has the general category L, M, N or
Cf: a letter, a mark, a number or a format character. A unit form does not end directly before one. The
**plain** text of a place is its canonical decomposition (NFD) with no code point of the category M or Cf. A
**listed word** is a unit form, a unit prefix, a currency sign, a count word, a fraction word, a time mark, a
scale word (also with a final `s`), `k`, `m`, `mn`, `bn` or `tn`. It is **changed** at a place if the plain text
has it there with no ASCII letter or digit directly beside it, and if the text there is not equal to its plain
text or a joining code point is directly beside it. The longest one counts. Only the first 64 code points of a place are read.

If no unit form is after a `number` and its scale, but a changed listed word, or if the scale word is changed, the expression is a `form` to the
end of that core. So `5 mgα` supports neither `5 mg` nor `5`. If the run before a `number` is no unit form,
but has a changed unit prefix or a changed code of the currency table at its start or its end, the expression is
a `form` from the start of that core. This holds only where a unit form would count.

**The value** of a `number` is its scaled value if it has one, and its value otherwise, in the canonical
form (§4.1). If its scale gives no scaled value, or if the run
of its scale word has a number character, it is a `form`, up to the end of that core. The value of a `date` is its date in the normal
form. The value of a `form` is its text after the four steps and whitespace normalisation (§4.4), so "Two
hundred" is `2 hundred`. Letter case counts there.

**The comparators** are the set that §4.2 gives. For this, each expression is read as one number token, and a
sentence is read at most 500 code points before and after it. If an expression ends with `a.m` or `p.m`, the
`.` after it does not end a sentence in two cases: when a `-` or a `–` follows it, with optional whitespace
between them, or when whitespace and then a lowercase letter, a digit 0 to 9 or a currency sign follow it.
The whitespace holds no blank line. So "6 p.m. to 8 p.m.", "6p.m. to 8p.m." and "6 p.m. - 8 p.m." are ranges. Two `number` expressions are also the two ends of
one range when only the scale and the unit of the first one, one `-` or `–`, the unit prefix of the second one
and whitespace with no blank line are between them, as in `5%–7%` and "5 days - 7 days". When an expression is one end of a range,
`other` is the value of the other end, and otherwise it is null. An expression with the
comparator `range` and no other end, or with two of them, is a `form`.

**Support.** An expression of a passage supports an expression of the answer when all these are equal:
the kind, the value, the unit, the comparators and `other`. A number of a passage that a heading scale or a
heading unit reaches (§4.1, §4.3) supports nothing, because its real value is not in its own line. The
match is the first support, in the order of `passages` and then by `start`.

So `2.0` supports `2`, and "$2 million" supports "$2,000,000". `5%` does not support `5`. "At least 5" does
not support "5", and "3 to 5 days" does not support "3 to 7 days". A form supports only the same form:
`1/2` in a passage supports `1/2` in the answer, and it does not support `0.5`, `1` or `2`.

**Codes.** An expression of the answer with no support gets one code:

| Code | When |
|---|---|
| `number_not_cited` | It is a `number` or a `date`. |
| `number_unclear` | It is a `form`. groundgate does not know its value, so a person must read it. |

An expression of a passage gets no code. A form in a passage only gives no other support.

**The report** is this object, the format `answer-numbers@1`:

```json
{"format": "answer-numbers@1", "language": "en", "status": "refused",
 "answer_sha256": "sha256:...",
 "passages": [{"id": "P1", "passage_sha256": "sha256:..."}],
 "markers": [{"id": "P1", "start": 30, "end": 34}],
 "numbers": [{"start": 16, "end": 17, "kind": "number", "value": "3", "unit": null,
              "comparators": [], "other": null, "code": "number_not_cited", "match": null}],
 "not_checked": [],
 "report_sha256": "sha256:..."}
```

- `status` is `refused` when an expression has a code, `supported` when there is an expression and none has
  a code, and `no_numbers` when there is no expression. `no_numbers` does not say that the answer is right.
- `passages` has the order of the input. `passage_sha256` is the digest of §4.17, so the application can
  compare it with the `passage_sha256` of an admitted fact (§5.1). The report does not check that a passage
  was admitted.
- `answer_sha256` is the digest (§6) of kind `answer` over `{"text": <the answer>}`.
- `markers`, `numbers` and `not_checked` are in the order of the answer. A list of IDs gives one entry of
  `markers` for each ID, with the start and the end of the whole list. An entry of `numbers` holds the
  start and the end of the token of a `number`, with its sign, and of the whole `date` or `form`.
  `comparators` is in code point order. `match` is null or `{"id": ..., "start": ..., "end": ...}`, the
  place in the passage. An entry of `not_checked` is `{"start": ..., "end": ...}`.
- `report_sha256` is the digest of kind `answer-numbers` over the report without this member. The same input
  gives the same bytes.

**What it does not read.** Ordinal words (`first`), `third` or `quarter` with no number before it, `single`,
`double`, `a` and `an`, `'` and `"` as feet and inches, number words of another language, digits other than 0 to 9 as a value (they are a
`form`), and a currency that no rule above names. An application that needs one of these must check it
itself.

## 5. Receipt

```json
{"groundgate": "1.0",
 "document": {"id": null, "sha256": "sha256:...", "source": null, "doubt_sha256": null},
 "references": [],
 "packs": [],
 "profile": {"id": "invoice", "version": "1.0.0", "sha256": "sha256:..."},
 "pin": {"source_sha256": "sha256:...", "url": "https://example.org/standard.pdf",
         "retrieved": "2026-11-09", "edition": "2024 revision 2", "origin": "fetched",
         "label": null, "sha256": "sha256:..."},
 "schema_sha256": "sha256:...", "policy_sha256": "sha256:...",
 "decisions": [{"candidate_id": "c1", "candidate_sha256": "sha256:...", "field": "...",
                "key": null, "proposer": null, "outcome": "admitted", "codes": [], "value": "2000", "unit": "mg",
                "source": "document", "ref": null, "url": null,
                "evidence": {"start": 120, "end": 128}, "parts": [], "missing": [],
                "packs": []}],
 "coverage": [],
 "judgments": [],
 "summary": {"admitted": 1, "needs_verification": 0, "rejected": 0},
 "receipt_sha256": "sha256:..."}
```

**The members (#717).** The tables below list each member of a receipt and of a decision.
A member that is **always** present has a value in each receipt of this spec version. Each other
member is present only with the input that its row names, so a packet without that input keeps
its receipt. A receipt has no other member. The text after the tables gives the value of each
member. The reference implementation writes the members in the order of the tables. That order
is not part of the contract: a receipt is a JSON object, and each digest reads canonical JSON
(§6). A digest is `sha256:` and 64 lowercase hex digits. Each sort of strings in this section
is in code point order.

Receipt members:

| Member | Type | Present | Value and order |
|---|---|---|---|
| `groundgate` | string | always | The spec version, `1.0`. |
| `document` | object | always | `id`, `sha256`, `source` and `doubt_sha256`. Each one is always present. |
| `references` | list | always | One entry for each reference of the packet, sorted by `id`. |
| `packs` | list | always | One entry for each pack that the packet reads besides the base pack, sorted by `id`. |
| `profile` | object | the packet gives a profile (§4.10) | `id`, `version` and `sha256`. |
| `pin` | object | the packet gives a source pin (§4.14) | The pin after defaults without `groundgate_pin`, and `sha256`. |
| `places_sha256` | digest | the packet gives places (§4.15), also an empty list | The digest of the places. |
| `completeness` | object | the packet gives a completeness (§4.16) | `status` and `missing`, and `audited` when the packet gives it. |
| `outline_sha256` | digest | the packet gives an outline (§4.17), also an empty list | The digest of the outline. |
| `schema_sha256` | digest | always | The digest of the schema after defaults (§2.3). |
| `policy_sha256` | digest | always | The digest of the policy after defaults (§2.4). |
| `decisions` | list | always | One decision for each candidate, sorted by `candidate_sha256`, then by input position. |
| `coverage` | list | always | One `{"field", "code"}` for each coverage finding (§3.3), sorted by `field`. |
| `judgments` | list | always | One entry for each judgment that applied (§2.6), sorted by `candidate_sha256`, then by the input position of the candidate, then by `question`. |
| `relations` | list | the schema has one or more relations (§3.4) | One entry for each relation that applied at a relation key, sorted by `id`, then by `key`. |
| `records` | list | the schema has a `record` field (§4.12) | One line for each record, sorted by `field`, then by `record`. |
| `checks` | list | the schema has one or more checks (§4.13) | One entry for each check, sorted by `id`. |
| `summary` | object | always | `admitted`, `needs_verification` and `rejected`: the count of the decisions with each outcome, as integers. |
| `receipt_sha256` | digest | always | The digest of kind `receipt` over the receipt without this member. |

Decision members:

| Member | Type | Present | Value |
|---|---|---|---|
| `candidate_id` | string, integer or null | always | The candidate's `id` when it is a string or an integer. Otherwise null. A boolean is not an integer. |
| `candidate_sha256` | digest | always | The digest of the candidate as given (§2.5). |
| `field` | string or null | always | The candidate's `field` when it is a string. Otherwise null. |
| `key` | string or null | always | The candidate's `key` on a keyed field. |
| `proposer` | string or null | always | The candidate's `proposer`. |
| `outcome` | string | always | `admitted`, `needs_verification` or `rejected`. |
| `codes` | list of strings | always | The reason codes, in the order given below. |
| `value` | string or null | always | The canonical value. |
| `unit` | string or null | always | The candidate's `unit`. |
| `source` | string or null | always | `document`, `reference`, `external` or `knowledge`. |
| `ref` | string or null | always | The id of a reference. |
| `url` | string or null | always | The URL of an external item. |
| `evidence` | object or null | always | `start` and `end`, in UTF-8 bytes. |
| `parts` | list | always | One `{"role", "start", "end", "passed"}` for each listed role item. |
| `missing` | list of strings | always | The missing parts. |
| `packs` | list of strings | always | The ids of the packs that the decision read, sorted. |
| `evidence_units` | object | the decision has a number token and its unit check does not pass (below) | `token`, `next`, `per`, `headers`, `statements` and `currency`. |
| `record` | string | the decision is of a member field (§4.12), and its candidate has a non-blank `record` string | The record id. |
| `passage_sha256` | digest or null | the decision is of a `passage` field (§4.17) | The digest of the passage text, or null for a rejected decision. |
| `locator` | object or null | the packet gives places (§4.15) | `page` and `box`, or null. |

Five entries of a list have a member that is not always present:

| Member | Entry of | Present |
|---|---|---|
| `set` | `references` | the reference is in the document set (§4.13) |
| `answer` | `judgments` | the question is `key` |
| `cut` | `headers` of `evidence_units` | the form is cut |
| `rejected` | `records` | the record line has `RECORD_MEMBER_REJECTED` (§4.12, spec 0.13) |
| `unread` | `records` | the record line has `RECORD_MEMBER_UNREAD` (§4.12, spec 1.0) |

`document.id` is the document id that the caller gives, or null. It is a label of the app:
groundgate copies it and reads nothing from it. Give a string: the reference implementation
does not check the type. `document.source` is the document source, or null. `document.doubt_sha256` is the digest of the
packet's doubt list (§2.1), or null when the list is empty, so a receipt shows which doubt spans
its decisions read (spec 0.12, #535). `references` lists each reference as
`{"id", "sha256", "source"}`, sorted by `id`. A reference in the document set (§4.13) also has
`set`, its position. `packs` lists each pack that the schema names, and
each pack that a named kind pack needs, as `{"id", "type", "version", "sha256"}`, sorted by `id`.
`type` is `vocabulary` or `kind`. It lists a named built-in pack such as `finance`, but never the
base pack.

`profile` names the packet's profile (§4.10) as `{"id", "version", "sha256"}`, with the digest of
§4.10. So each admitted fact shows which profile version admitted it. A receipt of a packet with
no profile has no `profile` member.

`pin` holds the source pin of the packet (§4.14) after defaults, without `groundgate_pin`, and
`sha256`, the pin digest of §4.14. A receipt of a packet with no pin has no `pin` member.

`places_sha256` is the digest of the places of the packet (§4.15), after `pin`. With places,
each decision also has the member `locator` (§4.15) as its last member. A receipt of a packet
with no places has no `places_sha256` member, and its decisions have no `locator` member.

`completeness` is the completeness of the packet (§4.16), after `places_sha256`: the object
with `status` and `missing`, and then `audited` when the packet gives it. A receipt of a packet
with no completeness has no `completeness` member.

`outline_sha256` is the digest of the outline of the packet (§4.17), after `completeness`. A
receipt of a packet with no outline has no `outline_sha256` member. A decision of a `passage`
field has the member `passage_sha256` (§4.17), before `locator`. A decision of another field
has no such member.

Decisions are sorted by `candidate_sha256`, then by input position. `codes` lists the rejecting
code, or the flag codes in the order of the table in §3.3, followed by `EVIDENCE_REANCHORED`,
`VALUE_DERIVED`, `KEY_CITED`, `ADMITTED_BY_POLICY` and then `MODEL_CLEARED` when they apply.
`value` is the canonical value and `unit` the candidate's unit, each `null` when the candidate does
not provide a parseable one. `key` is the candidate's `key` when its field has `keys` and the key
is a string, otherwise `null`. `proposer` is the candidate's `proposer` when it is a non-blank
string, otherwise `null` (spec 0.12, #509). A decision of a member field (§4.12) whose
candidate has a non-blank `record` string has the member `record`, with that string. Other
decisions do not have the member.

A rejected decision reports what its candidate gives. `candidate_id` and `field` follow the
table above, so a candidate that is not an object gives null for both. `unit` is the candidate's
`unit` when it is a string. `value` is not null only when `field` names a field of the schema
and the candidate's value is a string or an integer that reads for the type of the field. On a
`number` or `integer` field it is the canonical decimal of a value that reads as a number
(§4.1), also for a fraction on an `integer` field, which step 4 rejects. On a `date` field it is
a date in the normal form (§4.11). On a `string` or `passage` field it is a string that is not
blank, after whitespace normalisation (§4.4). `key` is the candidate's `key` only when that
field has `keys` and the key is a string.

- `source` is the kind of the item that the decision rests on: the value item's on the checked
  path from step 9 on, the deciding item's on the outside path, and for a candidate rejected
  before step 9, the value item's when its evidence is well-formed and has one; otherwise
  `null`. `ref` is the
  value item's `ref` for a reference, and `url` the deciding item's URL for an external item, otherwise `null`.
- `evidence` is the value span that the decision rests on: the re-anchored span when re-anchoring
  applied, the found occurrence for a quote, otherwise the cited span if it is valid, otherwise
  `null`. It is in the value item's text.
- `parts` lists each role item of a candidate that reached the role checks, as
  `{"role", "start", "end", "passed"}`, in the role order `sign`, `scale`, `unit`, `field`, `column`, `marker`, `key`.
  `start` and `end` are the item's span in the value's text: the found occurrence of a quote, or
  the item's offsets when they are valid there. They are null when the item is not in that text.
  Each field item is listed, in its order in the evidence list. A field item without `aliases` is
  listed with `passed` false.
- `missing` lists the missing parts in the order `sign`, `scale`, `unit`, `key`.
- `packs` lists the ids, sorted, of each pack in the receipt's `packs` that adds a word that
  occurs in the document, in a reference or in a string of the candidate, and of the kind pack
  that gave the template of the candidate's field (§2.3). Both sides are compared
  with the fold of `ſ`, `ı`, `İ` and `K` from §4 and then casefolded, with each whitespace run as
  one space. A word that the base pack gives in the same
  list is not an added word. The list can name a pack that did not change the outcome; it never
  leaves out a pack that changed it. With the policy member `unicode` (§2.4), the strings of a
  candidate with a character that is not settled are not read for the list.
- `evidence_units` names the units that groundgate finds for the value's token when the unit
  check does not pass (spec 0.10, #362). A decision has this member only when it has a number
  token and one of these holds: its `codes` hold `UNIT_NOT_IN_EVIDENCE`, its `codes` hold
  `UNIT_CITATION_INVALID`, or its `missing` holds `unit`. Other decisions do not have the
  member. The member is a report. It never changes the outcome, the codes or `missing`, and
  groundgate never converts a value.

  ```json
  "evidence_units": {"token": {"start": 64, "end": 69}, "next": [], "per": false,
                     "headers": [{"form": "$", "allows": ["AUD", "CAD", "HKD", "NZD", "SGD", "USD"]}],
                     "statements": ["AUD"], "currency": ["AUD"]}
  ```

  - `token` is the span of the token in the value item's text, in UTF-8 bytes, as `evidence` is.
    For `UNIT_NOT_IN_EVIDENCE` it is the first number token in the `evidence` span that step 10
    matches when a part can be missing (§3.1). Otherwise it is the token that the value is at
    (§3.1).
  - `next` lists each code of the unit table (§4.3, built-in and the schema's) that has a form
    next to the token. A form is next to the token when a prefix of the code ends at the token
    start, or when the first suffix after the token is a suffix of the code, as §4.3 reads
    prefixes and the first suffix. A per-unit counts here. A code with no prefixes and no
    suffixes is never in the list.
  - `per` is true when the suffix of `next` is a per-unit (§4.3). Otherwise it is false. So
    "75 mg/m2" gives `"next": ["mg"], "per": true`.
  - `headers` lists each form of a currency header that reaches the token (§4.3), one time for
    each reported form, as `{"form", "allows"}`. `allows` lists the codes that the header allows.
    It is empty for an unknown header. A form is reported as it is in the text when its length
    is at most the limit: the length of the longest prefix in the unit table, plus 8 code
    points. The unit table is the built-in table with the schema's `units` (§4.3). A longer form
    is **cut** to its last code points, up to the limit, so that it keeps its sign, and its
    entry has the member `"cut": true`. Only a cut form has `cut`. If two forms give the same
    reported form, they have one entry, and it has `cut` when one of them is cut. A cut form is
    always unknown, because each prefix of the unit table is within the limit. With the
    built-in table the limit is 11 (`US$` and `Rs.` have 3), so `ABCDEFGHIJKLMNOPQRST$m` gives
    `{"form": "KLMNOPQRST$", "allows": [], "cut": true}`.
  - `statements` lists the code of each currency statement that reaches the token, one time for
    each code.
  - `currency` lists each code X for which the heading currency of the token is X when the
    field's unit is X (§4.3). X is a code of the unit table or of the currency table of §4.3.

  The lists are sorted in code point order, and `headers` by `form`. When groundgate finds no
  unit, each list is empty. When the heading units do not agree, `headers` and `statements` name
  them, and `currency` is empty. groundgate never chooses between them. `currency` holds two
  codes when the schema gives one prefix to two units, as `$` to `CAD` and to `USD`. groundgate
  does not choose then either.

Coverage is sorted by field name. `judgments` lists each judgment that applied, as
`{"candidate_sha256", "question", "answer", "p"}` (`answer` only for `key`), sorted by
`candidate_sha256`, then by input position of the candidate, then by question; the judge is in the
policy.

When the schema has relations, the receipt has a member `relations`: each relation that applied
at a relation key (§3.4), as `{"id", "key", "holds", "difference", "allowance"}`, sorted by `id`,
then by `key` in code point order. `key` is null for a relation over fields without `keys`.
`holds` is a boolean. `difference` and `allowance` are canonical decimals (§4.1), or both null
when the relation fails at the digit limit (§3.4). A relation that did not apply is not listed,
so the list can be empty. A receipt of a schema without relations
has no `relations` member.

When the schema has a `record` field (§4.12), the receipt has a member `records`: one line for
each record, sorted by `field`, then by `record` in code point order.

```json
{"field": "items", "record": "r1", "outcome": "admitted", "codes": [],
 "source": "document", "ref": null, "replaced": false,
 "members": {"code": "B-200", "description": "Bracket", "unit_price": "12.5"}}
```

`codes` lists the record codes in the order of §4.12. `source` and `ref` name the one text of the
values that passed: `source` is the decision `source`, and `ref` the reference id or null. Both
are null when the record has no value that passed, or has `RECORD_SOURCE_MIXED`. `replaced` is
true when a `replace` check replaced the record (§4.13). `members` has each member of the field
with its value (§4.12), or null.

A record line with the code `RECORD_MEMBER_REJECTED` has the member `rejected` (spec 0.13,
#736). It maps each member with such a rejected decision to the codes of these decisions, each
code once, in code point order:

```json
{"field": "tolls", "record": "3", "outcome": "needs_verification",
 "codes": ["RECORD_MEMBER_REJECTED"], "source": "document", "ref": null, "replaced": false,
 "members": {"lock": "Snell", "toll": null}, "rejected": {"toll": ["NULL_STRING_LITERAL"]}}
```

A record line without this code has no member `rejected`.

A record line with the code `RECORD_MEMBER_UNREAD` has the member `unread` (spec 1.0, #820). It
maps each unread member to the span of its slot, without the whitespace at its two ends, as
`{"start", "end"}` in UTF-8 bytes of the text of the record (§2.2):

```json
{"field": "stats", "record": "r1", "outcome": "needs_verification",
 "codes": ["RECORD_MEMBER_UNREAD"], "source": "document", "ref": null, "replaced": false,
 "members": {"item": "Production, mine", "y2024": "1200", "y2025": null},
 "unread": {"y2025": {"start": 42, "end": 47}}}
```

A record line without this code has no member `unread`.

When the schema has checks (§4.13), the receipt has a member `checks`: each check as
`{"id", "holds", "records"}`, sorted by `id`. `records` lists the ids of the records that the
check gave a code, in code point order. `holds` is true when the list is empty. A receipt of a
schema without checks has no `checks` member. `receipt_sha256` is the digest of kind `receipt` over the receipt without its
`receipt_sha256` key.

**Compatibility (#717).** The receipt of a packet is a function of the packet and of the spec
version. A release that keeps the spec version gives the same receipt to each packet that an
earlier release with that spec version accepts: each member is equal, and `receipt_sha256` is
the same. So a receipt that one release made verifies with each later release of the same spec
version.

A release that keeps the spec version can add only these:

- an optional input of the packet, or an optional member or value of an input, that each earlier
  release refuses as an invalid packet;
- an optional member of the receipt, of a decision or of an entry of a list, that is present
  only when the packet uses such an input;
- a reason code that only a packet with such an input can get.

The column "Present" of the tables names that input for each optional member that came in this
way. The members `profile`, `pin`, `places_sha256`, `completeness`, `outline_sha256`, `records`,
`checks`, `record`, `passage_sha256`, `locator` and the member `set` of an entry of `references`
came into spec 0.12 in this way, with groundgate 0.15.0.

Each other change of a receipt changes a decision, and it needs a new spec version:

- another outcome, another code or another value of a member for a packet that an earlier
  release accepts;
- a member that is present for such a packet, and was not present before;
- a member that is removed or renamed, or that gets another type;
- another order of a list, or another digest rule;
- a refusal of a packet that an earlier release accepts;
- a fourth outcome.

A program that reads receipts must accept a member that it does not know and a code that it
does not know. It must not accept an outcome other than the three of §1.

**Receipt vectors (#717).** Each vector under `conformance/receipts/` gives a packet and its
full receipt. An implementation conforms to this section when it gives the receipt of each
vector: each member is equal, and `receipt_sha256` is the same. An implementation that does not
read profiles, pins or places leaves out the vectors that give one. The vectors hold each
member of the tables above one or more times, and the vector `receipt-01-required-members` has
only the members that are always present. A release that keeps the spec version only adds
receipt vectors. It does not change a vector and does not remove one. A new spec version
changes each vector, because the member `groundgate` and each digest change.

### 5.1 Admitted facts export

`groundgate export --store DIR PACKET` writes one `facts@1` JSON object for a stored packet.
It re-derives the receipt as `groundgate verify --store DIR PACKET` does. A mismatch exits 1
with no export. Invalid input or a missing store object exits 2. Use `-o FILE` to write the
export to a file.

```json
{"format": "facts@1", "packet_sha256": "sha256:...",
 "facts": [{"field": "items", "key": null, "value": "2", "unit": null,
            "citation": {"source": "document", "ref": null, "url": null,
                         "source_sha256": "sha256:...", "text_sha256": "sha256:...",
                         "span": {"start": 21, "end": 22},
                         "receipt_sha256": "sha256:..."}}]}
```

An invoice with the NFC text `Café invoice\nItems: 2\n` gives the span in this example.
Each admitted decision gives one fact, in receipt order. Repeated admitted decisions remain
separate. An export with no admissions has an empty `facts` array. The field, key, canonical
value and unit are those of the decision. Each shown member is present.

- `packet_sha256` is the `packet@1` store key. Pass it to `groundgate verify --store DIR`
  to verify the receipt. `citation.receipt_sha256` is the receipt digest in §5.
- For `source: "document"`, `source_sha256` is the `source@1` key of the original file from
  the packet's reading or the run's saved document. It is null for a text-only packet with no
  reading. `text_sha256` is the receipt's document digest (§2.1). `url` is the packet's
  document source and `ref` is null.
- For `source: "reference"`, `ref` names the receipt's reference, `text_sha256` is its digest
  (§2.1), `url` is its source and `source_sha256` is null.
- For both of these sources, `span` is the receipt's evidence span in the cited NFC text (§2.2).
- `citation.locator` is optional. A fact has it only when its decision has a locator that is
  not null (§4.15): `{"page": 3, "box": [7200, 41020, 11850, 42200]}`, with the box in
  hundredths of a PDF point. A fact with no locator has no `locator` member.
- `record` and `replaced` are optional members of a fact, after `unit` (#659). A fact of a
  member field (§4.12) has both. `record` is the record id of the decision, so an app can put
  the member facts of one record into one row. `replaced` is the `replaced` member of the
  record line of that record (§5): true when a `replace` check replaced the record (§4.13). A
  fact of another field has neither member.
- `citation.passage_sha256` is optional, before `locator`. A fact of a `passage` field has it
  (§4.17): the digest of the passage text. The `value` of the fact is the label of the
  section, and `citation.span` is the start and the end of the passage.
- `completeness` is an optional member of the export, after `facts`. An export has it only
  when the receipt has it (§4.16), with the same object. An app that reads `partial` or
  `no_text` knows that the facts are not from all of the source.
- For `source: "external"` or `source: "knowledge"`, the fact was admitted by policy.
  `source_sha256`, `text_sha256`, `span` and `ref` are null. `url` is the external item's
  URL, or null for knowledge. Use the packet key to see the recorded evidence.

### 5.2 Reviewed facts export

`groundgate export --store DIR PACKET --resolution KEY` writes one `facts@2` JSON object (#675).
`KEY` is the `resolution@1` store key that `groundgate review resolve` printed for the packet.
`facts@2` gives each slot of the resolution: the value that the gate admitted or that a person
gave in review, and each slot that has no value yet. It is for an app or an approver outside the
store. `facts@1` (§5.1) does not change, and `export` without `--resolution` still writes it.

The export decides the packet again as §5.1 does. Then it resolves the packet again from the
stored review policy of the resolution and the answer log of each reviewer that the resolution
names, up to the head entry that it names (docs/design/review.md §6). If the head entry is not
in its log, or the new resolution is not equal to the stored one, the export exits 1 with no
output. A resolution of another packet, or a missing store object, exits 2. `--pack-dir` does
not apply with `--resolution`, and the two together exit 2.

```json
{"format": "facts@2", "packet_sha256": "sha256:...", "resolution_sha256": "sha256:...",
 "policy_sha256": "sha256:...",
 "facts": [{"field": "estimate", "key": null, "value": "4", "unit": null,
            "status": "confirmed",
            "review": {"task": "sha256:...", "policy": "sha256:...",
                       "answers": [{"reviewer": "ana", "verdict": "confirm",
                                    "entry_sha256": "sha256:..."}]},
            "citation": {"source": "document", "ref": null, "url": null,
                         "source_sha256": "sha256:...", "text_sha256": "sha256:...",
                         "span": {"start": 48, "end": 49},
                         "selector": {"start": 47, "end": 48, "exact": "4",
                                      "prefix": "ems: 2\nBoxes: 3\nEstimate: up to ",
                                      "suffix": "\nWeight: about 8\n"},
                         "receipt_sha256": "sha256:..."}}],
 "open": [{"field": "weight", "key": null, "status": "open", "task": "sha256:..."}]}
```

- `resolution_sha256` is `KEY`. `policy_sha256` is the `review-policy@1` key of the
  resolution, the `policy` member of `resolution@1`.
- `facts` has one fact for each slot of the resolution with the status `admitted`,
  `confirmed`, `chosen` or `corrected`, in slot order. `open` has one entry for each slot with
  the status `open`, `disputed`, `not_in_document` or `rejected`, in slot order. A slot of a
  model text (docs/design/review.md §7) is in neither list.
- A fact has the members of a `facts@1` fact (§5.1), in the same order, with `status` and
  `review` after `unit` and `record` and `replaced` after `review`. The value, the unit and the
  citation come from the decision that gives the value of the slot: the first decision that
  passed for `admitted`, the chosen decision for `confirmed` and `chosen`, and the decision of
  the person's candidate in the correction receipt for `corrected`. `citation.receipt_sha256`
  is the digest of the receipt of that decision: the correction receipt for `corrected`.
- `review` is null for `admitted`, also when an audit answer kept the value. For the other
  statuses it is `{"task", "policy", "answers"}`. `task` is the `task@1` key of the slot.
  `policy` is `policy_sha256`. `answers` lists each answer that settles the slot, in code point
  order of the reviewer: the latest answer of each reviewer with the target that settles the
  slot (docs/design/review.md §6.1). Each one is `{"reviewer", "verdict", "entry_sha256"}`, with
  the reviewer name, the verdict and the `entry_sha256` of the answer record in its log.
- An `open` entry is `{"field", "key", "status", "task"}`. `task` is the `task@1` key of the
  slot, or null for a slot with no task, as a `rejected` slot under a policy with `rejected`
  false.
- `citation.selector` is after `span`. For `source: "document"` and `source: "reference"`,
  with a span that is not null, it is `{"start", "end", "exact", "prefix", "suffix"}` over the
  cited NFC text. `start` and `end` are the span in Unicode code points, zero-based and
  half-open. `exact` is the text from `start` to `end`. `prefix` is the text of at most 32 code
  points before `start`, and `suffix` the text of at most 32 code points after `end`. Each
  other citation has `"selector": null`. `span` stays in UTF-8 bytes (§2.2).
- `completeness` is an optional member after `open`, as in §5.1.

In the example, the NFC text is `Café invoice\nItems: 2\nBoxes: 3\nEstimate: up to 4\nWeight:
about 8\n`. The `é` takes two bytes, so the byte span 48 to 49 is the code point span 47 to 48.
The prefix is cut to its last 32 code points.

`groundgate/store/facts@2.schema.json` in the package is the JSON schema of `facts@2`, and
`groundgate.store.export.facts_schema()` gives it. The vectors
in `conformance/exports/` give the expected facts and open slots of reviewed packets.

## 6. Canonical JSON and digests

Canonical JSON is RFC 8785 (JCS): keys sorted by UTF-16 code units, no insignificant whitespace,
strings escaped as ECMAScript `JSON.stringify` does, numbers serialised as ECMAScript
`Number.prototype.toString`. NaN and infinities are not permitted. Integers outside
[-(2^53-1), 2^53-1] are not permitted (they are not exactly representable).

Canonical JSON writes a whole number with no fraction and no exponent if it is less than 10^21. So a
candidate with the value `1` and the same candidate with the value `1.0` have one
`candidate_sha256`, and step 1 rejects only the second (§2.5). Their decisions are in input order
(§5): of the decisions with one digest, the first is for the first candidate with that digest. If
the candidates go through canonical JSON after `admit`, `1.0` becomes `1`, and `verify` can fail. So
keep the inputs as given, or write each whole number with no fraction before `admit` (#954).

A packet is invalid when an input holds a value that canonical JSON does not permit. It is also
invalid when an input holds a list or an object at a depth of more than 500, where the input itself
has depth 1. The inputs are the members of the packet, so the list of candidates has depth 1 and a
candidate has depth 2. A pack and a profile have a lower limit (§4.8, §4.10). An earlier release
gives no receipt for such a packet either, but it stops with another error: with the default
recursion limit of Python, the deepest candidate that 1.4.0 accepts has depth 497 (groundgate 1.5.0,
#955).

`digest(kind, obj) = "sha256:" + hex(SHA-256("groundgate/1.0:" + kind + "\0" + JCS(obj)))`, where
the prefix is ASCII and `JCS(obj)` is UTF-8.

## 7. Non-goals for v1.0

Semantic correctness (whether the sentence describes the field) by groundgate itself: a recorded
`field_match` judgment can only add doubt, and a field item checks only the field's own aliases.
Calling a model, fetching a URL, times of day and dates in formats other than those of §4.11,
records inside a record, checks across documents other than those of §4.13, arithmetic over several numbers (a
relation of §3.4 is the one exception, and it never admits a value), the
subject of the document (groundgate assumes one subject per document), and PDF geometry (page and
bounding box) as evidence. Adapters may convert richer evidence into spans. Number formats other
than English and Indian grouping, and digits other than 0 to 9 (#60).

## 8. Versions

groundgate has three kinds of version (#718): the spec version, the package version and the
version of each format. Each one changes for its own reason.

### 8.1 The spec version

The spec version names the decisions: the function from a packet to its receipt. It is
`MAJOR.MINOR`, and this document is version 1.0. A receipt holds it in the member `groundgate`
(§5), and each digest of §6 holds it in the prefix `groundgate/1.0:`. So a receipt of one spec
version is never equal to a receipt of another.

A release gets a new spec version when it changes the receipt of a packet that the spec version
before it accepts. §5 lists these changes under "Compatibility": another outcome, another code
or another value of a member, a member that was not present, a removed or renamed member,
another type, another order of a list, another digest rule, a refusal of the packet, and a
fourth outcome. Before 1.0, a new spec version takes the next minor number, so 0.13 follows
0.12. From 1.0, a new spec version takes the next major number, and its minor number is 0, so
2.0 follows 1.0 (§8.6).

A release keeps the spec version when it only adds, as §5 permits: an optional input that
earlier releases refuse, an optional member that is present only with that input, and a code
that only such a packet can get. A section that changes no receipt also keeps it, such as §4.18
to §4.21. The first paragraph of this document then names the package release that added each
part. groundgate 0.15.0, 0.16.0 and 0.17.0 each added to spec 0.12 in this way.

### 8.2 The package version

The package version is `MAJOR.MINOR.PATCH`, as in [SemVer](https://semver.org). It is the
version of the code and of the text of this document. The changelog entry of each release names
the spec version that the release implements. Before 1.0:

- a release with a new spec version takes the next minor number;
- a release that adds an input, a member, a code, a format, a command or a public name takes
  the next minor number;
- a release that only corrects a fault, and changes no receipt and no format, takes the next
  patch number.

These rules hold from release 0.14.0. Three earlier patch releases added a command or a public
name and kept the minor number: 0.5.1, 0.5.2 and 0.6.1.

From 1.0, the major number of the package is the major number of the spec version (§8.6):

- a release with a new spec version takes the next major number;
- a release that adds takes the next minor number;
- a release that only corrects a fault takes the next patch number.

### 8.3 The version of a format

A **format** is a named form of data that groundgate reads or writes: a pack, a profile, an
export, a store object, a view, a line of a log, or an API. Each format has its own version,
apart from the spec version and the package version. The version is a positive integer, with
one exception: the layout format has the version `0.1`. A format name has one of three forms:

- `name@N`: a kind of the store, or the `format` member of a file, such as `facts@2`;
- `groundgate-name/N`: the prefix of a digest, such as `groundgate-pack/1:`, or the name of an
  API or of a record, such as `groundgate-review/1`;
- a member `groundgate_name` that holds the version, such as `"groundgate_pack": 1`.

A release keeps the version of a format when it only adds to it: a member that a writer can
leave out, or a value that a release before it refuses. Each object that was valid stays valid,
with the same meaning and the same digest. A release gives the format its next version when it
removes or renames a member, changes the type or the meaning of a member, makes a member
required, or changes the bytes that a digest of the format reads. The version before keeps its
name, so `facts@1` and `facts@2` are two formats, and a release says in its changelog when it
stops reading or writing one. The text that defines a format can give a stricter rule, as §4.20
does for the review API.

A new format, or a new version of a format, changes the spec version only when it changes the
receipt of a packet (§8.1).

### 8.4 Which change gives which version

"New" in the column of the spec version is the next minor number before 1.0, and the next major
number from 1.0. The package version has one column for each of the two periods.

| Change | Spec version | Package before 1.0 | Package from 1.0 | Format version |
|---|---|---|---|---|
| Another decision or another receipt for a packet that the spec version accepts | new | next minor | next major | no change |
| A new optional input of the packet | no change | next minor | next minor | no change |
| A new optional member of a receipt, present only with a new input | no change | next minor | next minor | no change |
| A new reason code that only a packet with a new input can get | no change | next minor | next minor | no change |
| A new reason code that a packet without a new input can get | new | next minor | next major | no change |
| A new optional member of an export or of another format | no change | next minor | next minor | no change |
| A removed, renamed or required member of a format, or another type or meaning of a member | no change | next minor | next minor | next version of the format |
| A new format | no change | next minor | next minor | version 1 |
| A corrected fault that changes no receipt and no format | no change | next patch | next patch | no change |

A change of a format that also changes the receipt of a packet is in the first row.

### 8.5 The formats

These are the formats of the reference implementation and the text that defines each one. A name with `@N`
or `/N` holds its version. `tests/test_versions.py` fails when the code has a format name that
is not in these tables, or when a table has a name that the code does not have.

Formats that this document defines:

| Format | Version | Defined in |
|---|---|---|
| `groundgate_pack`, `groundgate-pack/1` | 1 | §4.7 to §4.9. The second name is the prefix of the pack digest. |
| `groundgate_profile`, `groundgate-profile/1` | 1 | §4.10. The second name is the prefix of the profile digest. |
| `groundgate_pin`, `groundgate-pin/1` | 1 | §4.14. The second name is the prefix of the pin digest. |
| `groundgate_audit_task`, `groundgate_audit_label` | 1 | §4.18 |
| `groundgate-blind-audit/1` | 1 | §4.18, the prefix of the hash of the pick |
| `groundgate_calibration_event` | 1 | §4.19 |
| `groundgate-review/1` | 1 | §4.20 |
| `groundgate-review-task/1` | 1 | §4.20, the prefix of the hash of a task ID |
| `facts@1` | 1 | §5.1 |
| `facts@2` | 2 | §5.2 |
| `answer-numbers@1` | 1 | §4.21 |

Formats of the calibration tools, in [docs/calibrate.md](docs/calibrate.md):

| Format | Version | Defined in |
|---|---|---|
| `groundgate_gold`, `groundgate-gold/1` | 1 | "The gold set, format 1" |
| `groundgate_split`, `groundgate-split/1` | 1 | "The split file, format 1" and "The output" |
| `groundgate_calibration_report` | 1 | "The output" |
| `groundgate_audit` | 1 | "The audit set, format 1" |
| `groundgate_audit_pick` | 1 | "The log and the pick", the output of `audit pick` |
| `groundgate-audit-set/1` | 1 | "The audit set, format 1", the prefix of the audit set digest |
| `groundgate_profile_drafts` | 1 | "The drafts" |

Kinds of the store, in §9. "store.md" is the design note, [docs/design/store.md](docs/design/store.md):

| Format | Version | Defined in |
|---|---|---|
| `groundgate-object/1` | 1 | §9.1, the prefix of each store key |
| `source@1`, `text@1`, `layout@1` | 1 | §9.2 |
| `reading@1` | 1 | §9.3. A release from 0.14 reads it and writes `reading@2`. |
| `reading@2` | 2 | §9.3 |
| `document@1` | 1 | [docs/design/document-model.md](docs/design/document-model.md) §4.1 |
| `schema@1`, `policy@1`, `reference@1`, `pack@1` | 1 | §9.2 |
| `candidates@1`, `judgments@1`, `doubt@1` | 1 | §9.2 |
| `pin@1`, `places@1`, `completeness@1`, `outline@1` | 1 | §9.2 |
| `receipt@1` | 1 | §9.2. The bytes are the receipt of §5. |
| `packet@1` | 1 | §9.3 |
| `review-api-state@1` | 1 | §4.20 |
| `prompt@1`, `reply@1`, `admission@1` | 1 | §9.2 and [docs/design/runner.md](docs/design/runner.md) §8 |
| `reviewer@1`, `set@1` | 1 | §9.5: the kind of the key of a name |

The kind of a log entry is the first word of the log name and `-entry@1`, for example
`answers-entry@1` (§9.5).

The runner and the reader. They are not part of this specification:

| Format | Version | Defined in |
|---|---|---|
| `groundgate-run/6` | 6 | [docs/design/runner.md](docs/design/runner.md) §8. The store kind of the record is `run@6`. |
| `groundgate_layout` | `0.1` | [docs/design/document-model.md](docs/design/document-model.md) §3 |
| `read-refusal@1` | 1 | [docs/api/read.md](docs/api/read.md#limits): the receipt of `ReadLimitError` (#791) |

Formats of the review step, in [docs/design/review.md](docs/design/review.md):

| Format | Version | Defined in |
|---|---|---|
| `review-policy@1` | 1 | review.md §5.1 |
| `task@1` | 1 | review.md §5.2 |
| `number@1` | 1 | review.md §5.2: the `template` of a task. `text@1` is also a template. |
| `span@1` | 1 | review.md §13: the `template` of a task |
| `closed_set@1` | 1 | review.md §7: the `template` of a task for a closed set |
| `model_text@1` | 1 | review.md §7.1: the `template` of a task for a model text |
| `calibrate_field@1`, `calibrate_key@1` | 1 | review.md §11: the `template` of a calibration task |
| `answer@1` | 1 | review.md §5.3 |
| `answer@2` | 2 | review.md §5.3 |
| `resolution@1` | 1 | review.md §5.4 |
| `model-text@1` | 1 | review.md §7.1 |
| `groundgate-audit/1` | 1 | review.md §6.3, the prefix of the hash of the audit pick |
| `groundgate_review_issuers` | 1 | [docs/howto/review-api.md](docs/howto/review-api.md) |

Views and reports:

| Format | Version | Defined in |
|---|---|---|
| `review-queue@1`, `latest-resolutions@1`, `review-measures@1`, `calibrate-labels@1` | 1 | store.md §7.4 |
| `reading-cache@1` | 1 | Internal. 1.0 does not freeze this format, and a release can change it with no new spec version. `store rebuild` makes the view `views/readings.json` again, and `read --store` reads a cache in another format, or a row that does not agree, as a miss. store.md §7.4 describes the view. |
| `recheck@1` | 1 | [docs/design/recheck.md](docs/design/recheck.md) §7 |
| `groundgate-store-vectors@1`, `store-report@1` | 1 | [conformance/store/README.md](conformance/store/README.md) |

### 8.6 A receipt of another spec version

`verify` checks a receipt only with the decisions of its own spec version (#710). Each digest of
the receipt holds that version in its prefix (§6), so no other version can derive it again.

1. **The same spec version.** A release verifies each receipt that an earlier release with the
   same spec version made. This follows from §5: a release that keeps the spec version gives
   the same receipt to each packet that an earlier release accepts.
2. **The 1.0 line.** From 1.0, a new spec version takes the next major number, and the package
   takes the same major number. So each release 1.y.z implements spec 1.0 and verifies each
   receipt of spec 1.0. A change of the receipt of an accepted packet waits for spec 2.0, in
   package 2.0.0.
3. **Another spec version.** `verify` gives one problem and checks nothing more. The problem
   names the spec version of the receipt. When the version is an earlier one of the table
   below, the problem also names the last release that implements it. That release verifies the
   receipt. Install it in a separate environment, and give it the receipt and the inputs. For a
   later version, or a value that is not a version of the table, the problem names no release.
4. **Before and after 1.0.** Rule 3 is the rule for each receipt of a spec version before 1.0,
   also after the 1.0 release, because the version string of spec 1.0 changes each digest. It is
   also the rule for a receipt of spec 1.0 after the 2.0.0 release.

So keep, with each receipt, the inputs of its packet and the spec version. The receipt holds
the spec version. This command verifies a receipt of spec 0.11:

```bash
uvx --from 'groundgate==0.11.0' groundgate verify receipt.json doc.txt schema.json candidates.json
```

These are the releases on PyPI that implement each spec version:

| Spec version | Releases | Last release |
|---|---|---|
| 0.1 | 0.1.0 | 0.1.0 |
| 0.2 | 0.2.0 | 0.2.0 |
| 0.3 | 0.3.0 | 0.3.0 |
| 0.4 | 0.4.0 | 0.4.0 |
| 0.5 | 0.5.0 to 0.5.2 | 0.5.2 |
| 0.6 | 0.6.0 and 0.6.1 | 0.6.1 |
| 0.7 | 0.7.0 | 0.7.0 |
| 0.8 | 0.8.0 | 0.8.0 |
| 0.9 | 0.9.0 | 0.9.0 |
| 0.10 | 0.10.0 | 0.10.0 |
| 0.11 | 0.11.0 | 0.11.0 |
| 0.12 | 0.14.0 to 0.17.0 | 0.17.0 |
| 1.0 | 1.0.0 and later | this release |

Spec 0.13 was on main only and has no release. So the problem for a receipt of spec 0.13 names
no release (rule 3).

The tags `v0.12.0` and `v0.13.0` also implement spec 0.11. They are not on PyPI.

A release of an earlier spec version gets no corrections, also not for a security fault
([SECURITY.md](SECURITY.md)). Use it only to verify the receipts of your own archive.

## 9. The store contract

A **store** keeps the objects and the logs of groundgate: documents, packets, receipts and
review answers (#288). This section is the contract of a store (#719): the key, the kinds, the
manifest, the five operations, the logs and the rules. A backend in any language meets the
contract when it passes the vectors of §9.7.
[docs/design/store.md](docs/design/store.md) is the design note. It gives the reasons, the
options and the folder store of the reference implementation. If the note and this section
differ, this section is right.

The core does not read a store: `admit` and `verify` take and give plain values. So this
section changes no decision and no receipt.

### 9.1 The key

An **object** is a string of bytes with a kind. Its key is

`key = "sha256:" + hex(SHA-256("groundgate-object/1:" + kind + "\0" + bytes))`

where the prefix and the kind are ASCII. The prefix names the key scheme, not the spec version,
so the same bytes keep their key in each spec version. A key matches `sha256:[0-9a-f]{64}`.

A **kind** is a name, `@` and a version, such as `text@1`. The name starts with a lowercase
ASCII letter and has 1 to 63 lowercase ASCII letters, digits and `-`. The version is an integer
from 1 with 1 to 9 digits and no leading zero. So `Text@1`, `text`, `text@0`, `a/b@1` and the
empty string are not kinds. The version of a kind is the version of its format (§8.3), not the
spec version.

### 9.2 The bytes of each kind

`put` refuses bytes that break the rule of their kind, so one object has one key:

| Kind | Bytes |
|---|---|
| `source@1` | Any bytes: the exact source file. |
| `text@1` | UTF-8 in NFC: the text of a document. |
| `prompt@1`, `reply@1` | UTF-8: the exact strings of a model call. |
| `run@N` | The run record of runner version N. Each line is one canonical JSON object (§6) and ends with a line break. |
| each other kind | One canonical JSON value (§6), with no byte after it. |

Canonical JSON has no duplicate member, no number that is not in its shortest form, and no
`NaN`. These are the kinds of JSON that the reference implementation reads or writes:

| Kind | Value |
|---|---|
| `layout@1` | The pages and the word boxes of a source. |
| `document@1` | The document model ([docs/design/document-model.md](docs/design/document-model.md) §4.1). |
| `reading@1`, `reading@2` | A reading (§9.3). |
| `schema@1`, `policy@1`, `reference@1` | The object that `admit` took (§2.3, §2.4, §2.1). |
| `pack@1` | A pack of the app (§4.8, §4.9). A built-in pack is not in the store. |
| `candidates@1`, `judgments@1`, `doubt@1` | The list that `admit` took (§2.5, §2.6, §2.1). |
| `pin@1`, `places@1`, `completeness@1`, `outline@1` | The source pin (§4.14), the places (§4.15), the completeness (§4.16) and the outline (§4.17) of a packet. |
| `receipt@1` | The receipt (§5). |
| `packet@1` | A packet (§9.3). |
| `admission@1` | An admission packet of the runner ([docs/design/runner.md](docs/design/runner.md) §8). |
| `review-policy@1`, `task@1`, `resolution@1`, `model-text@1` | The objects of the review step ([docs/design/review.md](docs/design/review.md) §5 and §7.1). |
| `review-api-state@1` | The recorded value of `agree` for the review API (§4.20). |

### 9.3 The manifest

Two objects name the other objects of one step by their keys, so no data is copied.

A **reading** names what `read` made from one source:

```json
{"format": "reading@2",
 "source": "sha256:...",
 "reader": {"name": "groundgate.read", "version": "0.17.0"},
 "options": {"pages": null},
 "text": "sha256:...", "layout": "sha256:...", "document": null,
 "warnings": ["page 1: dropped 3 words drawn outside the visible page"],
 "completeness": {"status": "complete", "missing": []},
 "source_format": "pdf"}
```

`source` and `text` are the keys of a `source@1` and a `text@1` object. `layout` is the key of
a `layout@1` object, or null for a source with no layout, such as a text file. `document` is the
key of a `document@1` object, or null. `warnings` holds the warnings of the reader in their
order. `completeness` (§4.16) and `source_format` are optional: a reading has `completeness`
from release 0.15.0 and `source_format` from release 0.16.0. `reading@1` has only the members
`format`, `source`, `reader`, `options`, `text`, `layout` and `document`.

A **packet** names the inputs and the receipt of one `admit` call:

```json
{"format": "packet@1", "spec": "1.0",
 "document": {"id": "lease-0417", "source": null, "text": "sha256:..."},
 "reading": "sha256:...",
 "schema": "sha256:...", "policy": "sha256:...",
 "references": ["sha256:..."], "packs": ["sha256:..."],
 "candidates": "sha256:...", "judgments": null,
 "receipt": "sha256:...", "run": "sha256:..."}
```

- `spec` is the spec version of the receipt (§8.1).
- `document.id`, `policy`, `reading`, `judgments` and `run` can be null. A null `policy` is an
  `admit` call with no policy. `run` is the key of the run record.
- `packs` names only the packs of the app. The receipt names the built-in packs.
- A packet has the member `doubt`, `pin`, `places`, `completeness` or `outline` only when the
  `admit` call had that input: the key of a `doubt@1`, `pin@1`, `places@1`, `completeness@1`
  or `outline@1` object. A packet without the input has no such member, so it keeps its key.

The packet key is the one handle that a user keeps. A packet never changes, so it holds no
review data: a task, a resolution and an answer log name the packet.

### 9.4 The operations

A store has five operations:

| Operation | Result |
|---|---|
| `put(kind, bytes)` | The key. Equal bytes of one kind give the same key, and the store keeps one copy. |
| `get(kind, key)` | The bytes. |
| `append(log, record)` | The head of the log: the `entry_sha256` of the new record. |
| `read(log)` | The records of the log, in order. |
| `forget(key, reason)` | Nothing. The object is removed, and the deletion is recorded. |

An operation that fails gives an error of one of three classes: **invalid** for bad input,
**not-found** for an absent object, and **store-error** for each other failure of the store. A
not-found error is also a store error.

- `put` is invalid for a string that is not a kind (§9.1), and for bytes that break the rule of
  the kind (§9.2).
- `get` and `forget` are invalid for a key that does not match `sha256:[0-9a-f]{64}`. So a
  path, a name and a key with capital letters never reach the storage.
- `get` of a key that is not in the store is not-found. `get` calculates the key again from the
  kind and the bytes, and fails with a store error on a difference. So `get` with another kind
  than the kind of `put` fails.
- `append` and `read` are invalid for a log name that breaks §9.5. `append` is invalid for a
  record that is not a JSON object, for a record with the member `sequence`, `previous` or
  `entry_sha256`, and for the log `deleted`, which only `forget` writes.
- `read` of a log with no record gives an empty list. `read` checks each link of the chain
  (§9.5), and fails with a store error on a record that breaks it.
- `forget` is invalid for an empty reason. Then the object stays, and the log `deleted` does
  not change. `forget` of a key that is not in the store is not-found and adds no record, so a
  second `forget` of one key is not-found.
- After `forget`, `get` of the key is not-found. `put` of the same bytes gives the same key
  again, and the deletion record stays. A `forget` of that key then removes the object again
  and adds a second deletion record.

### 9.5 The logs

The five operations only add to a **log**: no operation changes or removes a record. A log
name is a fixed word and zero, one or two keys:

| Log name | Records |
|---|---|
| `("answers", packet, reviewer)` | The answers of one reviewer to the tasks of one packet. `reviewer` is the key of kind `reviewer@1` over the UTF-8 of the reviewer name. |
| `("splits", set)` | The splits of one set of documents. `set` is the key of kind `set@1` over the UTF-8 of the set name. |
| `("events", profile)` | The calibration events of one profile (§4.19). `profile` is the profile digest. |
| `("deleted",)` | The deletions of the store. |

Each key of a log name matches `sha256:[0-9a-f]{64}`. A reviewer name and a set name are NFC.
So a name never becomes a path. Each other word, each other count of keys, and a value that is
not a list of strings is an invalid log name.

A record is the JSON object that `append` got, plus three members:

- `sequence`: 1 for the first record of the log, then 2, 3 and so on;
- `previous`: null for the first record, then the `entry_sha256` of the record before it;
- `entry_sha256`: the key (§9.1) of kind `W-entry@1` over the UTF-8 of the canonical JSON of
  the record with `sequence` and `previous`, and without `entry_sha256`. `W` is the word of
  the log name, so the kind is `answers-entry@1` for an answer log.

A deletion record has the members `key`, `reason` and `time`, plus the three chain members.
`time` is a UTC time with seconds, such as `2026-10-20T09:30:00Z`. `forget(key, reason)` adds
no other member.

### 9.6 The rules

1. **Name objects only by their digest.** A path or a name from a document, a reply, a manifest
   or a request never becomes a path of the storage. That data is untrusted.
2. **Version each format.** A new version is a new kind, such as `reading@2` (§8.3). A key never
   gets a new meaning.
3. **Plan for deletion.** Documents can be private, and an app can have to delete them. These
   kinds hold the text of a document, and the command `groundgate store forget` removes them
   for a packet:
   `source@1`, `text@1`, `layout@1`, `document@1`, `reference@1`, `candidates@1`, `prompt@1`,
   `reply@1`, `admission@1`, `model-text@1` and `places@1`. The command also removes the run
   record `run@N` of the packet when one of its lines holds text of the document. It removes
   the record too when the text of the document is not in the store, or when it cannot read
   the text or the schema, because then it cannot compare the lines with the text. A run
   record stays when the command cannot read its lines, or when its bytes do not match its
   key: only the record names its prompts, replies and admissions. Then the command prints
   `unchecked`, removes the rest and exits 1. Each other kind of §9.2 holds digests, values,
   offsets, codes and questions, and no document text other than the values. Those objects
   stay, with the answer logs. `groundgate store forget --all` removes those objects and the
   logs of the packet too, but an object that another packet names stays. An object of a kind
   of the list above, and a run record that holds text, get no such protection, with or
   without `--all`. The same text has one key, so two packets can name one object: the
   command removes that object for the two packets. The full procedure of the command, with
   the steps for a run record that stays, is in the design note, §8.
4. **Do not store page images.** No kind holds a crop of a page.
5. **Encryption at rest belongs to the app.** The contract does not ask for it.
6. **Use one layout for review and calibrate.** A review answer becomes a calibration label
   with no conversion.

The folder layout, the locks, a torn last line of a log, the views and the `run_keys` of a
deletion record are rules of the folder store of the reference implementation (the design note,
§7). They are not part of this contract. The folder store also has two methods that are not
operations of the contract, and `groundgate store forget --all` uses them: `forget_log` removes
a log, and `forget_records` removes records of a splits log or an events log and writes the
other records as a new chain. Each one adds a deletion record with the member `log` in place of
`key`, and `forget_records` adds the count `records`.

### 9.7 The vectors and compatibility

[`conformance/store/vectors.json`](conformance/store/vectors.json) holds the contract as
vectors, in the format `groundgate-store-vectors@1`. Each vector has an `id` and a list of
`steps`: one operation with its inputs and its expected result or error class.
[conformance/store/README.md](conformance/store/README.md) defines the file, the runner and
the report. A backend meets the contract when each vector passes on a new, empty store.

A release only adds to this contract, as §8.3 permits for a format:

- A release only adds vectors. The steps of a vector `id` never change: each input, and each
  expected result or error class, stays. No vector is removed.
- A release can add a kind, a log word and an optional member of a reading or of a packet. A
  vector for one of these is a new vector.
- A change of the steps of a vector, a removed vector, another key formula, or another result
  or error class for an input that a vector fixes needs the next version of the file format,
  `groundgate-store-vectors@2`.

So a backend that passes the vectors of one release passes the same vectors of each later
release with the same file format. `conformance/store/vectors.lock` lists the SHA-256 of the
steps of each vector, and a test fails when the steps of a vector change, when a vector is
removed, or when a vector is not in the list.
