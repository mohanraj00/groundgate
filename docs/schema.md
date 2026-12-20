# How to write a schema

Release: 1.4.0 (spec 1.0).

The schema tells groundgate what each field means: its type, its unit, its bounds, and how the
text may state it. groundgate checks every candidate value against its field. A good schema
admits a right value and sends a doubtful one to a person. This page shows how to write one.
[SPEC.md](../SPEC.md) §2.3 and §4 are the normative rules, and the
[guide](guide.md#schema) has the short reference table.

A schema is an object with `fields` and, optionally, `units`, `relations` and `checks`. This is a minimal
one, with one candidate that quotes its evidence:

```python
import groundgate as gg

text = "The late filing penalty is $485 for each return."
schema = {"fields": {"late_penalty": {"type": "integer", "unit": "USD"}}}
candidates = [
    {
        "id": "c1",
        "field": "late_penalty",
        "value": "485",
        "unit": "USD",
        "evidence": [{"text": "$485"}],
    }
]
receipt = gg.admit(text, schema, candidates)
print(receipt.decisions[0].outcome)
print(gg.jcs(gg.Schema.from_dict(schema).to_dict()))
```

```text
admitted
{"fields":{"late_penalty":{"aliases":null,"columns":null,"comparator":"eq","keys":null,"markers":null,"maximum":null,"minimum":null,"multiple":false,"required":false,"type":"integer","unit":"USD"}},"units":{}}
```

`gg.Schema.from_dict` adds the defaults, and `gg.jcs` writes the result as canonical JSON. The
receipt's `schema_sha256` is the digest of that object. So a schema that writes a default and a
schema that omits it have the same digest.

The examples below share two helpers. `cite` makes a candidate whose value item is a quote, and
`show` prints one line for each decision:

```python
def cite(cid, field, value, quote, unit=None, **extra):
    """A candidate whose value item is a quote. groundgate finds the quote in the text."""
    candidate = {"id": cid, "field": field, "value": value, "evidence": [{"text": quote}]}
    if unit is not None:
        candidate["unit"] = unit
    return {**candidate, **extra}


def show(receipt):
    """Print one line for each decision, in the order of the candidate ids."""
    for d in sorted(receipt.decisions, key=lambda d: d.candidate_id):
        value = "-" if d.value is None else d.value
        notes = [f"key={d.key}"] if d.key else []
        notes += d.codes
        if d.missing:
            notes.append("missing=" + ",".join(d.missing))
        print(f"{d.candidate_id:<4}{d.outcome:<20}{value:<14}{' '.join(notes)}".rstrip())
```

## Fields

Each field has a `type`. The default is `number`.

Each field can have a `description`: a non-blank string with no length limit. It has no effect
on a decision, but changes the schema digest. `gg.extractor_schema` includes it in the description
of that field's candidate shape, along with its aliases when present.

| `type` | Accepts | Rejects |
|---|---|---|
| `number` | One decimal number: `"485"`, `"0.5"`, `"-12"`, `"7,000"`, or a JSON integer. | A JSON float such as `0.5`, a unit in the value (`"$485"`, `"485 USD"`), an exponent (`"1e3"`), a fraction (`"1/2"`). |
| `integer` | The same, with an integral value: `"485"`, `"485.0"`, `485`. | `"485.5"`, and everything that `number` rejects. |
| `string` | A non-blank string. | A JSON integer, and a string that is blank after whitespace normalisation. |

groundgate reads a candidate value with the rules that it uses for numbers in the text
([SPEC §4.1](../SPEC.md)). The value must be one number token and nothing else. Commas in groups
of three, or in the Indian grouping, are allowed. The decision then carries the canonical value:
no grouping, no trailing zeros after the decimal point. So `"7,000"`, `7000` and `"7000.00"` are
all `7000`.

Send a decimal as a string. A JSON number with a fraction is a float, and a float cannot hold
every decimal exactly. So step 1 rejects it with `CANDIDATE_INVALID`. It also rejects `1.0` and
`1e0`, because an integer has no fraction and no exponent in its text. Write `1`.

Send a large integer as a string too. A JSON integer must be in [-(2^53-1), 2^53-1]
([SPEC §6](../SPEC.md)). An integer outside this range anywhere in a candidate makes the packet
invalid. `PacketError` names the path of the value, before any digest is computed. The same check
covers the document id, references, judgments, the policy and a schema bound. A string such as
`"12500000000000000"` has no limit. The packet is also invalid if an input holds NaN or an
infinity, or a list or an object at a depth of more than 500.

`minimum` and `maximum` are bounds, each a decimal string or a JSON integer. Both are inclusive.
A value outside them is rejected `RANGE_INVALID`, before groundgate reads the evidence. Use bounds
for values that cannot be right, such as a negative age or a rate above 100 percent.

```python
text = "The late filing penalty is $485 for each return. The interest rate is 8 percent."
schema = {
    "fields": {
        "late_penalty": {"type": "integer", "unit": "USD", "minimum": 0},
        "interest_rate": {"type": "number", "unit": "%", "minimum": "0", "maximum": "100"},
    }
}
candidates = [
    cite("p1", "late_penalty", "485", "$485", "USD"),
    cite("p2", "late_penalty", 485, "$485", "USD"),
    cite("p3", "late_penalty", "485.00", "$485", "USD"),
    cite("p4", "late_penalty", "$485", "$485", "USD"),
    cite("p5", "late_penalty", "485.5", "$485", "USD"),
    cite("r1", "interest_rate", "8", "8 percent", "%"),
    cite("r2", "interest_rate", 8.0, "8 percent", "%"),
    cite("r3", "interest_rate", "800", "8 percent", "%"),
]
show(gg.admit(text, schema, candidates))
```

```text
p1  admitted            485
p2  admitted            485
p3  admitted            485
p4  rejected            -             TYPE_INVALID
p5  rejected            485.5         TYPE_INVALID
r1  admitted            8
r2  rejected            -             CANDIDATE_INVALID
r3  rejected            800           RANGE_INVALID
```

`p1`, `p2` and `p3` have the same canonical value, so they do not conflict. `p4` holds a unit,
and `p5` is not integral. `r3` is above the maximum, so groundgate does not search the text
for it.

## Units

`unit` is the unit code that the value must carry. The candidate must send the same code in its
`unit`, or it is rejected `UNIT_INVALID`. Then groundgate looks for a form of the unit next to
the number in the text.

The built-in table ([SPEC §4.3](../SPEC.md)):

| Code | Prefix | Suffix |
|---|---|---|
| `USD` | `$`, `US$` | `USD`, `dollars` |
| `EUR` | `€` | `EUR`, `euros` |
| `GBP` | `£` | `GBP` |
| `INR` | `₹`, `Rs.`, `Rs` | `INR`, `rupees` |
| `%` | | `%`, `percent` |
| `mg`, `mcg`, `g`, `kg`, `mL`, `L` | | the code itself |
| `hours`, `days`, `weeks`, `months`, `years`, `minutes` | | the code, its singular, and `-<singular>` |

A unit is at a number when one of these is true:

- A prefix ends at the start of the number. Whitespace between them is allowed, so `$ 485` is
  USD.
- The first suffix after the number is one of the unit's suffixes. It must start within
  `unit_window` code points (24 by default) and lie wholly inside the number's sentence.

Only the first suffix of any unit counts. In "10 mcg (maximum 500 mg)", the 10 is mcg and never
mg. A number without a unit of its own takes the next one, so `mg` is at the 25 in "25 or 50 mg".
A suffix that starts with a letter must not follow another letter in the text after the number.
A suffix that ends with a letter must not have a letter or digit directly after it. So `g` is not
at the 5 in "5 grams", but `mg` is at the 500 in "500mg".

**Custom units.** Add a code under `units` with its `prefix` and `suffix` lists. A code that is
also in the built-in table replaces the built-in forms. Each list holds non-blank strings, and an
absent list is empty.

```json
{"fields": {"cuff_pressure": {"unit": "mmHg"}},
 "units": {"mmHg": {"suffix": ["mmHg", "mm Hg"]}}}
```

Do not write a suffix that holds a dot and a space, such as `in. Hg`. The dot and the space end
the sentence, and the whole suffix must lie inside the number's sentence. So that suffix never
matches. Write the forms without the dot, or accept that the value goes to review.

**Per-units.** A dose such as "10 mg/kg" is not a dose in mg. When `/` or `per` follows the suffix,
with a body-size or volume unit after it (`kg`, `lb`, `m2`, `mL`, `L` and their long forms), the
suffix is a per-unit and does not count. So `mg` is not at "10 mg/kg", "75 mg/m2" or
"250 mg/5 mL". A time keeps the unit: "200 mg/day" is mg. Give a weight-based dose its own code,
with the per-unit as its suffix.

**A unit with no forms.** A code with no prefixes and no suffixes is at every number. That holds
for a code that is not in the table, such as `IU`, and for a code that the schema gives two empty
lists. The unit check is then vacuous. If you want the check, give the code its forms.

Two outcomes tell you that a unit is not where the field expects it:

- `UNIT_NOT_IN_EVIDENCE` rejects the value. Another unit is next to the number, such as mcg for an
  mg field, or a per-unit.
- `PART_MISSING` with `missing=unit` sends the value to review. No unit form is next to the
  number: the text writes a form that is not in the table, or the suffix is too far away or in the
  next sentence. A `unit` item can supply the unit (see [Field aliases](#field-aliases)).

```python
text = (
    "Give 10 mcg (maximum 500 mg) each day. "
    "For children, give 15 mg/kg once daily. "
    "The cuff read 120 mm Hg. The gauge read 30 in. Hg at noon. "
    "The tablet holds 400 IU of vitamin D. The daily limit is 4,000 for adults."
)
schema = {
    "fields": {
        "dose_mcg": {"unit": "mcg"},
        "dose_mg": {"unit": "mg"},
        "dose_per_kg": {"unit": "mg/kg"},
        "cuff_pressure": {"unit": "mmHg"},
        "gauge_pressure": {"unit": "inHg"},
        "vitamin_d": {"unit": "IU"},
        "daily_limit": {"unit": "mg"},
    },
    "units": {
        "mg/kg": {"suffix": ["mg/kg"]},
        "mmHg": {"suffix": ["mmHg", "mm Hg"]},
        "inHg": {"suffix": ["inHg", "in. Hg"]},
    },
}
candidates = [
    cite("u1", "dose_mcg", "10", "10 mcg", "mcg"),
    cite("u2", "dose_mg", "10", "10 mcg", "mg"),
    cite("u3", "dose_per_kg", "15", "15 mg/kg", "mg/kg"),
    cite("u4", "dose_mg", "15", "15 mg/kg", "mg"),
    cite("u5", "cuff_pressure", "120", "120 mm Hg", "mmHg"),
    cite("u6", "gauge_pressure", "30", "30 in. Hg", "inHg"),
    cite("u7", "vitamin_d", "400", "400 IU", "IU"),
    cite("u8", "daily_limit", "4000", "4,000", "mg"),
]
show(gg.admit(text, schema, candidates))
```

```text
u1  admitted            10
u2  rejected            10            UNIT_NOT_IN_EVIDENCE
u3  admitted            15
u4  rejected            15            UNIT_NOT_IN_EVIDENCE
u5  admitted            120
u6  needs_verification  30            PART_MISSING missing=unit
u7  admitted            400
u8  needs_verification  4000          PART_MISSING missing=unit
```

`u7` is admitted only because `IU` has no forms. The text could say "400 tablets" and the check
would still pass.

### A unit in the column heading

A table often writes its unit one time, above the column. Set `unit_heading` on the field (1.3.0),
and ask your model for a unit item on that heading. Then the gate takes the unit from it:

```python
import groundgate as gg

table = "Product\tRate (%)\nWidget\t0.5\nGadget\t0.7\n"
rate = {"type": "number", "unit": "%", "aliases": ["Gadget"], "unit_heading": True}
found = {
    "field": "rate",
    "value": "0.7",
    "unit": "%",
    "evidence": [
        {"role": "value", "text": "0.7"},
        {"role": "field", "text": "Gadget"},
        {"role": "unit", "text": "Rate (%)"},
    ],
}
print(gg.admit(table, {"fields": {"rate": rate}}, [found]).decisions[0].outcome)
```

```text
admitted
```

Without `unit_heading`, this value goes to review with `UNIT_CITATION_INVALID`. The heading must be
clear: it holds only the unit, as `Percent` or `USD`, or it ends with the unit in brackets, as
`Rate (percent)` or `Price (USD)`. `Percent of change (points)` is not clear. The heading must be
the first line of the table and in the column of the value, and each line down to the value must
have the same number of cells (SPEC 4.6). It is off by default, because a table can mix units in
one column: the gate believes the heading for each bare number below it. The policy member
`"extra_checks": ["heading_unit_between"]` (1.4.0) stops the heading at a cell of another unit, as
a `%` cell under a `USD` heading.

A long table often repeats its heading at the top of each page. The PDF reader starts each page
with a page break (`\f`), and a page break stops the heading. Set `"unit_heading_page_start": true`
on the field (1.4.0) to let a heading line start a page. If the line before the heading holds a tab,
the table must continue: the rows before the heading on the page before are rows of numbers, and
above them is the same heading. Each row between the heading and the value is a row of numbers too,
and the field item is in the first cell of the value's row. Set the member only when your
documents repeat the heading of the same table, because two tables with the same heading look the
same to the gate.

## Comparators

`comparator` says what the field means relative to the number in the text. The default is `eq`.

| Comparator | The field holds | Qualifiers that imply it, for example |
|---|---|---|
| `eq` | the number itself | none |
| `gt` | a bound that the quantity exceeds | more than, above, over, exceeds |
| `ge` | a minimum | at least, minimum of, or more, or older |
| `lt` | a bound that the quantity stays below | less than, below, under |
| `le` | a maximum | up to, maximum of, at most, no more than, or less |
| `approx` | an estimate | about, approximately, around, nearly |
| `range` | one end of a range | between, or a second number after `to`, `through` or `-` |

groundgate searches for a qualifier in the value's sentence, up to 40 code points before and after
the value, and not past the next number. If a qualifier applies and its comparator differs from
the field's, the fact is flagged `QUALIFIED_VALUE`. A negation inverts a qualifier, so "may not
exceed $19,000" is `le`. A tab and then a `-` directly before a digit is the sign of the number in
the next table cell, not a range (spec 0.12). SPEC §4.2 has the full lists.

For an `and` range, `between` can stand up to six words before the first number. Each word
holds only letters and combining marks, and only whitespace separates them, in one
sentence. Both numbers then get
the `range` qualifier. "between the ages of 18 and 65" is a range. "between the minimum and
maximum permitted adult ages 18 and 65" has seven words, so it is not.

Set the comparator when the field is a limit. A field for a maximum deduction is `le`, so "up to
$2,500" admits. The same text on an `eq` field goes to review. That is right: on an `eq` field,
"up to $2,500" does not state the value. A value with no qualifier admits on every comparator.

```python
text = (
    "You can deduct up to $2,500 of interest. "
    "Patients must be at least 18 years old. "
    "The study enrolled adults between the ages of 18 and 65 years. "
    "The filing fee is $50."
)
schema = {
    "fields": {
        "max_deduction": {"type": "integer", "unit": "USD", "comparator": "le"},
        "deduction_eq": {"type": "integer", "unit": "USD"},
        "min_age": {"type": "integer", "unit": "years", "comparator": "ge"},
        "enrolled_age_low": {"type": "integer", "unit": "years", "comparator": "range"},
        "enrolled_age_high": {"type": "integer", "unit": "years", "comparator": "range"},
        "enrolled_age_eq": {"type": "integer", "unit": "years"},
        "max_filing_fee": {"type": "integer", "unit": "USD", "comparator": "le"},
    }
}
candidates = [
    cite("q1", "max_deduction", "2500", "$2,500", "USD"),
    cite("q2", "deduction_eq", "2500", "$2,500", "USD"),
    cite("q3", "min_age", "18", "18 years", "years"),
    cite("q4", "enrolled_age_low", "18", "18 and 65", "years"),
    cite("q5", "enrolled_age_high", "65", "65 years", "years"),
    cite("q6", "max_filing_fee", "50", "$50", "USD"),
    cite("q7", "enrolled_age_eq", "65", "65 years", "years"),
]
show(gg.admit(text, schema, candidates))
```

```text
q1  admitted            2500
q2  needs_verification  2500          QUALIFIED_VALUE
q3  admitted            18
q4  admitted            18
q5  admitted            65
q6  admitted            50
q7  needs_verification  65            QUALIFIED_VALUE
```

## Lists and conflicts

A field holds one value by default. If two candidates for it pass the checks with different
canonical values, both are flagged `CONFLICTING_CANDIDATES`. groundgate never picks one. Send
the candidates of several extractors to one `admit` call, and a disagreement becomes a flag.

A rejected candidate does not conflict, and two candidates with the same value do not conflict.
If the field holds a list, such as the strengths of a tablet, set `multiple` to `true`. Then
different values do not conflict.

```python
text = "Tablets come in 5 mg, 10 mg and 20 mg. The usual dose is 10 mg once daily."
schema = {
    "fields": {
        "strengths": {"unit": "mg", "multiple": True},
        "usual_dose": {"unit": "mg"},
    }
}
candidates = [
    cite("s1", "strengths", "5", "5 mg", "mg"),
    cite("s2", "strengths", "10", "10 mg", "mg"),
    cite("s3", "strengths", "20", "20 mg", "mg"),
    cite("d1", "usual_dose", "10", "dose is 10 mg", "mg"),
    cite("d2", "usual_dose", "20", "20 mg", "mg"),
    cite("d3", "usual_dose", "40", "10 mg", "mg"),
]
show(gg.admit(text, schema, candidates))
```

```text
d1  needs_verification  10            CONFLICTING_CANDIDATES
d2  needs_verification  20            CONFLICTING_CANDIDATES
d3  rejected            40            VALUE_NOT_IN_EVIDENCE
s1  admitted            5
s2  admitted            10
s3  admitted            20
```

`d1` and `d2` disagree, so a person picks. `d3` is rejected, so it does not add a conflict.

## Required fields and coverage

Set `required` to `true` for a field that every document must have. If no candidate of a required
field is admitted or flagged, the receipt's `coverage` lists the field with
`REQUIRED_FIELD_MISSING`. This is a finding about the document, not a decision. It is per field:
on a keyed field, one key with a value is enough.

```python
text = "The annual fee is $95."
schema = {
    "fields": {
        "annual_fee": {"type": "integer", "unit": "USD", "required": True},
        "late_fee": {"type": "integer", "unit": "USD", "required": True},
        "foreign_fee": {"type": "number", "unit": "%", "required": True},
        "notes": {"type": "string"},
    }
}
candidates = [
    cite("f1", "annual_fee", "95", "$95", "USD"),
    cite("f2", "late_fee", "40", "$95", "USD"),
]
receipt = gg.admit(text, schema, candidates)
show(receipt)
print(receipt.coverage)
```

```text
f1  admitted            95
f2  rejected            40            VALUE_NOT_IN_EVIDENCE
(('foreign_fee', 'REQUIRED_FIELD_MISSING'), ('late_fee', 'REQUIRED_FIELD_MISSING'))
```

`late_fee` has a candidate, but it is rejected, so the field is still missing. `notes` is not
required, so it is not listed.

## Keyed fields

Some fields have one value for each condition: a starting dose for each indication, a limit for
each tax year. Give such a field `keys`, in the document's words. Each candidate then names its
key in `key`. A candidate with no `key`, or with a key that is not exactly one of the list, is
rejected `KEY_INVALID`. Case counts in this comparison.

```json
{"fields": {"starting_dose": {"unit": "mg", "keys": ["hypertension", "heart failure"]}}}
```

A **key mention** is an occurrence of a key in the text. It matches without regard to case, a
space in the key matches any whitespace run in the text, and no letter or digit may touch it. A
dash in the key matches a hyphen, a non-breaking hyphen, a figure dash or an en dash. Between
two letters it also matches a dash at the end of a line, so "out-of-\npocket" is a mention of
"out-of-pocket". A minus sign and an em dash match only themselves (spec 0.10).
groundgate then reads which keys the text puts at the value:

1. The keys mentioned in the value's sentence.
2. If the sentence mentions none, the key of the nearest mention before the value. A heading such
   as "2.2 Heart Failure" reaches every value under it, until the text mentions another key.
3. A label line stops that reach. A label line has 12 words or less, no `.` or `;` before a space
   or a line end, and a blank line after it. A blank line or the start of the text comes before
   it. "Dosing notes" and "Adults" are label lines. A value under one has no key, with one
   exception (spec 0.8): the key still reaches a value in a table with one number column, when
   no page break comes between them, the value's line holds a tab before the value, and each line
   after the mention holds at most one number after its first tab. So "As of September 30, 2025",
   then "Assets:", then "Cash\t100" puts 2025 at 100.
4. In a table sentence, only the value's own line counts. A table sentence holds 3 or more line
   breaks and mentions 2 or more keys of the field.

If the candidate's key is not one of these keys, the fact is flagged `KEY_NOT_AT_VALUE`. If the
candidate also has no key item, the decision lists `key` in `missing`. Two candidates conflict
only when they share a key. The receipt echoes the key.

```python
text = (
    "2.1 Hypertension\n\n"
    "The starting dose is 10 mg once daily.\n\n"
    "2.2 Heart Failure\n\n"
    "Dosing notes\n\n"
    "The starting dose is 5 mg once daily.\n\n"
    "For angina, give 15 mg once daily."
)
schema = {
    "fields": {"starting_dose": {"unit": "mg", "keys": ["hypertension", "heart failure", "angina"]}}
}
candidates = [
    cite("k1", "starting_dose", "10", "10 mg", "mg", key="hypertension"),
    cite("k2", "starting_dose", "5", "5 mg", "mg", key="heart failure"),
    cite("k3", "starting_dose", "15", "15 mg", "mg", key="angina"),
    cite("k4", "starting_dose", "15", "15 mg", "mg", key="hypertension"),
    cite("k5", "starting_dose", "15", "15 mg", "mg", key="Angina"),
    cite("k6", "starting_dose", "15", "15 mg", "mg"),
]
show(gg.admit(text, schema, candidates))
```

```text
k1  needs_verification  10            key=hypertension CONFLICTING_CANDIDATES
k2  needs_verification  5             key=heart failure KEY_NOT_AT_VALUE missing=key
k3  admitted            15            key=angina
k4  needs_verification  15            key=hypertension KEY_NOT_AT_VALUE CONFLICTING_CANDIDATES missing=key
k5  rejected            15            key=Angina KEY_INVALID
k6  rejected            15            KEY_INVALID
```

`k2` has the right key, but the label line "Dosing notes" stops the heading, so a person checks
it. `k4` names a key that the text does not put at 15 mg. It also conflicts with `k1`, because
both passed with the key `hypertension`.

**Tables.** A table flattened to one cell on each line puts no key at its values. The extractor
can cite the key with a `key` item, such as the column header "2024". A key item puts its key at
the value only by the **column rule**: the key is the n-th key of its header, and the value is the
n-th cell after the row label. The row label is the candidate's `field` item, so the field needs
`aliases`. [Tables](howto/tables.md) shows the rule at work, and the
[10-K schema](#a-10-k-income-statement) below uses it.

## Field aliases

`aliases` are the field's names in the document's words, such as "loss from operations" for an
operating income field. They follow the same rules as `keys`. groundgate uses them for one
thing: to check a `field` item. A field item is the extractor's quote of the words that name the
value, such as a table row label.

A field item passes when it holds a mention of one of the aliases and ends before the value. It
must also be at the value: on its row with no letter between it and the number, or in the value's
sentence with no number between them. Otherwise it fails with `FIELD_CITATION_INVALID`.

A table row has a tab between its cells. A field item in the first cell, such as the question
"What is the overall deductible?", passes for a value in the next cell, such as "In-Network:
Individual $850". At most 4 words can stand before the value in that cell, with no number, no
sentence end and no alias of a field. A field item in the first cell does not pass for a value
in a later cell or on a later line, unless no letter stands between them (spec 0.10). The
answer cell can hold a number that is not the answer, as in "Not covered, see note 3". Give such
a field a `unit` or a `minimum` and `maximum` to stop it. A field
with no `aliases` does not check its field item. That item adds no flag, but it does not pass.
A candidate can cite up to 8 field items, such as a row label and a column header. One passing
item is enough, and the flag comes only when none passes (spec 0.10).

Two other checks need a passing field item:

- The column rule for keys (above).
- A `unit` item. A unit item supports a unit that is not next to the number, such as the `$` at
  the top of a column. It passes only when it comes before the value, the field item passes, and
  it is at a unit place of the value: on the value's line, in a caption line before the table
  with no tab and no number, or in the value's column on an earlier line of the same table
  (spec 0.7, #164). A unit item that repeats the unit next to the number, such as the `$` of
  `$ 4,210`, passes with no field item.
  In the value's column, a `$` on the first row also passes for a row of counts below it, when
  the field item passes on that row.

```python
text = "Segment results (all amounts in $)\n\nNet sales\t4,210\nCost of sales\t2,950"


def segment_candidate(cid, field_quote):
    return {
        "id": cid,
        "field": "net_sales",
        "value": "4210",
        "unit": "USD",
        "evidence": [
            {"text": "4,210"},
            {"role": "unit", "text": "$"},
            {"role": "field", "text": field_quote},
        ],
    }


no_aliases = {"fields": {"net_sales": {"type": "integer", "unit": "USD"}}}
with_aliases = {
    "fields": {"net_sales": {"type": "integer", "unit": "USD", "aliases": ["net sales"]}}
}
show(gg.admit(text, no_aliases, [segment_candidate("a1", "Net sales")]))
show(gg.admit(text, with_aliases, [segment_candidate("a2", "Net sales")]))
show(gg.admit(text, with_aliases, [segment_candidate("a3", "Cost of sales")]))
show(gg.admit(text, with_aliases, [cite("a4", "net_sales", "4210", "4,210", "USD")]))
```

```text
a1  needs_verification  4210          UNIT_CITATION_INVALID
a2  admitted            4210
a3  needs_verification  4210          UNIT_CITATION_INVALID FIELD_CITATION_INVALID
a4  needs_verification  4210          PART_MISSING missing=unit
```

`a1` fails its unit item, because the field has no aliases. `a2` cites the row and the unit, and
is admitted. `a3` cites another row. `a4` cites no unit at all, so the unit is missing.

## String fields

A `string` field holds text, such as a dosage form or a filing status. Its value matches when it
is a substring of the evidence text. Before the comparison, groundgate collapses every whitespace
run to one space on both sides. Case counts, so "oral tablets" does not match "Oral Tablets".

A string field reads no qualifiers and no scale words. "up to 30 days" on a string field is the
text itself, not a limit. Step 4 rejects a JSON integer, and a string that is blank, with
`TYPE_INVALID`.

```python
text = "Dosage form: Oral   Tablets. Store opened bottles for up to 30 days."
schema = {"fields": {"dosage_form": {"type": "string"}, "storage": {"type": "string"}}}
candidates = [
    cite("t1", "dosage_form", "Oral Tablets", "Oral   Tablets"),
    cite("t2", "dosage_form", "oral tablets", "Oral   Tablets"),
    cite("t3", "storage", "up to 30 days", "up to 30 days"),
    cite("t4", "storage", 30, "30 days"),
    cite("t5", "storage", "  ", "30 days"),
]
show(gg.admit(text, schema, candidates))
```

```text
t1  admitted            Oral Tablets
t2  rejected            oral tablets  VALUE_NOT_IN_EVIDENCE
t3  admitted            up to 30 days
t4  rejected            -             TYPE_INVALID
t5  rejected            -             TYPE_INVALID
```

## Date fields

A `date` field holds a calendar date, such as an effective date or a filing date. The candidate
value is the date in the normal form `YYYY-MM-DD`. The field lists the formats that the text can
use in `formats`, and `minimum` and `maximum` are optional dates in the normal form. These are
the formats ([SPEC §4.11](../SPEC.md)):

| Format | Example |
|---|---|
| `YYYY-MM-DD` | `2025-07-01` |
| `D/M/YYYY` | `1/7/2025`, `01/07/2025` |
| `M/D/YYYY` | `7/1/2025` |
| `D.M.YYYY` | `1.7.2025` |
| `D Month YYYY` | `1 July 2025`, `1st Jul. 2025` |
| `Month D, YYYY` | `July 1, 2025`, `Jul 1 2025` |

groundgate admits a date only when the cited text gives the same date in a format of the field.
A date in another format of the table is rejected `DATE_FORMAT_UNDECLARED`, and a date outside
the bounds `DATE_OUT_OF_RANGE`. When the field lists `D/M/YYYY` and `M/D/YYYY`, a date such as
`03/04/2025` reads as 3 April and as 4 March. The decision then gets `DATE_AMBIGUOUS`, and a
person checks it. List one of the two orders when the documents use one.

```python
text = "The rule is in force from 1 July 2025. It was issued on 03/04/2025."
schema = {
    "fields": {
        "effective_from": {
            "type": "date",
            "formats": ["YYYY-MM-DD", "D Month YYYY"],
            "minimum": "1990-01-01",
            "maximum": "2100-12-31",
        },
        "issued": {"type": "date", "formats": ["D/M/YYYY", "M/D/YYYY"]},
    }
}
candidates = [
    cite("e1", "effective_from", "2025-07-01", "1 July 2025"),
    cite("e2", "effective_from", "1 July 2025", "1 July 2025"),
    cite("e3", "effective_from", "2025-01-07", "1 July 2025"),
    cite("e4", "effective_from", "2101-07-01", "1 July 2025"),
    cite("e5", "effective_from", "2025-04-03", "03/04/2025"),
    cite("i1", "issued", "2025-04-03", "03/04/2025"),
]
show(gg.admit(text, schema, candidates))
```

```text
e1  admitted            2025-07-01
e2  rejected            -             TYPE_INVALID
e3  rejected            2025-01-07    VALUE_NOT_IN_EVIDENCE
e4  rejected            2101-07-01    DATE_OUT_OF_RANGE
e5  rejected            2025-04-03    DATE_FORMAT_UNDECLARED
i1  needs_verification  2025-04-03    DATE_AMBIGUOUS
```

`e2` is not in the normal form. `e3` reads the day as the month. `e5` cites a format that
`effective_from` does not list. A `date` field has no unit, and it reads no qualifier and no
scale word. A relation cannot name a `date` field.

## Relations

A value can be in the document and still belong to another field. A relation between fields is a
check of that error that needs no model (spec 0.10, #321). It says that a total equals the sum of
its parts, such as "assets equal liabilities plus equity". After the other checks, groundgate
adds the values that passed. If the relation fails, each of its values goes to review with
`RELATION_FAILED`, because groundgate cannot tell which value is wrong. If it holds, it admits
nothing more.

```python
text = (
    "In 2025, total assets were $1,500, total liabilities were $900 and total equity was $600. "
    "In 2024, total assets were $1,400, total liabilities were $900, total equity was $500 "
    "and cash was $450."
)
money = {"type": "integer", "unit": "USD", "keys": ["2025", "2024"]}
schema = {
    "fields": {"assets": money, "liabilities": money, "equity": money},
    "relations": [
        {
            "id": "balance",
            "total": "assets",
            "parts": [{"field": "liabilities"}, {"field": "equity"}],
        }
    ],
}
candidates = [
    cite("a25", "assets", "1500", "$1,500", "USD", key="2025"),
    cite("l25", "liabilities", "900", "$900", "USD", key="2025"),
    cite("e25", "equity", "600", "$600", "USD", key="2025"),
    cite("a24", "assets", "1400", "$1,400", "USD", key="2024"),
    cite("l24", "liabilities", "900", "liabilities were $900, total equity", "USD", key="2024"),
    cite("e24", "equity", "450", "$450", "USD", key="2024"),
]
receipt = gg.admit(text, schema, candidates)
show(receipt)
for r in receipt.relations:
    print(r.id, r.key, r.holds, r.difference, r.allowance)
```

```text
a24 needs_verification  1400          key=2024 RELATION_FAILED
a25 admitted            1500          key=2025
e24 needs_verification  450           key=2024 RELATION_FAILED
e25 admitted            600           key=2025
l24 needs_verification  900           key=2024 RELATION_FAILED
l25 admitted            900           key=2025
balance 2024 False 50 1.5
balance 2025 True 0 1.5
```

In 2024 the equity candidate took the cash figure. The relation fails by 50, so all three values
of 2024 go to review. The relation runs once for each key that all of its fields list. It
applies only when each field has values that passed, all with one value. A rejected value or a
conflict (`CONFLICTING_CANDIDATES`) stops it, and then nothing changes.

`difference` is the total minus the parts. `allowance` is how far apart they can be, for
rounding: half of one unit of the last written digit of each value. A value in thousands, such as
"$1,250" under "(in thousands)", has the unit 1000, so the allowance grows to 500 for that value.
A value such as "$1 billion" has the unit 10^9. So a relation catches less on values that the
document rounds a lot.

Each part has a `factor`, `"1"` by default. `"-1"` subtracts the part, as in "net pay equals gross
pay minus tax". A factor such as `"0.001"` changes the unit of a part, as from mg to g. If a part
has another unit than the total, it must give a factor. `tolerance` adds to the allowance, in the
unit of the total, and is `"0"` by default. The fields of a relation are numbers, not `multiple`,
and all of them have `keys` or none of them. [SPEC.md](../SPEC.md) §3.4 has the rules.

A factor or a tolerance has at most 1,000,000 digits before the decimal point, or the schema is
invalid. The same limit applies to the difference and the allowance. If one of them has more
digits, the relation fails, its values go to review, and the receipt gives `difference` and
`allowance` as null. So a document with a total of 1,000,001 nines gets a decision, not an error.

## Records and document sets

A `record` field holds an array of records, such as the rows of a price list (#613). Its
`members` are fields with the usual rules. A member with `required` true must have a value in
each record. A candidate for a member names the field as `<record field>.<member>`, and gives
`record`: the id of its row, which the extractor chooses. Each member value is decided as the
value of a field. Then the receipt gets one line for each record in `records`
([SPEC §4.12](../SPEC.md)).

A record is admitted only when each required member has an admitted value. A row without a
required value is rejected `RECORD_MEMBER_MISSING`. A member with two values is
`RECORD_MEMBER_CONFLICT`, and values from two texts are `RECORD_SOURCE_MIXED`. If the policy
maps a proposer to `corroborate` and the gate rejects its value for a member, the record goes to
review with `RECORD_MEMBER_REJECTED` (spec 0.13). An example is `n/a` in a cell that the
structure reader proposes. The record line then names the codes in `rejected`. Each value of a
record that is not admitted gets `RECORD_NOT_ADMITTED`, so it does not go to the export alone.

From 1.4.0, the policy member `"extra_checks": ["rejected_member"]` applies this rule to each
proposer (#906). A rejected value of a member then sends its record to review when no other
value of that member passed. An example is a model reply that gives `n/a` for a member.

A null member can also send its record to review (spec 1.0, #820). If the gate finds the row of
the record and the column of the member in the text, and the cell there has text, the record gets
`RECORD_MEMBER_UNREAD`. The record line then gives the span of the cell in `unread`. The gate
finds the column from the other rows of the same table, or from a header line that holds the
aliases of the members. It never uses the order of the members in the schema. If the quote of a
value covers several cells and the value is in two or more of them, the gate reads the one in the
column of the member (#824). If it cannot find the row or the column, the record does not change.
A dash or `n/a` in the cell is text, so the record goes to review.

A later document that amends the document, such as a corrigendum, is a reference with `set`: its
position in the document set ([SPEC §4.13](../SPEC.md)). The schema member `checks` compares the
records of the set. There are three kinds:

| Check | What it does | Code when it fails |
|---|---|---|
| `replace` | A record of a later document replaces each earlier record with the same `member` value. | `SET_REPLACES_NOTHING`: the later record replaces nothing. |
| `unique` | After the replacements, no two records have the same `member` value. | `SET_DUPLICATE` |
| `agree` | After the replacements, records of two documents with the same `member` value have equal values for each member in `compare`. | `SET_CONFLICT` |

```python
text = "Price list 2026\nA-100 Hinge $4.20\nB-200 Bracket $12.50\nC-300 Latch $7.75\n"
corrigendum = "Corrigendum 1.\nB-200 Bracket: read $14.00.\nD-400 Clamp: read $3.10.\n"
schema = {
    "fields": {
        "items": {
            "type": "record",
            "members": {
                "code": {"type": "string", "required": True},
                "unit_price": {"type": "number", "unit": "USD", "required": True},
            },
        }
    },
    "checks": [
        {"id": "corrigendum", "check": "replace", "field": "items", "member": "code"},
        {"id": "one_code", "check": "unique", "field": "items", "member": "code"},
    ],
}


def row(cid, record, code, price, ref=None):
    """The two member candidates of one row. ``ref`` cites the corrigendum."""
    where = {} if ref is None else {"source": "reference", "ref": ref}
    return [
        cite(f"{cid}a", "items.code", code, code, record=record, evidence=[{"text": code, **where}]),
        cite(f"{cid}b", "items.unit_price", price, f"${price}", "USD", record=record,
             evidence=[{"text": f"${price}", **where}]),
    ]  # fmt: skip


candidates = [
    *row("p1", "p1", "A-100", "4.20"),
    *row("p2", "p2", "B-200", "12.50"),
    cite("p3", "items.code", "C-300", "C-300", record="p3"),
    *row("k1", "k1", "B-200", "14.00", "corr-1"),
    *row("k2", "k2", "D-400", "3.10", "corr-1"),
]
references = [{"id": "corr-1", "text": corrigendum, "set": 1}]
receipt = gg.admit(text, schema, candidates, references=references)
for r in receipt.records:
    line = f"{r.record:<4}{r.outcome:<20}{'replaced ' if r.replaced else ''}{' '.join(r.codes)}"
    print(line.rstrip())
print([c.to_dict() for c in receipt.checks])
```

```text
k1  admitted
k2  needs_verification  SET_REPLACES_NOTHING
p1  admitted
p2  admitted            replaced
p3  rejected            RECORD_MEMBER_MISSING
[{'id': 'corrigendum', 'holds': False, 'records': ['k2']}, {'id': 'one_code', 'holds': True, 'records': []}]
```

`p2` is the old row of B-200: the corrigendum row `k1` replaces it, so `one_code` finds B-200
one time. `p3` has no price. `k2` changes a row that the price list does not have, so a person
checks it. A replaced row keeps its outcome, because it is a true row of the price list. A
member field cannot be in a relation, and a record field takes no candidate of its own.

## When the schema is invalid

groundgate refuses an invalid schema. `admit` raises `gg.PacketError` and writes no receipt. The
schema is invalid when:

- it is not an object with a `fields` object, or it has keys other than `fields` and `units`;
- a field is not an object, or it has keys other than the ten in this page;
- `type` is not `number`, `integer` or `string`, or `comparator` is not one of the seven;
- `unit` is not a string or null;
- `description` is present but is not a non-blank string;
- `minimum` or `maximum` is not a decimal string or an integer (a float or a boolean is invalid);
- an integer `minimum` or `maximum` is outside `[-(2^53-1), 2^53-1]`;
- `required` or `multiple` is not a boolean;
- `keys` or `aliases` is not null or a non-empty list of strings, or two entries are equal after
  whitespace normalisation and lower-casing, or an entry is blank;
- `units` is not an object, a unit has keys other than `prefix` and `suffix`, or a surface is not
  a non-empty string.

To check a schema before the first document, call `gg.Schema.from_dict`:

```python
bad_schemas = [
    {"fields": {"limit": {"type": "float"}}},
    {"fields": {"limit": {"comparator": "<="}}},
    {"fields": {"limit": {"maximum": 2500.5}}},
    {"fields": {"limit": {"maximum": 10**30}}},
    {"fields": {"limit": {"min": "0"}}},
    {"fields": {"limit": {"required": "yes"}}},
    {"fields": {"dose": {"keys": ["Heart failure", "heart  failure"]}}},
    {"fields": {"pressure": {"unit": "inHg"}}, "units": {"inHg": {"suffix": "inHg"}}},
]
for bad in bad_schemas:
    try:
        gg.Schema.from_dict(bad)
    except gg.PacketError as error:
        print(error)
```

```text
field 'limit' has unknown type 'float'
field 'limit' has unknown comparator '<='
field bound limit.maximum must be a decimal string or integer
field bound limit.maximum: integer is outside [-(2^53-1), 2^53-1]
field 'limit' has unknown keys ['min']
field 'limit' required must be a boolean
field 'dose' keys must be distinct, non-blank text
unit 'inHg' surfaces must be non-blank strings
```

## Check a schema

A valid schema can still hold a setting that makes a check fail every time, or pass for the wrong
key or field. `groundgate schema check SCHEMA` prints one line for each of these settings:

- A field with a `unit` and no `aliases`. A unit item for a unit that is not next to the number
  passes only with a passing field item, so it never passes.
- A field whose `unit` has no forms: a code that is not built in and not in `units`, or a unit
  whose `prefix` and `suffix` lists are both empty. The unit check passes at every number, so a
  value is admitted with or without the unit, and a unit item never passes.
- A field with `keys` and no `aliases`. The column rule needs a passing field item, so a key item
  never puts the key at the value.
- A key in an alias of the same field, such as the key `net` in the alias `net sales`. Each
  mention of the field's name is then a mention of that key, so the key is at each value that the
  name is at.
- An alias on two fields, or an alias in a longer alias of another field, such as `sales` in
  `net sales`. A field item that quotes the one field's name passes for the other field too.
- A `minimum` above the `maximum` on a number or integer field. No value is in range, so each
  candidate is rejected `RANGE_INVALID`.

It exits 1 if it prints a line and 0 if not, so CI can run it. An invalid schema exits 2. `admit`
does not run this check, and its output stays the receipt.

```python
import json
import tempfile
from pathlib import Path

from groundgate.cli import main

risky = {
    "fields": {
        "fee": {"type": "integer", "unit": "USD"},
        "unknown": {"unit": "XYZ"},
        "dose": {"unit": "mg", "keys": ["adults", "children"]},
        "net_sales": {"keys": ["2025", "net"], "aliases": ["net sales"]},
        "cost": {"aliases": ["cost of sales", "Net Sales"]},
        "gross": {"aliases": ["sales"]},
        "rate": {"minimum": "10", "maximum": "5"},
    }
}
fixed = {
    "fields": {
        "fee": {"type": "integer", "unit": "USD", "aliases": ["late fee"]},
        "rate": {"minimum": "5", "maximum": "10"},
    }
}
with tempfile.TemporaryDirectory() as tmp:
    for name, schema in [("risky", risky), ("fixed", fixed)]:
        path = Path(tmp) / f"{name}.json"
        path.write_text(json.dumps(schema), encoding="utf-8")
        print(f"{name}: exit {main(['schema', 'check', str(path)])}")
```

```text
field 'fee' has a unit and no aliases: a unit item passes only for a unit next to the number
field 'unknown' has a unit with no forms: a value is admitted with no unit check, and a unit item never passes
field 'dose' has a unit and no aliases: a unit item passes only for a unit next to the number
field 'dose' has keys and no aliases: a key item never puts the key at the value
field 'net_sales' has the key 'net' in an alias: each mention of the field puts that key at the value
field 'rate' has a minimum above its maximum: no value is in range
alias 'net sales' is on fields 'net_sales' and 'cost': a field item does not tell them apart
alias 'sales' of field 'gross' is in alias 'net sales' of field 'net_sales': a field item for 'net_sales' passes for 'gross'
alias 'sales' of field 'gross' is in alias 'cost of sales' of field 'cost': a field item for 'cost' passes for 'gross'
alias 'sales' of field 'gross' is in alias 'Net Sales' of field 'cost': a field item for 'cost' passes for 'gross'
risky: exit 1
fixed: exit 0
```

The check does not repeat step 1. Blank and repeated keys or aliases of one field make the schema
invalid (see above).

## Three schemas

### An IRS publication

A tax publication states a dollar limit for each year and a phase-out range. The limit is a
maximum, so its comparator is `le`, and the year is its key. The phase-out has two ends, and each
end is a `range` field. The text below is made up.

```python
text = (
    "Home Office Equipment Credit\n\n"
    "For 2025, you can claim up to $1,200 of qualified costs. "
    "For 2026, you can claim up to $1,250.\n\n"
    "The credit phases out for modified AGI between $90,000 and $110,000."
)
schema = {
    "fields": {
        "credit_limit": {
            "type": "integer",
            "unit": "USD",
            "comparator": "le",
            "keys": ["2025", "2026"],
            "required": True,
        },
        "phaseout_start": {"type": "integer", "unit": "USD", "comparator": "range"},
        "phaseout_end": {"type": "integer", "unit": "USD", "comparator": "range"},
    }
}
candidates = [
    cite("i1", "credit_limit", "1200", "$1,200", "USD", key="2025"),
    cite("i2", "credit_limit", "1250", "$1,250", "USD", key="2026"),
    cite("i3", "credit_limit", "1200", "$1,200", "USD", key="2026"),
    cite("i4", "phaseout_start", "90000", "$90,000", "USD"),
    cite("i5", "phaseout_end", "110000", "$110,000", "USD"),
]
show(gg.admit(text, schema, candidates))
```

```text
i1  admitted            1200          key=2025
i2  needs_verification  1250          key=2026 CONFLICTING_CANDIDATES
i3  needs_verification  1200          key=2026 KEY_NOT_AT_VALUE CONFLICTING_CANDIDATES missing=key
i4  admitted            90000
i5  admitted            110000
```

`i3` puts the 2025 limit under 2026. The key flag sends it to review, and it conflicts with `i2`.

### A drug label

A drug label gives a starting dose for each indication, a dose for each kilogram of body weight,
and a minimum age. The dose per kilogram has its own unit code. The minimum age is `ge`, because
the label says "or older". The text below is made up.

```python
text = (
    "2.1 Hypertension\n\n"
    "The recommended starting dose is 10 mg once daily.\n\n"
    "2.2 Heart Failure\n\n"
    "The recommended starting dose is 5 mg once daily.\n\n"
    "2.3 Pediatric Use\n\n"
    "Use in patients 6 years or older. Give 0.1 mg/kg once daily."
)
schema = {
    "fields": {
        "starting_dose": {"unit": "mg", "keys": ["hypertension", "heart failure"]},
        "pediatric_dose": {"unit": "mg/kg", "minimum": "0"},
        "pediatric_min_age": {
            "type": "integer",
            "unit": "years",
            "comparator": "ge",
            "minimum": 0,
        },
    },
    "units": {"mg/kg": {"suffix": ["mg/kg"]}},
}
candidates = [
    cite("l1", "starting_dose", "10", "10 mg", "mg", key="hypertension"),
    cite("l2", "starting_dose", "5", "5 mg", "mg", key="heart failure"),
    cite("l3", "starting_dose", "5", "5 mg", "mg", key="hypertension"),
    cite("l4", "pediatric_dose", "0.1", "0.1 mg/kg", "mg/kg"),
    cite("l5", "starting_dose", "0.1", "0.1 mg/kg", "mg", key="heart failure"),
    cite("l6", "pediatric_min_age", "6", "6 years", "years"),
]
show(gg.admit(text, schema, candidates))
```

```text
l1  needs_verification  10            key=hypertension CONFLICTING_CANDIDATES
l2  admitted            5             key=heart failure
l3  needs_verification  5             key=hypertension KEY_NOT_AT_VALUE CONFLICTING_CANDIDATES missing=key
l4  admitted            0.1
l5  rejected            0.1           key=heart failure UNIT_NOT_IN_EVIDENCE
l6  admitted            6
```

`l3` reads the heart failure dose as the hypertension dose. It gets the key flag, and it
conflicts with `l1`, so a person sees both. `l5` reads the dose for each kilogram as a dose in mg.
The per-unit after 0.1 rejects it.

### A 10-K income statement

An income statement is a table. Operating income has one value for each fiscal year, so the year
is its key. The table writes the numbers in thousands, writes a loss in brackets, and puts the
`$` only in the first row. The aliases name the row in the document's words. The text below is
made up, with a tab between cells, as `groundgate read` writes an HTML table.

```python
text = (
    "CONSOLIDATED STATEMENTS OF OPERATIONS\n"
    "(in thousands)\n\n"
    "\t2025\t2024\n"
    "Revenue\t$ 512,400\t$ 476,150\n"
    "Cost of revenue\t301,220\t288,930\n"
    "Operating loss\t(14,380)\t(9,615)\n"
)
schema = {
    "fields": {
        "operating_income": {
            "type": "integer",
            "unit": "USD",
            "keys": ["2025", "2024"],
            "aliases": ["operating income", "operating loss", "income from operations"],
            "required": True,
        }
    }
}


def table_candidate(cid, value, quote, key, with_roles=True):
    evidence = [{"text": quote}]
    if with_roles:
        evidence += [
            {"role": "scale", "text": "(in thousands"},
            {"role": "unit", "text": "$"},
            {"role": "field", "text": "Operating loss"},
            {"role": "key", "text": key},
        ]
    return {
        "id": cid,
        "field": "operating_income",
        "value": value,
        "unit": "USD",
        "key": key,
        "evidence": evidence,
    }


candidates = [
    table_candidate("x1", "-14380000", "(14,380)", "2025"),
    table_candidate("x2", "-9615000", "(9,615)", "2024"),
]
show(gg.admit(text, schema, candidates))
print()
weak = [
    table_candidate("x3", "-9615000", "(9,615)", "2024", with_roles=False),
    table_candidate("x4", "-9615000", "(9,615)", "2025"),
]
show(gg.admit(text, schema, weak))
```

```text
x1  admitted            -14380000     key=2025 VALUE_DERIVED KEY_CITED
x2  admitted            -9615000      key=2024 VALUE_DERIVED KEY_CITED

x3  needs_verification  -9615000      key=2024 PART_MISSING KEY_NOT_AT_VALUE missing=scale,unit,key
x4  needs_verification  -9615000      key=2025 KEY_NOT_AT_VALUE VALUE_DERIVED
```

`x1` and `x2` cite every part, so groundgate derives the value: the brackets make it negative,
the scale item multiplies it by 1,000, and the key item puts the column's year at it. The second
call holds two weak candidates. I send them in their own call, so that they do not conflict with
`x1` and `x2`. `x3` cites only the number, so the scale, the unit and the key are missing. `x4`
cites the 2025 header for a number in the 2024 column, so the column rule does not put 2025 at
it.
