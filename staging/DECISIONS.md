# A staging layer for C-CDA Procedures: what had to be decided

Zhang et al. ("Engineering the missing middle", [doi:10.1093/jamia/ocag193](https://doi.org/10.1093/jamia/ocag193)) propose a staging layer between parsing and mapping. Their Table 1 gives four kinds of table with example columns. This folder fills that sketch in for one C-CDA section, Procedures, which is the paper's own example, far enough to produce the same OMOP records as a direct conversion.

| File | What it holds |
| --- | --- |
| [schema.sql](schema.sql) | the staging tables, with the paper's columns marked |
| [adapter.py](adapter.py) | C-CDA to staging; uses no vocabulary |
| [to_omop.sql](to_omop.sql) | staging to OMOP: vocabulary, routing, and each OMOP table's rules |

The design follows the paper where the paper says something. Each decision below is one it leaves open. The test for a decision was whether the staged pipeline gives the conversion package's records, value for value.

## The decisions

**D1. What an event is, and which types there are.** The paper has an `event_type` column and no list of values. Here an event is a procedure, act or observation directly inside a section entry, and every one gets the type `procedure`, after its section. The kind of statement is kept in its own column, because the OMOP rules differ by kind.

**D2. Where a row came from.** The paper's example columns name only the source format. Tracing a row needs the document, the section and the entry's position in it.

**D3. The entry's own identifiers.** OMOP row ids are built from them, so they have to be staged.

**D4. Which time.** The paper shows one column, `start_datetime`. One is not enough. An entry can have a single time, a low and a high, and the OMOP tables choose among them differently: procedures, measurements and observations take the single time first, devices take the low first, and an observation made from an act takes its date from one place and its datetime from three. The adapter can't choose, because the table depends on the code's domain, which isn't known yet. So all the times are staged, and `start_datetime` is filled in but never used.

**D5. Mood and status.** They separate what was done from what was planned or abandoned. The package requires a completed or active event for some tables and not for others, so both have to be staged.

**D6. Negation.** An entry can say that something was *not* done. The paper doesn't mention it. It is staged here. The package ignores it, so the SQL does too; see "What this showed about the package".

**D7. What kind of code.** The paper has a `code_type` column and no list of values. One entry can hold a code for the event, one for a device and several for a value, and the value codes are used in order of preference by their data type.

**D8. Which detail table.** The paper routes each event to one detail table by its type, one row per event. The type has to be set before the vocabulary is consulted, and in the Procedures section it is often wrong: many of these entries have codes in the Measurement or Observation domain. Here an event gets a row in every detail table it has fields for, whatever its type.

**D9. Values that aren't quantities.** `result_value` and `result_unit` hold a number with a unit. Coded and text values need columns of their own.

**D10. Devices.** The paper names no columns for them.

**D11. Facts about the document.** The person, provider and visit come from outside the section. The paper has a patient id on each event and nothing for the rest, so there is a table for documents.

Of the 20 columns in `staging_event`, five are the paper's and 15 were added. `staging_event_code` needed none added. `staging_extension` was not needed.

## How the mapping is divided

Take a wrong `procedure_date`. In the direct pipeline, one configuration says where the date is in the document and which of three places comes first. Here the places are in `adapter.py` and the order is in `to_omop.sql`. The same is true of every column whose value comes from an entry: 37 of 37, across the four OMOP tables.

There is a benefit on the other side. The package's eight configurations write out 114 field paths, which point to only 22 different places in an entry. The adapter reads each place once. That comes from sharing the extraction, not from storing it: the "same code, nothing saved" timing has the same benefit without a staging layer.

## What this showed about the package

Reproducing the package's records exactly also reproduced things that look like mistakes. They are kept here so that the comparison is exact.

- An entry marked `negationInd="true"`, a procedure that was not done, becomes a `procedure_occurrence` row like any other.
- Measurement, observation and device rows made from a `procedure` entry aren't checked for mood or status, so a planned or abandoned one becomes a record of something done.
- A time that gives only a year, such as `2020`, gets the month and day on which the conversion is run. The row and its id then change from one day to the next.

None of these occurs in the Synthea documents.

## Limits

This covers one section. Repeating a section's work for the others would add types, detail tables and links between events, such as a result and its panel, that Procedures doesn't need. The person, provider and visit are given to both pipelines and not timed. In particular, a vocabulary change can alter visits, and that isn't counted here.
