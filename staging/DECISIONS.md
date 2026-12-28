# A staging layer for C-CDA Procedures, Results and Vital Signs: what had to be decided

Zhang et al. ("Engineering the missing middle", [doi:10.1093/jamia/ocag193](https://doi.org/10.1093/jamia/ocag193)) propose a staging layer between parsing and mapping. Their Table 1 gives four kinds of table with example columns. This folder fills that sketch in for three C-CDA sections, far enough to produce the same OMOP records as a direct conversion. Procedures came first, as the paper's own example, then Results, then Vital Signs.

| File | What it holds |
| --- | --- |
| [schema.sql](schema.sql) | the staging tables, with the paper's columns marked |
| [adapter.py](adapter.py) | C-CDA to staging; uses no vocabulary |
| [to_omop.sql](to_omop.sql) | staging to OMOP: vocabulary, routing, and each OMOP table's rules |

The design follows the paper where the paper says something. Each decision below is one it leaves open. The test for a decision was whether the staged pipeline gives the conversion package's records, value for value.

## The decisions

**D1. What an event is, and which types there are.** The paper has an `event_type` column and no list of values. Here an event is a procedure, act or observation directly inside a section entry, or a results panel, or a result inside a panel. Its type is `procedure`, `result` or `vital sign`, after its section. The kind of statement is kept in its own column, because the OMOP rules differ by kind.

**D2. Where a row came from.** The paper's example columns name only the source format. Tracing a row needs the document, the section and the entry's position in it.

**D3. The entry's own identifiers.** OMOP row ids are built from them, so they have to be staged.

**D4. Which time.** The paper shows one column, `start_datetime`. One is not enough. An entry can have a single time, a low and a high, and the OMOP tables choose among them differently: procedures, measurements and observations take the single time first, devices take the low first, and an observation made from an act takes its date from one place and its datetime from three. The adapter can't choose, because the table depends on the code's domain, which isn't known yet. So all the times are staged, and `start_datetime` is filled in but never used.

**D5. Mood and status.** They separate what was done from what was planned or abandoned. The package requires a completed or active event for some tables and sections and not for others, so both have to be staged.

**D6. Negation.** An entry can say that something was *not* done. The paper doesn't mention it. It is staged here. The package ignores it, so the SQL does too; see "What this showed about the package".

**D7. What kind of code.** The paper has a `code_type` column and no list of values. One entry can hold a code for the event, one for a device and several for a value, and the value codes are used in order of preference by their data type.

**D8. Which detail table.** The paper routes each event to one detail table by its type, one row per event. The type has to be set before the vocabulary is consulted, and in the Procedures section it is often wrong: many of these entries have codes in the Measurement or Observation domain. Here an event gets a row in every detail table it has fields for, whatever its type.

**D9. Values that aren't quantities.** `result_value` and `result_unit` hold a number with a unit. Coded and text values need columns of their own.

**D10. Devices.** The paper names no columns for them.

**D11. Facts about the document.** The person, provider and visit come from outside the section. The paper has a patient id on each event and nothing for the rest, so there is a table for documents.

**D12. Events inside events.** A result sits inside a panel, and the paper's tables have no link from one event to another. Here the panel is an event of its own and each result points to it. The package reads nothing from the panel, so no OMOP record depends on this link; it is kept because dropping it would lose which results were ordered together. A test checks it, since the comparison of records can't.

## What Results added

The tables needed one new column, the link in D12. The adapter needed a loop over panels. The SQL needed the most, because the package's rules for Results are not the ones it uses for Procedures, even when the OMOP table is the same:

- A procedure row from Results has no provider, source value or source concept.
- An observation row from Results takes a coded value only if it is typed CE or CD, and has concept 0 when there is none.
- The same row looks its unit up under `http://unitsofmeasure.org`, where every other configuration uses the OID.
- A planned or abandoned event is dropped only when it is a procedure bound for the procedure table.

So the shared tables didn't give shared rules. The SQL has to ask which section a row came from, and a rule for one section sits in the same statement as the rule for the other.

## What Vital Signs added

Nothing new in the tables. A vital sign is an observation in a panel, like a result, and the package's rules for turning one into a measurement are the same as for a result. The adapter needed the section's templates, and the SQL one more condition and a name.

The package has one configuration for this section, and it makes only measurements. A vital sign whose code maps to any other domain has nowhere to go and is dropped, where the same entry in Results would become an observation or a procedure. The staged pipeline drops it too, to match.

Of the 21 columns in `staging_event`, five are the paper's and 16 were added. `staging_event_code` needed none added. `staging_extension` was not needed.

## How the mapping is divided

Take a wrong `procedure_date`. In the direct pipeline, one configuration says where the date is in the document and which of three places comes first. Here the places are in `adapter.py` and the order is in `to_omop.sql`. The same is true of every column whose value comes from an entry: 37 of 37, across the four OMOP tables.

There is a benefit on the other side. The package's 14 configurations for these sections write out 214 field paths, which point to only 22 different places in an entry. The adapter reads each place once. That comes from sharing the extraction, not from storing it: the "same code, nothing saved" timing has the same benefit without a staging layer.

## What this showed about the package

Reproducing the package's records exactly also reproduced things that look like mistakes. They are kept here so that the comparison is exact.

- An entry marked `negationInd="true"`, a procedure that was not done, becomes a `procedure_occurrence` row like any other.
- Measurement, observation and device rows made from a `procedure` entry aren't checked for mood or status, so a planned or abandoned one becomes a record of something done.
- A time that gives only a year, such as `2020`, gets the month and day on which the conversion is run. The row and its id then change from one day to the next.

Results adds three more, and the first two hold for Vital Signs as well:

- A result that is not done, or was abandoned, becomes a record like any other. Neither its status nor its negation is checked.
- A result with no time of its own gets no date, even when its panel has one.
- An observation row from Results gets a unit concept only if the vocabulary table has units under `http://unitsofmeasure.org`, which is not the code system C-CDA gives for them.

None of these can be seen in the Synthea documents used here: every result and vital sign in them is completed and has its own time, and the benchmark's vocabulary has no units.

## Limits

This covers three sections. The others would add types and detail tables that these don't need, such as doses and routes. The person, provider and visit are given to both pipelines and not timed. In particular, a vocabulary change can alter visits, and that isn't counted here.
