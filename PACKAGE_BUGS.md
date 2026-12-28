# Bugs found in the conversion package

Found in December 2026 while reproducing the package's records through a staging layer ([staging/DECISIONS.md](staging/DECISIONS.md)). That has covered everything the package reads.

Every bug here was reproduced on December 28, 2026 in the version used for the benchmarks (`original`, commit `177f1be`) and in the `domain-first` branch. All but number 13 are also in the package's `master` (commit `1b659ac`, April 18, 2026), where it is fixed. To see them:

```
python3 experiments/package_bugs.py             # all of them, benchmark version
python3 experiments/package_bugs.py --bug 2     # one of them
```

Number 14 affects the 33 Synthea documents used for the benchmarks. The others don't: those documents contain none of the cases. How often they occur in real documents isn't known. File names are under `src/prototype_2/metadata/` unless the entry says otherwise. On `master` they are under `src/ccda_to_omop/metadata/`, and line numbers differ by a few.

| # | Bug | Effect | Status |
| --- | --- | --- | --- |
| 1 | Dispenses are never read | records lost | open, [#138](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/138) |
| 2 | A drug's translation is never used | records lost | open, [#139](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/139) |
| 3 | "Not done" is ignored | false records | open, [#140](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/140) |
| 4 | Status and mood are checked for some tables only | false records | open, [#141](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/141) |
| 5 | Partial dates are filled in from today, or lost | wrong dates, ids that change | open, [#142](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/142) |
| 6 | A panel's time isn't used for its results | dates lost | open, [#143](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/143) |
| 7 | One device in the medication list becomes two | duplicate records | open, [#144](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/144) |
| 8 | Devices in the medication list have wrong or missing end dates | wrong dates | open, [#145](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/145) |
| 9 | An observation from an act can have a time and no date | dates lost | open, [#146](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/146) |
| 10 | Units are looked up under the wrong code system | unit concepts lost | open, [#147](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/147) |
| 11 | Vital signs that aren't measurements are dropped | records lost | open, [#148](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/148) |
| 12 | Procedures from Results have no source code | source values lost | open, [#149](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/149) |
| 13 | Text can end up in a numeric column | invalid values | fixed on `master` |
| 14 | Problems that aren't in the Condition domain are dropped | records lost | open, [#150](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/150) |
| 15 | Supplies in Medical Equipment are never read | records lost | open, [#151](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/151) |
| 16 | One device in Medical Equipment becomes two | duplicate records | open, [#152](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/152) |
| 17 | Four kinds of social history get no date | dates lost | open, [#153](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/153) |
| 18 | Planned observations become measurements | false records | open, [#154](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/154) |
| 19 | A visit's provider and care site ids match nothing | broken keys | open, [#155](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/155) |
| 20 | A participant in an encounter becomes an observation with no date | dates lost | open, [#156](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/156) |
| 21 | Two assessments on one day can share an id | ids not unique | open, [#157](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/157) |
| 22 | Records aren't matched to the visit in the document's header | visits lost | open, [#158](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/158) |
| 23 | A record's provider is lost, or names nobody | broken keys | open, [#159](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/159) |
| 24 | Attending providers have no care site or DEA number | values lost | open, [#160](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/160) |

## Records lost

**1. Dispenses are never read.** `medication_medication_dispense.py`, lines 18 and 19. The path to a supply goes through `statusCode[...]` twice in a row, so it asks for a `statusCode` inside a `statusCode`. No valid document has that. No dispense becomes a `drug_exposure` row.

**2. A drug's translation is never used.** `medication_medication_activity.py`. There are two causes, and fixing one isn't enough.
- Line 83 looks for `hl7:translation` beside the drug's code. It is inside it, at `hl7:code/hl7:translation`, which is where the next field looks for the code system.
- The domain of a code that isn't in the vocabulary is 0, not empty. The list of alternatives takes the first that isn't empty, so it stops at 0 and never reaches the translation.

A drug with a local code and an RxNorm translation is dropped.

**11. Vital signs that aren't measurements are dropped.** The only configuration for the section is `MEASUREMENT-from-vital_signs_organizer_observation.py`. The same entry in Results would become an observation or a procedure. This may have been intended.

**14. Problems that aren't in the Condition domain are dropped.** `condition.py` is the only configuration for the Problems section, and it keeps only the Condition domain. In the benchmark documents, 3,060 of 6,114 problems have codes in the Observation domain and are lost: 32 different codes, among them full-time employment, normal pregnancy and reports of violence in the environment. Another 2,917 have codes that aren't in the benchmark's vocabulary, which is incomplete, so the true number may be higher. The same gap as number 11, and the same as [#96](https://github.com/croeder/CCDA_OMOP_Conversion_Package/issues/96) for visits.

**15. Supplies in Medical Equipment are never read.** `device_supply.py`. The path for the device's code starts with `/`, so it looks at the top of the document and finds nothing, and every device is rejected. The path for the start date also lacks a `/` after `../../..`.

## Broken keys

**19. A visit's provider and care site ids match nothing.** The ids are made by hashing fields, and the visit hashes different ones from the tables it refers to:

| Id | In the visit | In its own table |
| --- | --- | --- |
| provider | name, address, id (8 fields) | the same, and NPI, DEA number, specialty, care site (13 fields) |
| care site | id (2 fields) | id, name, type, address (9 fields) |

So `visit_occurrence.provider_id` never matches a row in `provider`, and `visit_occurrence.care_site_id` never matches one in `care_site`. `provider.care_site_id` has the same problem. A comment in `care_site_pr.py` shows that it once used the two fields.

**21. Two assessments on one day can share an id.** `OBSERVATION-from-assessments_act.py`. The id is made without the entry's own id or its time, so two acts with the same code and date get the same `observation_id`.

**22. Records aren't matched to the visit in the document's header.** After conversion, each record is matched by its times to a visit from the Encounters section. The encounter in the header (`encompassingEncounter`) becomes a visit too, but isn't tried. A comment in `visit_reconcilliation.py` says the two have been merged by then; that code is switched off (`DO_VISIT_DETAIL`). A record gets the header's visit only when the document has no other.

**23. A record's provider is lost, or names nobody.** A procedure, drug, device or condition gets a provider when the document has exactly one provider id. Each encounter adds one of its own, in the visit's form (number 19). So with one encounter and a named performer there are two, and the record gets none. With one encounter and no performer there is one, made of empty fields, and the record gets an id that isn't in `provider`.

**24. Attending providers have no care site or DEA number.** In the two `PROVIDER-from-encompassingEncounter` configurations, the care site's id is read as an attribute of `healthCareFacility`, and it is in its `id` element. In those two and `PROVIDER-from-serviceEvent_performer.py`, the DEA number is looked up under `2.16.840.1.113883.D.E.A`, a placeholder with a note to find the right one.

## False records

**3. "Not done" is ignored.** No configuration reads `negationInd`. A procedure, result, vital sign, drug or problem marked as not done or not given becomes a record of one that was.

**4. Status and mood are checked for some tables only.** A mood other than `EVN` means planned or requested, and a status such as `aborted` means it wasn't finished.

| From | To | Mood checked | Status checked |
| --- | --- | --- | --- |
| Procedures, any kind | procedure | yes | yes |
| Procedures, act | measurement, observation | yes | yes |
| Procedures, procedure | measurement, observation, device | no | no |
| Results, procedure | procedure | yes | yes |
| Results, procedure | measurement | no | no |
| Results, observation | any | no | no |
| Vital Signs | measurement | no | no |
| Medications | drug | yes | no |
| Medications | device | no | no |
| Problems | condition | no | no |

An `aborted` or planned procedure whose code maps to Procedure is left out, and one whose code maps to Measurement is kept.

**7. One device in the medication list becomes two.** `DEVICE-from-medications_consumable.py` and `DEVICE-from-medications_substance_administration.py` read the same entries when the section has the entries-optional template (`2.16.840.1.113883.10.20.22.2.1`). Their dates differ, so their ids do too, and removing repeats doesn't catch them. Line 14 of the first has `2.16.840.1.113883.10.20.22.2` as its second template, probably meant to be `...22.2.1.1`. Correcting that alone would make the duplicates more common.

**16. One device in Medical Equipment becomes two.** `DEVICE-from-procedures.py` and `device_procedure.py` read the same procedures there. As in number 7, the ids differ when the entry has an end date, because only the first reads it. When it has none the ids are the same and the rows differ only in their source.

**18. Planned observations become measurements.** `MEASUREMENT-from-plan-of-tmt_observation.py` reads the Plan of Treatment without checking mood. That section is for what is planned, so most of what it reads hasn't happened.

## Dates

**17. Four kinds of social history get no date.** In the configurations for tobacco use, culture and home environment, the path is `hl7:effectiveTime/low`, without the prefix on `low`. For pregnancy it is `hl7:effectiveTime/hl7:value`, which C-CDA doesn't have. `observation_datetime` is filled in and `observation_date`, which OMOP requires, is empty.

**20. A participant in an encounter becomes an observation with no date.** `OBSERVATION-from-encounter_participantRole.py` looks for the time in the participant. It is on the encounter.

**5. Partial dates are filled in from today, or lost.** `util.py`, `cast_to_date` and `cast_to_datetime`. C-CDA allows a date with only a year or a year and month. `dateutil` fills missing parts from the current date, so `2020` converted on December 28 becomes 2020-12-28, and the id made from it changes with the day it is run. `202003` can't be read at all, and the date is empty. This affects every section.

**6. A panel's time isn't used for its results.** The Results and Vital Signs configurations read only the entry's own `effectiveTime`. A result with none gets no date, even when its panel has one.

**8. Devices in the medication list have wrong or missing end dates.** For a device used from January 2 to January 10:
- `DEVICE-from-medications_consumable.py` gives an end of January 2, because it tries the start time before the end time.
- `DEVICE-from-medications_substance_administration.py` gives none. Lines 131 and 139 go up five levels, to the section, where the medication is three levels up.

**9. An observation from an act can have a time and no date.** `OBSERVATION-from-procedure_act.py`. The datetime comes from the single time, the start or the end, whichever is there. The date comes only from the single time (line 79), so an act with a range has `observation_datetime` and no `observation_date`, which OMOP requires.

## Values

**10. Units are looked up under the wrong code system.** `observation.py`, line 209, uses `http://unitsofmeasure.org`. Every other configuration uses the OID, `2.16.840.1.113883.6.8`. A result that becomes an observation gets no `unit_concept_id` unless the vocabulary table also has units under the URL.

**12. Procedures from Results have no source code.** `PROCEDURE-from-results_observation.py` and `PROCEDURE-from-results_procedure.py` leave `procedure_source_value`, `procedure_source_concept_id` and `provider_id` empty. This may have been intended.

**13. Text can end up in a numeric column.** `data_driven_parse.py`, in `parse_field_from_dict`. When a value can't be turned into a number, the failure is logged and the text is kept, so `value_as_number` can hold `high`. The same happens to `quantity` for drugs.
