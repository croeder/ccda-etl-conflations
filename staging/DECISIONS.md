# A staging layer for C-CDA: what had to be decided

Zhang et al. ("Engineering the missing middle", [doi:10.1093/jamia/ocag193](https://doi.org/10.1093/jamia/ocag193)) propose a staging layer between parsing and mapping. Their Table 1 gives four kinds of table with example columns. This folder fills that sketch in for five C-CDA sections, far enough to produce the same OMOP records as a direct conversion. Procedures came first, as the paper's own example, then Results, Vital Signs, Medications and Problems.

| File | What it holds |
| --- | --- |
| [schema.sql](schema.sql) | the staging tables, with the paper's columns marked |
| [adapter.py](adapter.py) | C-CDA to staging; uses no vocabulary |
| [to_omop.sql](to_omop.sql) | staging to OMOP: vocabulary, routing, and each OMOP table's rules |

The design follows the paper where the paper says something. Each decision below is one it leaves open. The test for a decision was whether the staged pipeline gives the conversion package's records, value for value.

## The decisions

**D1. What an event is, and which types there are.** The paper has an `event_type` column and no list of values. Here an event is a procedure, act or observation directly inside a section entry, or a results panel, or a result inside a panel, or a medication, or a supply or administration inside a medication. Its type is `procedure`, `result`, `vital sign` or `medication`, after its section. The kind of statement is kept in its own column, because the OMOP rules differ by kind.

**D2. Where a row came from.** The paper's example columns name only the source format. Tracing a row needs the document, the section and the entry's position in it.

**D3. The entry's own identifiers.** OMOP row ids are built from them, so they have to be staged.

**D4. Which time.** The paper shows one column, `start_datetime`. One is not enough. An entry can have a single time, a low and a high, and the OMOP tables choose among them differently: procedures, measurements and observations take the single time first, devices take the low first, and an observation made from an act takes its date from one place and its datetime from three. The adapter can't choose, because the table depends on the code's domain, which isn't known yet. So all the times are staged, and `start_datetime` is filled in but never used. Medications added a different order again, and rules that skip a time marked unknown or move a day without a time to the end of the day. It now takes 11 columns to hold what the rules ask for.

**D5. Mood and status.** They separate what was done from what was planned or abandoned. The package requires a completed or active event for some tables and sections and not for others, so both have to be staged.

**D6. Negation.** An entry can say that something was *not* done. The paper doesn't mention it. It is staged here. The package ignores it, so the SQL does too; see "What this showed about the package".

**D7. What kind of code.** The paper has a `code_type` column and no list of values. One entry can hold a code for the event, one for a device and several for a value, and the value codes are used in order of preference by their data type.

**D8. Which detail table.** The paper routes each event to one detail table by its type, one row per event. The type has to be set before the vocabulary is consulted, and in the Procedures section it is often wrong: many of these entries have codes in the Measurement or Observation domain. Here an event gets a row in every detail table it has fields for, whatever its type.

**D9. Values that aren't quantities.** `result_value` and `result_unit` hold a number with a unit. Coded and text values need columns of their own.

**D10. Devices.** The paper names no columns for them.

**D11. Facts about the document.** The person, provider and visit come from outside the section. The paper has a patient id on each event and nothing for the rest, so there is a table for documents.

**D12. Events inside events.** A result sits inside a panel, and the paper's tables have no link from one event to another. Here the panel is an event of its own and each result points to it. The package reads nothing from the panel, so no OMOP record depends on this link; it is kept because dropping it would lose which results were ordered together. A test checks it, since the comparison of records can't.

**D13. Which form of the section.** C-CDA has two templates for most sections, one that allows no entries and one that requires them. The package has a configuration that reads only the first, so for Medications the staging row has to say which it was.

**D14. Doses and routes.** The paper has `route_code` and `dose`. A route code can't be looked up without its code system, a dose means little without its unit, and a supply has a quantity that isn't a dose. Doses and quantities are stored as written, because the package gives a number to `drug_exposure` and text to `device_exposure`.

**D15. Dispenses.** The package's configuration for a dispense matches no valid document (see below). The supplies are staged, but there is no rule here that turns them into drug records, because there is nothing to check one against.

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

## What Medications added

This is the section where the paper's tables fit least well. It needed six more columns on the event, a detail table with three columns beyond the paper's two, and two more kinds of code. One entry can hold others, a supply or a second administration, and the package builds a device record from the inner one's code and the outer one's id and times. So here the link in D12 is needed for the OMOP records, not only kept for its own sake.

Five configurations write `device_exposure`, four of them from this section, and no two choose times in the same way. The SQL for that table is four queries joined together.

## What Problems added

No new columns. A problem is an observation inside a concern, and its code is in its value, not in its `code`, which says only that it is a problem. The SQL has to know that for this section. The concern is staged and nothing is read from it.

For this section alone, the package is faster than the staged code on a first run. Most of these entries aren't in the Condition domain, and the package rejects them after reading one code, where the adapter has to read and store all of each one.

Of the 27 columns in `staging_event`, five are the paper's and 22 were added. `staging_event_code` needed none added. `staging_extension` was not needed.

## How the mapping is divided

Take a wrong `procedure_date`. In the direct pipeline, one configuration says where the date is in the document and which of three places comes first. Here the places are in `adapter.py` and the order is in `to_omop.sql`. The same is true of every column whose value comes from an entry: 51 of 51, across the five OMOP tables.

There is a benefit on the other side. The package's 20 configurations for these sections write out 319 field paths, of which only 46 are different. The adapter reads each place once. That comes from sharing the extraction, not from storing it: the "same code, nothing saved" timing has the same benefit without a staging layer.

## What this showed about the package

Reproducing the package's records exactly also reproduced things that look like mistakes. They are kept here so that the comparison is exact.

- An entry marked `negationInd="true"`, a procedure that was not done, becomes a `procedure_occurrence` row like any other.
- Measurement, observation and device rows made from a `procedure` entry aren't checked for mood or status, so a planned or abandoned one becomes a record of something done.
- A time that gives only a year, such as `2020`, gets the month and day on which the conversion is run. The row and its id then change from one day to the next.

Results adds three more, and the first two hold for Vital Signs as well:

- A result that is not done, or was abandoned, becomes a record like any other. Neither its status nor its negation is checked.
- A result with no time of its own gets no date, even when its panel has one.
- An observation row from Results gets a unit concept only if the vocabulary table has units under `http://unitsofmeasure.org`, which is not the code system C-CDA gives for them.

Medications adds six:

- The path for a dispense asks for a `statusCode` inside a `statusCode`. No valid document has that, so a dispense never becomes a drug record.
- A drug whose own code isn't in the vocabulary is dropped, even when its translation is. The translation is looked for beside the code and not inside it, and a missing code counts as an answer (domain 0), so the translation wouldn't be used if it were found.
- A device in the medication list becomes two device records when the section has the entries-optional template, because two configurations read it. Their end dates differ, so their ids do too, and they aren't recognized as repeats.
- One of those two never has an end date. Its path for the end goes up to the section, not to the medication.
- A drug that was abandoned or not given becomes a record like any other. Only planned drugs are left out.
- A planned device is not left out.

None of these can be seen in the Synthea documents used here: every result, vital sign and medication in them is completed and has its own time, no medication holds another or is a device, and the benchmark's vocabulary has no units.

## Limits

This covers four sections. The Synthea documents exercise seven of the 20 configurations; the others are compared only on the test's made-up entries, in `tests/test_staged.py`. Where a number is expected and the document has something else, the package keeps the text and the staged pipeline leaves the value empty. The person, provider and visit are given to both pipelines and not timed. In particular, a vocabulary change can alter visits, and that isn't counted here.
