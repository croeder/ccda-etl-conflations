33 documents: direct 128,197 records, staged 128,197, identical 128,197, missing 0, extra 0
  Condition 2,495, Immunization_immunization_activity 2,010, Location 33, MEASUREMENT-from-procedure_procedure 8,189, MEASUREMENT-from-results_organizer_observation 53,773, MEASUREMENT-from-vital_signs_organizer_observation 22,167, Medication_medication_activity 7,711, OBSERVATION-from-Encounter 6,939, OBSERVATION-from-Procedure 3,548, Observation 6,285, Observation_social_history_smoking 33, PROCEDURE-from-encounter_encounter 2,452, PROCEDURE-from-procedure_procedure 12,438, Person 33, Visit 91

33 documents, 258 MB, 153,729 staged events, 128,197 records, one core, median of 3. XML parsing alone takes 1.16 s.

| Seconds | Direct (the package) | Same code, nothing saved | Staged |
| --- | --- | --- | --- |
| First run | 20.78 | 4.99 | 5.13 |
| Re-run, new vocabulary | 20.78 | 4.99 | 0.54 |
| Re-run, adapter or schema changed | 20.78 | 4.99 | 5.13 |

Filling staging takes 4.59 s and mapping it to OMOP 0.54 s. The staging database is 10.8 MB.
