# What became of each entry in raw_p20_s42_n0.5

33 documents, 159,465 entries. The unchanged package made 128,197 rows: 128,131 clinical rows from these entries, and 66 others (people, places, providers, and events in the document header).

`make account` writes this report; the outcomes are defined in [account_entries.py](../experiments/account_entries.py).

## Outcomes

| Outcome | Entries | Percent |
| --- | --- | --- |
| kept | 128,131 | 80.4% |
| duplicate | 0 | 0.0% |
| no home | 3,546 | 2.2% |
| no domain | 4,417 | 2.8% |
| detail | 34 | 0.0% |
| wrapper | 17,602 | 11.0% |
| not read | 5,735 | 3.6% |

## Rejections are not losses

Configurations read 136,094 entries and rejected a row 240,955 times. Only 7,963 entries were rejected by every configuration that read them. The other rejections are domain routing at work: several configurations read an entry, and the one for its domain keeps it.

## By section

| Section | Entries | kept | duplicate | no home | no domain | detail | wrapper | not read | Rows |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Diagnostic Results | 72,823 | 60,058 | 0 | 0 | 1,324 | 0 | 11,441 | 0 | 60,058 |
| Surgeries | 27,181 | 24,175 | 0 | 5 | 3,001 | 0 | 0 | 0 | 24,175 |
| Vital Signs | 22,200 | 22,167 | 0 | 0 | 0 | 0 | 33 | 0 | 22,167 |
| Problems | 12,228 | 2,495 | 0 | 3,527 | 92 | 0 | 6,114 | 0 | 2,495 |
| Encounters | 9,482 | 9,482 | 0 | 0 | 0 | 0 | 0 | 0 | 9,482 |
| Medications | 7,711 | 7,711 | 0 | 0 | 0 | 0 | 0 | 0 | 7,711 |
| Functional Status | 5,735 | 0 | 0 | 0 | 0 | 0 | 0 | 5,735 | 0 |
| Immunizations | 2,010 | 2,010 | 0 | 0 | 0 | 0 | 0 | 0 | 2,010 |
| Allergies and Adverse Reactions | 62 | 0 | 0 | 14 | 0 | 34 | 14 | 0 | 0 |
| Social History | 33 | 33 | 0 | 0 | 0 | 0 | 0 | 0 | 33 |

## Entries read and not kept

| Section | Outcome | Domain found | Code | Name | Entries |
| --- | --- | --- | --- | --- | --- |
| Problems | no home | Observation | 314529007 | Medication review due (situation) | 1,556 |
| Diagnostic Results | no domain | none | 33914-3 | Glomerular filtration rate [Volume Rate/Area] in Serum or Plasma by Creatinine-based formula (MDRD)/1.73 sq M | 1,324 |
| Surgeries | no domain | none | 713106006 | Screening for drug abuse (procedure) | 730 |
| Problems | no home | Observation | 73595000 | Stress (finding) | 536 |
| Problems | no home | Observation | 160903007 | Full-time employment (finding) | 472 |
| Problems | no home | Observation | 160904001 | Part-time employment (finding) | 320 |
| Surgeries | no domain | none | D7140 | extraction erupted tooth or exposed root elevation and/or forceps removal | 287 |
| Problems | no home | Observation | 741062008 | Not in labor force (finding) | 178 |
| Surgeries | no domain | none | D0120 | periodic oral evaluation  established patient | 170 |
| Surgeries | no domain | none | D1206 | topical application of fluoride varnish | 145 |
| Surgeries | no domain | none | D1110 | prophylaxis  adult | 125 |
| Surgeries | no domain | none | D7210 | extraction erupted tooth requiring removal of bone and/or sectioning of tooth and including elevation of mucoperiosteal flap if indicated | 125 |
| Surgeries | no domain | none | D1208 | topical application of fluoride  excluding varnish | 109 |
| Problems | no home | Observation | 706893006 | Victim of intimate partner abuse (finding) | 105 |
| Problems | no home | Observation | 424393004 | Reports of violence in the environment (finding) | 88 |
| Surgeries | no domain | none | 315639002 | Initial patient assessment (procedure) | 76 |
| Surgeries | no domain | none | D0604 | antigen testing for a public health related pathogen, including coronavirus | 67 |
| Surgeries | no domain | none | D0603 | caries risk assessment and documentation with a finding of high risk | 66 |
| Problems | no home | Observation | 73438004 | Unemployed (finding) | 58 |
| Surgeries | no domain | none | D0230 | intraoral  periapical each additional radiographic image | 56 |

The 20 most common of 241 combinations.

Entries with no domain, by code system. Check these against the vocabulary used before reading them as gaps in the mapping.

| Code system | Entries |
| --- | --- |
| 2.16.840.1.113883.6.13 | 2,183 |
| 2.16.840.1.113883.6.1 | 1,324 |
| 2.16.840.1.113883.6.96 | 835 |
| 2.16.840.1.113883.19 | 75 |

## By configuration

Every clinical configuration that read at least one entry. Rejected rows are listed by the domain found.

| Configuration | Accepts | Read | Kept | Repeats | Rejected | Domains found |
| --- | --- | --- | --- | --- | --- | --- |
| Condition | Condition | 6,114 | 2,495 | 0 | 3,619 | Observation 3,527, none 92 |
| DEVICE-from-act_observation_playingEntity | Device | 14 | 0 | 0 | 14 | Observation 13, Drug 1 |
| DEVICE-from-medications_substance_administration | Device | 7,711 | 0 | 0 | 7,711 | Drug 7,711 |
| DEVICE-from-procedures | Device | 27,181 | 0 | 0 | 27,181 | none 27,181 |
| Immunization_immunization_activity | Drug | 2,010 | 2,010 | 0 | 0 | - |
| MEASUREMENT-from-procedure_procedure | Measurement | 27,181 | 8,189 | 0 | 18,992 | Procedure 12,438, Observation 3,548, none 3,001, Condition 5 |
| MEASUREMENT-from-results_organizer_observation | Measurement | 61,382 | 53,773 | 0 | 7,609 | Observation 6,285, none 1,324 |
| MEASUREMENT-from-vital_signs_organizer_observation | Measurement | 22,167 | 22,167 | 0 | 0 | - |
| Medication_medication_activity | Drug | 7,711 | 7,711 | 0 | 0 | - |
| OBSERVATION-from-Encounter | Observation | 9,482 | 6,939 | 0 | 2,543 | Procedure 2,452, none 91 |
| OBSERVATION-from-Procedure | Observation | 27,181 | 3,548 | 0 | 23,633 | Procedure 12,438, Measurement 8,189, none 3,001, Condition 5 |
| Observation | Observation | 61,382 | 6,285 | 0 | 55,097 | Measurement 53,773, none 1,324 |
| Observation_social_history_smoking | Observation | 33 | 33 | 0 | 0 | - |
| PROCEDURE-from-Immunization_manufactured_material | Procedure | 2,010 | 0 | 0 | 2,010 | Drug 2,010 |
| PROCEDURE-from-encounter_encounter | Procedure | 9,482 | 2,452 | 0 | 7,030 | Observation 6,939, none 91 |
| PROCEDURE-from-procedure_procedure | Procedure | 27,181 | 12,438 | 0 | 14,743 | Measurement 8,189, Observation 3,548, none 3,001, Condition 5 |
| PROCEDURE-from-results_observation | Procedure | 61,382 | 0 | 0 | 61,382 | Measurement 53,773, Observation 6,285, none 1,324 |
| Visit | Visit | 9,482 | 91 | 0 | 9,391 | Observation 6,939, Procedure 2,452 |
