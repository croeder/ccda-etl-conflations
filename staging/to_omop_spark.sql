-- Made from to_omop.sql by to_spark.py. Change that file, not this one, and run `python3 staging/to_spark.py`.
-- Needs Spark 4, the staging tables and codemap as tables or views, and TIMESTAMP_NTZ for the staged times.
-- Staging to OMOP for C-CDA: the vocabulary, the routing, the visits and the rules of each OMOP table.
-- Reproduces the records of the conversion package, for all 51 of its configurations. Two of those can match
-- no valid document (dispenses, and supplies in Medical Equipment), so they have no rule here; the entries
-- they were meant for are staged [D15].
--
-- Input: the staging tables and codemap(code_system, code, source_concept_id, domain_id, concept_id).

-- How the package writes values: missing is 'None' inside a hash or a joined value, text is cut at
-- 50 characters, a joined value is trimmed, and an id is the first 13 hex digits of an MD5.
CREATE OR REPLACE TEMPORARY FUNCTION py(x STRING) RETURNS STRING RETURN coalesce(x, 'None');
-- a number as Python writes it: digits from 0.0001 up to 1e16, and otherwise an exponent of at least two digits
CREATE OR REPLACE TEMPORARY FUNCTION py_num(x DOUBLE) RETURNS STRING RETURN
    CASE WHEN x IS NULL THEN 'None'
         WHEN instr(x::STRING, 'E') = 0 THEN x::STRING
         WHEN abs(x) >= 1e16 OR abs(x) < 1e-4 THEN
             replace(split_part(x::STRING, 'E', 1), '.0', '') || 'e' || CASE WHEN x::STRING LIKE '%E-%' THEN '-' ELSE '+' END
             || lpad(replace(split_part(x::STRING, 'E', 2), '-', ''), greatest(2, length(replace(split_part(x::STRING, 'E', 2), '-', ''))), '0')
         WHEN abs(x) >= 1 THEN regexp_replace((x::STRING)::DECIMAL(38, 18)::STRING, '0+$', '') || CASE WHEN x = floor(x) THEN '0' ELSE '' END
         ELSE regexp_replace((x::STRING)::DECIMAL(38, 30)::STRING, '0+$', '') END;
CREATE OR REPLACE TEMPORARY FUNCTION clip(x STRING) RETURNS STRING RETURN left(regexp_replace(x, '\n+', ' '), 50);
CREATE OR REPLACE TEMPORARY FUNCTION row_id(x STRING) RETURNS BIGINT RETURN conv(left(md5(x), 13), 16, 10)::BIGINT;
CREATE OR REPLACE TEMPORARY FUNCTION end_of_day(t TIMESTAMP_NTZ, day_only BOOLEAN) RETURNS TIMESTAMP_NTZ RETURN
    CASE WHEN day_only THEN t + INTERVAL '23:59:59' HOUR TO SECOND ELSE t END;
CREATE OR REPLACE TEMPORARY FUNCTION strip(x STRING) RETURNS STRING RETURN regexp_replace(x, '^\\s+|\\s+$', '');
CREATE OR REPLACE TEMPORARY FUNCTION join_code(a STRING, b STRING) RETURNS STRING RETURN
    left(CASE WHEN a IS NULL AND b IS NULL THEN '' ELSE strip(concat_ws('|', a, b)) END, 50);

----------------------------------------------------------------------------------------------------
-- Codes. This is the whole cost of a vocabulary change, with everything below it.

DROP TABLE IF EXISTS event_code;
CREATE TABLE event_code USING parquet AS
SELECT c.event_id, c.code_type, clip(c.code_value) AS code, clip(c.code_system) AS code_system,
       m.domain_id, m.concept_id, m.source_concept_id
FROM staging_event_code c
LEFT JOIN codemap m ON m.code_system = clip(c.code_system) AND m.code = clip(c.code_value);

DROP TABLE IF EXISTS coded_event;
CREATE TABLE coded_event USING parquet AS
SELECT e.*, d.filename, d.data_partner_id, clip(e.source_id_root) AS id_root, clip(e.source_id_extension) AS id_extension,
       e.mood_code = 'EVN' AND e.status_code IN ('active', 'completed') AS done,      -- [D5]
       c.code, c.code_system, c.domain_id, c.concept_id, c.source_concept_id
FROM staging_event e
JOIN staging_document d ON d.document_id = e.document_id
-- a medication's code is its product's, a problem's is its value, and a substance's is the participant's
LEFT JOIN event_code c ON c.event_id = e.event_id
      AND c.code_type = CASE e.section WHEN 'medications' THEN 'product' WHEN 'immunizations' THEN 'product'
                                       WHEN 'problems' THEN 'value_first' WHEN 'substances' THEN 'substance' ELSE 'event' END;

----------------------------------------------------------------------------------------------------
-- Visits and providers, which come first because every other table refers to them [D16].

-- An encounter's own code, then its first four translations; the first that has an answer gives it.
DROP TABLE IF EXISTS visit_code;
CREATE TABLE visit_code USING parquet AS
WITH c AS (
    SELECT event_id, concept_id, domain_id, source_concept_id, nullif(join_code(code_system, code), '') AS source_value,
           CASE code_type WHEN 'event' THEN 0 WHEN 'translation_1' THEN 1 WHEN 'translation_2' THEN 2
                          WHEN 'translation_3' THEN 3 WHEN 'translation_4' THEN 4 END AS n
    FROM event_code
    WHERE code_type IN ('event', 'translation_1', 'translation_2', 'translation_3', 'translation_4')
          AND event_id IN (SELECT event_id FROM staging_visit_detail)
)
SELECT event_id,
       min_by(concept_id, n) FILTER (WHERE concept_id IS NOT NULL) AS concept_id,
       min_by(domain_id, n) FILTER (WHERE domain_id IS NOT NULL) AS domain_id,
       min_by(source_concept_id, n) FILTER (WHERE source_concept_id IS NOT NULL) AS source_concept_id,
       min_by(source_value, n) FILTER (WHERE source_value IS NOT NULL) AS source_value
FROM c GROUP BY event_id;

-- Every encounter, whatever its domain: the package counts the ones it rejects when it looks for a document's only visit.
DROP TABLE IF EXISTS visit_all;
CREATE TABLE visit_all USING parquet AS
WITH v AS (
    SELECT e.document_id, e.patient_id, e.filename, e.data_partner_id, e.statement, e.id_root, e.id_extension,
           coalesce(c.concept_id, 0) AS concept_id, coalesce(c.domain_id, 'Visit') AS domain_id,
           c.source_concept_id, c.source_value,
           coalesce(time_low_known, time_value) AS s, coalesce(time_high_known, time_value, time_low)::DATE AS end_date,
           coalesce(end_of_day(time_high_known, time_high_known_day_only), end_of_day(time_value, time_value_day_only),
                    end_of_day(time_low, time_low_day_only)) AS end_time,
           clip(x.facility_id_root) AS facility_root, clip(x.facility_id_extension) AS facility_extension,
           row_id(concat_ws('|', py(clip(x.street)), py(clip(x.city)), py(clip(x.state)), py(clip(x.zip)), py(clip(x.given)),
                            py(clip(x.family)), py(clip(x.performer_id_root)), py(clip(x.performer_id_extension)))) AS provider_id
    FROM coded_event e
    JOIN staging_visit_detail x ON x.event_id = e.event_id
    LEFT JOIN visit_code c ON c.event_id = e.event_id
    WHERE e.statement = 'encompassingEncounter' OR e.mood_code = 'EVN'
)
SELECT *, row_id(concat_ws('|', py(id_root), py(id_extension), py(patient_id), py(provider_id), py(concept_id), py(source_value),
                           py(s::DATE), py(s), py(end_date), py(end_time), py(facility_root), py(facility_extension)))
              AS visit_occurrence_id
FROM v;

DROP TABLE IF EXISTS visit_occurrence;
CREATE TABLE visit_occurrence USING parquet AS
SELECT DISTINCT
       visit_occurrence_id, patient_id::BIGINT AS person_id, concept_id AS visit_concept_id, s::DATE AS visit_start_date,
       s AS visit_start_datetime, end_date AS visit_end_date, end_time AS visit_end_datetime, 32827 AS visit_type_concept_id,
       provider_id, row_id(concat_ws('|', py(facility_root), py(facility_extension))) AS care_site_id,
       source_value AS visit_source_value, source_concept_id AS visit_source_concept_id, CAST(NULL AS STRING) AS admitting_source_concept_id,
       '' AS admitting_source_value, CAST(NULL AS STRING) AS discharge_to_concept_id, '' AS discharge_to_source_value,
       CAST(NULL AS STRING) AS preceding_visit_occurrence_id, data_partner_id, filename,
       CASE statement WHEN 'encounter' THEN 'Visit' ELSE 'Visit_encompassingEncounter' END AS cfg_name, document_id
FROM visit_all WHERE domain_id = 'Visit';

DROP TABLE IF EXISTS provider_all;
CREATE TABLE provider_all USING parquet AS
WITH p AS (
    SELECT p.document_id, p.role, clip(p.street) AS street, clip(p.city) AS city, clip(p.state) AS state, clip(p.zip) AS zip,
           clip(p.given) AS given, clip(p.family) AS family, clip(p.id_root) AS id_root, clip(p.id_extension) AS id_extension,
           clip(p.npi) AS npi, CASE p.role WHEN 'performer' THEN clip(p.dea) END AS dea, m.concept_id AS specialty_concept_id,
           CASE p.role WHEN 'performer' THEN clip(x.role_id_root) END AS site_root,
           CASE p.role WHEN 'performer' THEN clip(x.role_id_extension) END AS site_extension
    FROM staging_provider p
    LEFT JOIN staging_event e ON e.event_id = p.event_id
    LEFT JOIN staging_visit_detail x ON x.event_id = p.event_id
    LEFT JOIN codemap m ON m.code_system = clip(p.code_system) AND m.code = clip(p.code_value)
    -- the package reads performers of encounters, and the other two of the encompassing encounter
    WHERE p.role = 'service' OR (p.role = 'performer' AND e.statement = 'encounter' AND e.mood_code = 'EVN')
          OR (p.role IN ('attending', 'responsible') AND e.statement = 'encompassingEncounter')
)
SELECT *, row_id(concat_ws('|', py(street), py(city), py(state), py(zip), py(given), py(family), py(id_root), py(id_extension),
                           py(npi), py(dea), py(specialty_concept_id),
                           -- for one of the four the package leaves the care site out
                           CASE WHEN role <> 'responsible' THEN concat_ws('|', py(site_root), py(site_extension)) END)) AS provider_id
FROM p;

DROP TABLE IF EXISTS provider;
CREATE TABLE provider USING parquet AS
SELECT DISTINCT
       provider_id, join_code(given, family) AS provider_name, npi, dea, specialty_concept_id,
       row_id(concat_ws('|', py(site_root), py(site_extension))) AS care_site_id, CAST(NULL AS STRING) AS year_of_birth,
       CAST(NULL AS STRING) AS gender_concept_id, '' AS provider_source_value, '' AS specialty_source_value,
       CAST(NULL AS STRING) AS specialty_source_concept_id, '' AS gender_source_value, CAST(NULL AS STRING) AS gender_source_concept_id,
       d.data_partner_id, d.filename,
       left(CASE role WHEN 'attending' THEN 'PROVIDER-from-encompassingEncounter_encounterParticipant'
                      WHEN 'responsible' THEN 'PROVIDER-from-encompassingEncounter_responsibleParty'
                      WHEN 'performer' THEN 'PROVIDER-from-encounter_performer_assignedEntity'
                      ELSE 'PROVIDER-from-serviceEvent_performer' END, 50) AS cfg_name, p.document_id
FROM provider_all p JOIN staging_document d ON d.document_id = p.document_id;

-- A record gets the document's provider, or visit, when the document names exactly one.
DROP TABLE IF EXISTS event;
CREATE TABLE event USING parquet AS
WITH p AS (
    SELECT document_id, max(provider_id) AS provider_id
    FROM (SELECT document_id, provider_id FROM provider_all UNION ALL SELECT document_id, provider_id FROM visit_all) x
    GROUP BY document_id HAVING count(*) = 1
), v AS (
    SELECT document_id, max(visit_occurrence_id) AS visit_occurrence_id FROM visit_all GROUP BY document_id HAVING count(*) = 1
)
SELECT e.*, p.provider_id, v.visit_occurrence_id
FROM coded_event e LEFT JOIN p ON p.document_id = e.document_id LEFT JOIN v ON v.document_id = e.document_id;

----------------------------------------------------------------------------------------------------
-- People and places.

DROP TABLE IF EXISTS location;
CREATE TABLE location USING parquet AS
WITH p AS (
    SELECT p.document_id, clip(p.street) AS street, clip(p.city) AS city, clip(p.state) AS state, clip(p.zip) AS zip,
           CASE p.role WHEN 'patient_address' THEN 'Location' WHEN 'facility' THEN 'Location_ee' ELSE 'Location_pr' END AS cfg_name
    FROM staging_place p LEFT JOIN staging_event e ON e.event_id = p.event_id
    WHERE p.role = 'patient_address' OR (p.role = 'facility' AND p.has_location)
          OR (p.role = 'participant' AND p.class_code = 'SDLOC' AND e.statement = 'encounter' AND e.mood_code = 'EVN')
)
SELECT DISTINCT
       row_id(concat_ws('|', py(street), py(city), py(state), py(zip))) AS location_id, street AS address_1, CAST(NULL AS STRING) AS address_2,
       city, state, zip, CAST(NULL AS STRING) AS county, CAST(NULL AS STRING) AS location_source_value, d.data_partner_id, d.filename, cfg_name, p.document_id
FROM p JOIN staging_document d ON d.document_id = p.document_id;

DROP TABLE IF EXISTS care_site;
CREATE TABLE care_site USING parquet AS
WITH p AS (
    SELECT p.document_id, clip(p.id_root) AS id_root, clip(p.id_extension) AS id_extension, clip(p.name) AS name,
           clip(p.code_value) AS code, clip(p.code_system) AS code_system, clip(p.street) AS street, clip(p.city) AS city,
           clip(p.state) AS state, clip(p.zip) AS zip, CASE p.role WHEN 'facility' THEN 'Care_Site_ee' ELSE 'Care_Site_pr' END AS cfg_name
    FROM staging_place p LEFT JOIN staging_event e ON e.event_id = p.event_id
    WHERE p.role = 'facility'
          OR (p.role = 'participant' AND p.class_code = 'SDLOC' AND e.statement = 'encounter' AND e.mood_code = 'EVN')
), s AS (
    SELECT *, concat_ws('|', py(id_root), py(id_extension), py(name), py(code), py(code_system), py(street), py(city), py(state),
                        py(zip)) AS source_value FROM p
)
SELECT DISTINCT
       row_id(source_value) AS care_site_id, name AS care_site_name, m.concept_id AS place_of_service_concept_id,
       row_id(concat_ws('|', py(street), py(city), py(state), py(zip))) AS location_id, source_value AS care_site_source_value,
       join_code(s.code, s.code_system) AS place_of_service_source_value, d.data_partner_id, d.filename, cfg_name, s.document_id
FROM s JOIN staging_document d ON d.document_id = s.document_id
LEFT JOIN codemap m ON m.code_system = s.code_system AND m.code = s.code;

DROP TABLE IF EXISTS person;
CREATE TABLE person USING parquet AS
WITH c AS (
    SELECT event_id,
           coalesce(max(CASE code_type WHEN 'gender' THEN concept_id END),
                    max(CASE code_type WHEN 'gender_translation' THEN concept_id END)) AS gender_concept_id,
           coalesce(max(CASE code_type WHEN 'race' THEN concept_id END), max(CASE code_type WHEN 'race_sdtc' THEN concept_id END),
                    max(CASE code_type WHEN 'race_translation' THEN concept_id END)) AS race_concept_id,
           coalesce(max(CASE code_type WHEN 'ethnicity' THEN concept_id END),
                    max(CASE code_type WHEN 'ethnicity_sdtc' THEN concept_id END),
                    max(CASE code_type WHEN 'ethnicity_translation' THEN concept_id END)) AS ethnicity_concept_id,
           coalesce(max(CASE code_type WHEN 'gender_any' THEN nullif(code, '') END),
                    max(CASE code_type WHEN 'gender_translation' THEN nullif(code, '') END)) AS gender_source_value,
           coalesce(max(CASE code_type WHEN 'race_any' THEN nullif(code, '') END),
                    max(CASE code_type WHEN 'race_sdtc' THEN nullif(code, '') END),
                    max(CASE code_type WHEN 'race_translation' THEN nullif(code, '') END)) AS race_source_value,
           coalesce(max(CASE code_type WHEN 'ethnicity_any' THEN nullif(code, '') END),
                    max(CASE code_type WHEN 'ethnicity_sdtc' THEN nullif(code, '') END),
                    max(CASE code_type WHEN 'ethnicity_translation' THEN nullif(code, '') END)) AS ethnicity_source_value
    FROM event_code WHERE event_id IN (SELECT event_id FROM staging_event WHERE section = 'patient') GROUP BY event_id
)
SELECT DISTINCT
       e.patient_id::BIGINT AS person_id, c.gender_concept_id, year(e.time_value) AS year_of_birth, month(e.time_value) AS month_of_birth,
       day(e.time_value) AS day_of_birth, e.time_value AS birth_datetime, c.race_concept_id, c.ethnicity_concept_id,
       row_id(concat_ws('|', py(clip(p.street)), py(clip(p.city)), py(clip(p.state)), py(clip(p.zip)))) AS location_id,
       CAST(NULL AS STRING) AS provider_id, 0 AS care_site_id, '' AS person_source_value, c.gender_source_value, CAST(NULL AS STRING) AS gender_source_concept_id,
       c.race_source_value, CAST(NULL AS STRING) AS race_source_concept_id, c.ethnicity_source_value, CAST(NULL AS STRING) AS ethnicity_source_concept_id,
       e.data_partner_id, e.filename, 'Person' AS cfg_name, e.document_id
FROM event e
JOIN staging_place p ON p.event_id = e.event_id AND p.role = 'patient'
LEFT JOIN c ON c.event_id = e.event_id
WHERE e.section = 'patient';

----------------------------------------------------------------------------------------------------
-- The clinical tables. Each is made with the document's only visit, if it has one, in a raw_ table.
-- window_start and window_end are the times used after that to look for a better visit.

DROP TABLE IF EXISTS event_value;
CREATE TABLE event_value USING parquet AS
SELECT v.event_id, v.result_value, clip(v.result_unit) AS unit, clip(v.first_value) AS first_value,
       clip(v.first_value_text) AS first_text,
       f.code AS first_code, f.code_system AS first_system, ce.code AS ce_code, ce.code_system AS ce_system,
       cd.code AS cd_code, cd.code_system AS cd_system,
       f.concept_id AS first_concept_id, coalesce(ce.concept_id, cd.concept_id, f.concept_id) AS best_concept_id,
       coalesce(ce.concept_id, cd.concept_id) AS typed_concept_id,
       mu.concept_id AS unit_concept_id, mr.concept_id AS unit_by_url_concept_id
FROM staging_measurement_detail v
LEFT JOIN event_code f ON f.event_id = v.event_id AND f.code_type = 'value_first'
LEFT JOIN event_code ce ON ce.event_id = v.event_id AND ce.code_type = 'value_ce'
LEFT JOIN event_code cd ON cd.event_id = v.event_id AND cd.code_type = 'value_cd'
LEFT JOIN codemap mu ON mu.code_system = '2.16.840.1.113883.6.8' AND mu.code = clip(v.result_unit)
-- one configuration, results to observation, looks units up under a URL instead of the OID C-CDA uses
LEFT JOIN codemap mr ON mr.code_system = 'http://unitsofmeasure.org' AND mr.code = clip(v.result_unit);

DROP TABLE IF EXISTS raw_procedure;
CREATE TABLE raw_procedure USING parquet AS
WITH p AS (
    -- only from the Procedures section does the package fill in a provider and a source code
    SELECT *, CASE section WHEN 'procedures' THEN provider_id END AS known_provider_id,
           section = 'procedures' AS is_procedures, coalesce(time_value, time_low, time_high) AS t
    FROM event
    WHERE domain_id = 'Procedure' AND ((section = 'procedures' AND done)
           OR (section = 'results' AND (statement = 'observation' OR (statement = 'procedure' AND done)))
           OR section IN ('encounters', 'immunizations'))
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), py(known_provider_id), py(code), py(code_system), py(t::DATE), py(t),
                        py(id_root), py(id_extension))) AS procedure_occurrence_id,
       patient_id::BIGINT AS person_id, concept_id AS procedure_concept_id, t::DATE AS procedure_date, t AS procedure_datetime,
       32817 AS procedure_type_concept_id, CAST(NULL AS STRING) AS modifier_concept_id, CAST(NULL AS STRING) AS quantity, known_provider_id AS provider_id,
       visit_occurrence_id, CAST(NULL AS STRING) AS visit_detail_id, CASE WHEN is_procedures THEN join_code(code, code_system) END AS procedure_source_value,
       CASE WHEN is_procedures THEN source_concept_id END AS procedure_source_concept_id,
       CASE WHEN is_procedures THEN '' END AS modifier_source_value, data_partner_id, filename,
       CASE section WHEN 'procedures' THEN 'PROCEDURE-from-procedure_' || statement
                    WHEN 'results' THEN 'PROCEDURE-from-results_' || statement
                    WHEN 'encounters' THEN 'PROCEDURE-from-encounter_encounter'
                    ELSE 'PROCEDURE-from-Immunization_manufactured_material' END AS cfg_name, document_id,
       t AS window_start, t AS window_end, FALSE AS window_dates
FROM p;

DROP TABLE IF EXISTS raw_measurement;
CREATE TABLE raw_measurement USING parquet AS
WITH m AS (
    SELECT e.*, coalesce(time_value, time_low, time_high) AS t, v.* EXCEPT (event_id),
           concat_ws('|', py(ce_system), py(ce_code), py(cd_system), py(cd_code), py(first_system), py(first_code),
                     py(first_value), py(first_text)) AS value_source_value
    FROM event e LEFT JOIN event_value v ON v.event_id = e.event_id
    WHERE domain_id = 'Measurement' AND ((section = 'procedures' AND (statement = 'procedure' OR (statement = 'act' AND done)))
           OR (section = 'results' AND statement <> 'organizer')
           OR (section = 'vital_signs' AND statement = 'observation')
           OR section = 'plan')
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), 'None', py(code), py(code_system), py(t::DATE), py(t), py_num(result_value),
                        py(best_concept_id), py(id_root), py(id_extension), value_source_value, py(unit))) AS measurement_id,
       patient_id::BIGINT AS person_id, concept_id AS measurement_concept_id, t::DATE AS measurement_date, t AS measurement_datetime,
       '' AS measurement_time, 32827 AS measurement_type_concept_id, '0' AS operator_concept_id, result_value AS value_as_number,
       best_concept_id AS value_as_concept_id, unit_concept_id, CAST(NULL AS STRING) AS range_low, CAST(NULL AS STRING) AS range_high, CAST(NULL AS STRING) AS provider_id,
       visit_occurrence_id, CAST(NULL AS STRING) AS visit_detail_id,
       CASE statement WHEN 'act' THEN code ELSE join_code(code, code_system) END AS measurement_source_value,
       CASE statement WHEN 'act' THEN NULL ELSE source_concept_id END AS measurement_source_concept_id,
       unit AS unit_source_value, value_source_value, data_partner_id, filename,
       CASE WHEN section = 'procedures' THEN 'MEASUREMENT-from-procedure_' || statement
            WHEN section = 'plan' THEN 'MEASUREMENT-from-plan-of-tmt_observation'
            WHEN statement = 'observation' THEN 'MEASUREMENT-from-' || section || '_organizer_observation'
            ELSE 'MEASUREMENT-from-results_procedure' END AS cfg_name, document_id,
       CASE statement WHEN 'act' THEN 'RESULTS' END AS source_section, t AS window_start, t AS window_end, FALSE AS window_dates
FROM m;

DROP TABLE IF EXISTS raw_observation;
CREATE TABLE raw_observation USING parquet AS
WITH o AS (
    SELECT e.*, v.* EXCEPT (event_id),
           -- from Results the package takes a coded value only if it is typed CE or CD, and writes 0 when there is none
           CASE section WHEN 'results' THEN coalesce(typed_concept_id, 0) ELSE first_concept_id END AS value_concept_id,
           CASE section WHEN 'results' THEN unit_by_url_concept_id ELSE unit_concept_id END AS known_unit_concept_id,
           -- for an act the package takes the date from one place and the datetime from three [D4]
           CASE statement WHEN 'act' THEN time_value ELSE coalesce(time_value, time_low, time_high) END::DATE AS d,
           coalesce(time_value, time_low, CASE statement WHEN 'act' THEN end_of_day(time_high, time_high_day_only)
                                                         ELSE time_high END) AS t
    FROM event e LEFT JOIN event_value v ON v.event_id = e.event_id
    WHERE domain_id = 'Observation' AND ((section = 'procedures' AND (statement = 'procedure' OR (statement = 'act' AND done)))
           OR (section = 'results' AND statement = 'observation')
           OR section IN ('encounters', 'assessments'))
), social AS (
    -- one record for each kind of social history an entry says it is
    SELECT e.*, k.code AS template, v.first_code, v.first_system, v.first_concept_id,
           coalesce(time_value, time_low, end_of_day(time_high, time_high_day_only)) AS t
    FROM event e JOIN event_code k ON k.event_id = e.event_id AND k.code_type = 'template'
    LEFT JOIN event_value v ON v.event_id = e.event_id
    WHERE e.section = 'social'
), history AS (
    SELECT s.document_id, s.patient_id, s.visit_occurrence_id, s.data_partner_id, s.filename, s.id_root, s.id_extension, s.t,
           s.code AS source_value, s.first_code, s.first_system, s.first_concept_id,
           -- in the other kinds the package's path for the date leaves out a prefix, and finds nothing
           CASE s.template WHEN '2.16.840.1.113883.10.20.22.4.78' THEN s.time_low END::DATE AS d, s.code, s.code_system,
           s.domain_id, s.concept_id,
           CASE s.template WHEN '2.16.840.1.113883.10.20.22.4.111' THEN 'cultural' WHEN '2.16.840.1.113883.10.20.22.4.109' THEN 'home_environment'
                           WHEN '2.16.840.1.113883.10.20.22.4.78' THEN 'smoking' WHEN '2.16.840.1.113883.10.20.22.4.85' THEN 'tobacco_use' END AS kind
    FROM social s
    UNION ALL
    -- a pregnancy gets a fixed code, and no date: the package looks for one where C-CDA has none
    SELECT s.document_id, s.patient_id, s.visit_occurrence_id, s.data_partner_id, s.filename, s.id_root, s.id_extension, s.t,
           s.code, s.first_code, s.first_system, s.first_concept_id, NULL::DATE, m.code, m.code_system, m.domain_id, m.concept_id, 'pregnancy'
    FROM social s JOIN codemap m ON m.code = '289908002' AND m.code_system = '2.16.840.1.113883.6.96'
    WHERE s.template = '2.16.840.1.113883.10.20.15.3.8'
), result AS (
    SELECT row_id(CASE section
               -- assessments get an id with no entry id and no time in it, so two on one day can share it
               WHEN 'assessments' THEN concat_ws('|', py(patient_id), 'None', py(code), py(code_system), py(d), '', py(unit))
               ELSE concat_ws('|', py(patient_id), 'None', py(code), py(code_system), py(d), py(t), py(first_text), py_num(result_value),
                              py(value_concept_id), py(id_extension), py(id_root), py(unit)) END) AS observation_id,
           patient_id, concept_id, d, t, 32827 AS type_concept_id, result_value,
           CASE section WHEN 'assessments' THEN '' ELSE first_text END AS value_as_string, value_concept_id, known_unit_concept_id,
           CASE WHEN section = 'procedures' AND statement = 'act' THEN NULL ELSE visit_occurrence_id END AS visit_occurrence_id,
           CASE section WHEN 'results' THEN join_code(code, code_system)
                ELSE concat_ws('|', py(code), py(code_system), py(first_system), py(first_code),
                               CASE section WHEN 'assessments' THEN '' ELSE py(first_text) END, py(first_value)) END AS source_value,
           CASE WHEN (section = 'procedures' AND statement = 'act') OR section = 'results' THEN NULL ELSE source_concept_id END
               AS source_concept_id,
           unit, CASE WHEN section = 'procedures' AND statement = 'act' THEN NULL ELSE '' END AS qualifier_source_value,
           CAST(NULL AS STRING) AS value_source_value, data_partner_id, filename,
           CASE WHEN section = 'results' THEN 'Observation' WHEN section = 'encounters' THEN 'OBSERVATION-from-Encounter'
                WHEN section = 'assessments' AND statement = 'section' THEN 'OBSERVATION-from-assessments'
                WHEN section = 'assessments' THEN 'OBSERVATION-from-assessments_act'
                WHEN statement = 'act' THEN 'OBSERVATION-from-procedure_act' ELSE 'OBSERVATION-from-Procedure' END AS cfg_name, document_id
    FROM o
    UNION ALL
    SELECT row_id(concat_ws('|', py(patient_id), 'None', py(code), py(code_system), py(d), py(t), 'None', 'None', py(first_concept_id),
                            py(id_extension), py(id_root), 'None')),
           patient_id, concept_id, d, t, 32035, NULL, NULL, first_concept_id, NULL, visit_occurrence_id, source_value, NULL, NULL, NULL,
           CASE kind WHEN 'home_environment' THEN join_code(first_code, first_system) ELSE join_code(first_system, first_code) END,
           data_partner_id, filename, 'Observation_social_history_' || kind, document_id
    FROM history WHERE kind IS NOT NULL AND domain_id = 'Observation'
    UNION ALL
    -- whoever or whatever took part in an encounter; the package looks for its time in the participant, so there is none
    SELECT row_id(concat_ws('|', py(e.patient_id), 'None', py(m.code), py(m.code_system), 'None', 'None', 'None', 'None', 'None',
                            py(clip(p.known_id_extension)), py(clip(p.known_id_root)), 'None')),
           e.patient_id, m.concept_id, NULL, NULL, 32827, NULL, NULL, NULL, NULL, e.visit_occurrence_id,
           concat_ws('|', py(m.code), py(m.code_system), 'None', 'None', 'None', 'None'), m.source_concept_id, NULL, '', NULL,
           e.data_partner_id, e.filename, 'OBSERVATION-from-Encounter_participantRole', e.document_id
    FROM staging_place p JOIN event e ON e.event_id = p.event_id
    JOIN codemap m ON m.code_system = clip(p.code_system) AND m.code = clip(p.code_value)
    WHERE p.role = 'participant' AND e.section = 'encounters' AND m.domain_id = 'Observation'
)
SELECT DISTINCT
       observation_id, patient_id::BIGINT AS person_id, concept_id AS observation_concept_id, d AS observation_date,
       t AS observation_datetime, type_concept_id AS observation_type_concept_id, result_value AS value_as_number, value_as_string,
       value_concept_id AS value_as_concept_id, CAST(NULL AS STRING) AS qualifier_concept_id, known_unit_concept_id AS unit_concept_id,
       CAST(NULL AS STRING) AS provider_id, visit_occurrence_id, CAST(NULL AS STRING) AS visit_detail_id, source_value AS observation_source_value,
       source_concept_id AS observation_source_concept_id, unit AS unit_source_value, qualifier_source_value, value_source_value,
       data_partner_id, filename, cfg_name, document_id,
       coalesce(t, d::TIMESTAMP_NTZ) AS window_start, coalesce(t, d::TIMESTAMP_NTZ) AS window_end, t IS NULL AS window_dates
FROM result;

-- Mood, status and negation aren't checked, and a problem in any other domain is dropped, as the package does.
DROP TABLE IF EXISTS raw_condition;
CREATE TABLE raw_condition USING parquet AS
WITH c AS (
    SELECT *, coalesce(time_low_known, time_value) AS s, time_high_known::DATE AS end_date,
           end_of_day(time_high_known, time_high_known_day_only) AS end_time
    FROM event WHERE section = 'problems' AND statement = 'observation' AND domain_id = 'Condition'
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), py(provider_id), py(code), py(code_system), py(s::DATE), py(s), py(end_date),
                        py(end_time), py(id_root), py(id_extension))) AS condition_occurrence_id,
       patient_id::BIGINT AS person_id, concept_id AS condition_concept_id, s::DATE AS condition_start_date,
       s AS condition_start_datetime, end_date AS condition_end_date, end_time AS condition_end_datetime,
       32840 AS condition_type_concept_id, CAST(NULL AS STRING) AS condition_status_concept_id, '' AS stop_reason, provider_id,
       visit_occurrence_id, CAST(NULL AS STRING) AS visit_detail_id, join_code(code, code_system) AS condition_source_value,
       CAST(NULL AS STRING) AS condition_source_concept_id, '' AS condition_status_source_value, data_partner_id, filename,
       'Condition' AS cfg_name, document_id, s AS window_start, coalesce(end_time, s) AS window_end, FALSE AS window_dates
FROM c;

DROP TABLE IF EXISTS raw_drug;
CREATE TABLE raw_drug USING parquet AS
WITH x AS (
    SELECT e.*, clip(m.route_code) AS route_code, clip(m.route_system) AS route_system, clip(m.dose_unit) AS dose_unit,
           TRY_CAST(m.dose AS DOUBLE) AS quantity, r.concept_id AS route_concept_id, t.code_system AS translation_system,
           -- for medications the package looks for the translation's code in the wrong place, so only its system reaches the id
           CASE section WHEN 'immunizations' THEN t.code END AS translation_code,
           CASE section WHEN 'immunizations' THEN clip(m.lot_number) END AS lot_number,
           CASE section WHEN 'immunizations' THEN time_low ELSE time_low_known END AS low,
           CASE section WHEN 'immunizations' THEN time_low_day_only ELSE time_low_known_day_only END AS low_day_only,
           CASE section WHEN 'immunizations' THEN time_high ELSE time_high_known END AS high,
           CASE section WHEN 'immunizations' THEN time_high_day_only ELSE time_high_known_day_only END AS high_day_only,
           CASE section WHEN 'immunizations' THEN time_value ELSE coalesce(time_high_known, time_value_known) END::DATE AS verbatim_end_date
    FROM event e
    LEFT JOIN staging_medication_detail m ON m.event_id = e.event_id
    LEFT JOIN codemap r ON r.code_system = clip(m.route_system) AND r.code = clip(m.route_code)
    LEFT JOIN event_code t ON t.event_id = e.event_id AND t.code_type = 'translation_1'
    WHERE e.domain_id = 'Drug' AND ((section = 'medications' AND parent_event_id IS NULL AND mood_code = 'EVN')
                                    OR (section = 'immunizations' AND done))
), y AS (
    SELECT *, coalesce(low, time_value, time_high) AS s, coalesce(high, time_value, low)::DATE AS end_date,
           coalesce(end_of_day(high, high_day_only), end_of_day(time_value, time_value_day_only), end_of_day(low, low_day_only)) AS end_time
    FROM x
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), py(provider_id), py(code), py(code_system), py(translation_code), py(translation_system),
                        py(s::DATE), py(s), py(end_date), py(end_time), py_num(quantity), py(id_root), py(id_extension))) AS drug_exposure_id,
       patient_id::BIGINT AS person_id, concept_id AS drug_concept_id, s::DATE AS drug_exposure_start_date,
       s AS drug_exposure_start_datetime, end_date AS drug_exposure_end_date, end_time AS drug_exposure_end_datetime,
       verbatim_end_date, 32818 AS drug_type_concept_id, '' AS stop_reason,
       CAST(NULL AS STRING) AS refills, quantity, CAST(NULL AS STRING) AS days_supply, CAST(NULL AS STRING) AS sig, route_concept_id, lot_number, provider_id,
       visit_occurrence_id, CAST(NULL AS STRING) AS visit_detail_id, join_code(code, code_system) AS drug_source_value,
       source_concept_id AS drug_source_concept_id, join_code(route_code, route_system) AS route_source_value,
       dose_unit AS dose_unit_source_value, data_partner_id, filename,
       CASE section WHEN 'medications' THEN 'Medication_medication_activity' ELSE 'Immunization_immunization_activity' END AS cfg_name,
       document_id, s AS window_start, coalesce(end_time, s) AS window_end, FALSE AS window_dates
FROM y;

-- Nine configurations make devices, each with its own order of times [D4]. b is what each is made from.
DROP TABLE IF EXISTS raw_device;
CREATE TABLE raw_device USING parquet AS
WITH d AS (
    SELECT 'DEVICE-from-procedures' AS cfg_name, e.event_id, e.event_id AS source_event_id, c.code, c.code_system, c.concept_id,
           c.source_concept_id, coalesce(time_low, time_value)::DATE AS s_date, coalesce(time_low, time_value) AS s,
           time_high_known::DATE AS end_date, end_of_day(time_high_known, time_high_known_day_only) AS end_time,
           NULL::STRING AS quantity, u.unique_device_id
    FROM event e
    JOIN event_code c ON c.event_id = e.event_id AND c.code_type = 'device'
    LEFT JOIN staging_device_detail u ON u.event_id = e.event_id
    WHERE section IN ('procedures', 'devices') AND statement = 'procedure' AND parent_event_id IS NULL AND c.domain_id = 'Device'
    UNION ALL
    -- two configurations read the same medication when the section's entries are optional, so it becomes two devices [D13]
    SELECT 'DEVICE-from-medications_consumable', e.event_id, e.event_id, code, code_system, concept_id, source_concept_id,
           coalesce(time_value, time_low, time_high)::DATE, coalesce(time_low, time_high),
           coalesce(time_value, time_low, time_high)::DATE,
           coalesce(end_of_day(time_low, time_low_day_only), end_of_day(time_high, time_high_day_only)), NULL, u.unique_device_id
    FROM event e LEFT JOIN staging_device_detail u ON u.event_id = e.event_id
    WHERE section = 'medications' AND parent_event_id IS NULL AND domain_id = 'Device' AND entries_optional
    UNION ALL
    SELECT 'DEVICE-from-medications_substance_administration', e.event_id, e.event_id, code, code_system, concept_id, source_concept_id,
           coalesce(time_low, time_value)::DATE, coalesce(time_low, time_value), NULL, NULL, NULL, u.unique_device_id
    FROM event e LEFT JOIN staging_device_detail u ON u.event_id = e.event_id
    WHERE section = 'medications' AND parent_event_id IS NULL AND domain_id = 'Device'
    UNION ALL
    -- inside another medication: the outer one gives the id, and the times the inner one lacks
    SELECT CASE e.statement WHEN 'supply' THEN 'DEVICE-from-medications_supply'
                            ELSE 'DEVICE-from-medications_nested_substanceAdministration' END,
           e.event_id, p.event_id, e.code, e.code_system, e.concept_id, e.source_concept_id,
           coalesce(e.time_low, p.time_low, p.time_value)::DATE, coalesce(e.time_low, p.time_low, p.time_value),
           coalesce(e.time_high_known, p.time_high_known)::DATE,
           coalesce(end_of_day(e.time_high_known, e.time_high_known_day_only), end_of_day(p.time_high_known, p.time_high_known_day_only)),
           clip(CASE e.statement WHEN 'supply' THEN x.quantity ELSE x.dose END), u.unique_device_id
    FROM event e
    JOIN event p ON p.event_id = e.parent_event_id
    LEFT JOIN staging_medication_detail x ON x.event_id = e.event_id
    LEFT JOIN staging_device_detail u ON u.event_id = e.event_id
    WHERE e.section = 'medications' AND e.domain_id = 'Device'
    UNION ALL
    -- a substance in a concern, in any section: the act gives the id, and the times the observation lacks
    SELECT 'DEVICE-from-act_observation_playingEntity', e.event_id, p.event_id, e.code, e.code_system, e.concept_id, e.source_concept_id,
           coalesce(e.time_low, p.time_low, e.time_value, p.time_value)::DATE, coalesce(e.time_low, p.time_low, e.time_value, p.time_value),
           coalesce(e.time_high_known, p.time_high_known)::DATE,
           coalesce(end_of_day(e.time_high_known, e.time_high_known_day_only), end_of_day(p.time_high_known, p.time_high_known_day_only)),
           NULL, u.unique_device_id
    FROM event e
    JOIN event p ON p.event_id = e.parent_event_id
    LEFT JOIN staging_device_detail u ON u.event_id = e.event_id
    WHERE e.section = 'substances' AND e.domain_id = 'Device'
    UNION ALL
    -- Medical Equipment, one row for each device an entry names; "DEVICE-from-procedures" reads the same procedures
    SELECT CASE WHEN p.event_id IS NULL THEN 'Device_procedure' ELSE 'Device_organizer_' || e.statement END,
           e.event_id, e.event_id, m.code, m.code_system, m.concept_id, m.source_concept_id,
           coalesce(e.time_low, e.time_value, p.time_low)::DATE, coalesce(e.time_low, e.time_value, p.time_low),
           coalesce(CASE e.statement WHEN 'supply' THEN e.time_high_known END, p.time_high_known)::DATE,
           coalesce(CASE e.statement WHEN 'supply' THEN end_of_day(e.time_high_known, e.time_high_known_day_only) END,
                    end_of_day(p.time_high_known, p.time_high_known_day_only)),
           NULL, k.unique_device_id
    FROM event e
    LEFT JOIN event p ON p.event_id = e.parent_event_id
    JOIN staging_participant_device k ON k.event_id = e.event_id
    JOIN codemap m ON m.code_system = clip(k.code_system) AND m.code = clip(k.code_value)
    WHERE e.section = 'devices' AND m.domain_id = 'Device' AND (e.statement = 'supply' OR k.participant_type = 'DEV')
          AND CASE WHEN e.parent_event_id IS NULL THEN e.done AND e.statement = 'procedure' ELSE p.done END
)
SELECT DISTINCT
       row_id(concat_ws('|', py(b.patient_id), py(b.provider_id), py(d.code), py(d.code_system), py(s_date), py(s), py(end_date),
                        py(end_time), py(b.id_root), py(b.id_extension))) AS device_exposure_id,
       b.patient_id::BIGINT AS person_id, d.concept_id AS device_concept_id, s_date AS device_exposure_start_date,
       s AS device_exposure_start_datetime, end_date AS device_exposure_end_date, end_time AS device_exposure_end_datetime,
       32817 AS device_type_concept_id, clip(d.unique_device_id) AS unique_device_id, quantity, b.provider_id, b.visit_occurrence_id,
       CAST(NULL AS STRING) AS visit_detail_id, join_code(d.code, d.code_system) AS device_source_value,
       d.source_concept_id AS device_source_concept_id, b.data_partner_id, b.filename, clip(d.cfg_name) AS cfg_name, b.document_id,
       coalesce(s, s_date::TIMESTAMP_NTZ) AS window_start, coalesce(end_time, end_date::TIMESTAMP_NTZ, s, s_date::TIMESTAMP_NTZ) AS window_end,
       -- a start with a time can't be compared with an end without one, or the reverse; the package then finds no visit
       CASE WHEN (s IS NULL) = CASE WHEN end_time IS NOT NULL THEN FALSE WHEN end_date IS NOT NULL THEN TRUE ELSE s IS NULL END
            THEN s IS NULL END AS window_dates
FROM d JOIN event b ON b.event_id = d.source_event_id;

----------------------------------------------------------------------------------------------------
-- The visit a record belongs to: the only one, from the Encounters section, that its times fall in [D16].
-- If there is none, or more than one, the record keeps the visit it has.

DROP TABLE IF EXISTS visit_match;
CREATE TABLE visit_match USING parquet AS
WITH w AS (
    SELECT document_id, window_start, window_end, window_dates FROM raw_procedure
    UNION SELECT document_id, window_start, window_end, window_dates FROM raw_measurement
    UNION SELECT document_id, window_start, window_end, window_dates FROM raw_observation
    UNION SELECT document_id, window_start, window_end, window_dates FROM raw_condition
    UNION SELECT document_id, window_start, window_end, window_dates FROM raw_drug
    UNION SELECT document_id, window_start, window_end, window_dates FROM raw_device
), v AS (
    SELECT document_id, visit_occurrence_id, FALSE AS dates, visit_start_datetime AS s,
           -- a visit that starts and ends at one moment lasts to the end of the day
           CASE WHEN visit_start_datetime IS DISTINCT FROM visit_end_datetime THEN visit_end_datetime
                ELSE end_of_day(visit_end_date::TIMESTAMP_NTZ, TRUE) END AS e
    FROM visit_occurrence WHERE cfg_name = 'Visit'
    UNION ALL
    -- for a record that has dates and no times
    SELECT document_id, visit_occurrence_id, TRUE, visit_start_date::TIMESTAMP_NTZ, visit_end_date::TIMESTAMP_NTZ
    FROM visit_occurrence WHERE cfg_name = 'Visit'
)
SELECT w.document_id, w.window_start, w.window_end, w.window_dates, max(v.visit_occurrence_id) AS matched_visit_id
FROM w JOIN v ON v.document_id = w.document_id AND v.dates = w.window_dates
     AND w.window_start >= v.s AND w.window_start <= v.e AND w.window_end >= v.s AND w.window_end <= v.e
GROUP BY w.document_id, w.window_start, w.window_end, w.window_dates HAVING count(*) = 1;

DROP TABLE IF EXISTS procedure_occurrence;
CREATE TABLE procedure_occurrence USING parquet AS
SELECT r.* EXCEPT (visit_occurrence_id, window_start, window_end, window_dates),
       coalesce(m.matched_visit_id, r.visit_occurrence_id) AS visit_occurrence_id
FROM raw_procedure r LEFT JOIN visit_match m ON m.document_id = r.document_id AND m.window_start = r.window_start
     AND m.window_end = r.window_end AND m.window_dates = r.window_dates;

DROP TABLE IF EXISTS measurement;
CREATE TABLE measurement USING parquet AS
SELECT r.* EXCEPT (visit_occurrence_id, window_start, window_end, window_dates),
       coalesce(m.matched_visit_id, r.visit_occurrence_id) AS visit_occurrence_id
FROM raw_measurement r LEFT JOIN visit_match m ON m.document_id = r.document_id AND m.window_start = r.window_start
     AND m.window_end = r.window_end AND m.window_dates = r.window_dates;

DROP TABLE IF EXISTS observation;
CREATE TABLE observation USING parquet AS
SELECT r.* EXCEPT (visit_occurrence_id, window_start, window_end, window_dates),
       coalesce(m.matched_visit_id, r.visit_occurrence_id) AS visit_occurrence_id
FROM raw_observation r LEFT JOIN visit_match m ON m.document_id = r.document_id AND m.window_start = r.window_start
     AND m.window_end = r.window_end AND m.window_dates = r.window_dates;

DROP TABLE IF EXISTS condition_occurrence;
CREATE TABLE condition_occurrence USING parquet AS
SELECT r.* EXCEPT (visit_occurrence_id, window_start, window_end, window_dates),
       coalesce(m.matched_visit_id, r.visit_occurrence_id) AS visit_occurrence_id
FROM raw_condition r LEFT JOIN visit_match m ON m.document_id = r.document_id AND m.window_start = r.window_start
     AND m.window_end = r.window_end AND m.window_dates = r.window_dates;

DROP TABLE IF EXISTS drug_exposure;
CREATE TABLE drug_exposure USING parquet AS
SELECT r.* EXCEPT (visit_occurrence_id, window_start, window_end, window_dates),
       coalesce(m.matched_visit_id, r.visit_occurrence_id) AS visit_occurrence_id
FROM raw_drug r LEFT JOIN visit_match m ON m.document_id = r.document_id AND m.window_start = r.window_start
     AND m.window_end = r.window_end AND m.window_dates = r.window_dates;

DROP TABLE IF EXISTS device_exposure;
CREATE TABLE device_exposure USING parquet AS
SELECT r.* EXCEPT (visit_occurrence_id, window_start, window_end, window_dates),
       coalesce(m.matched_visit_id, r.visit_occurrence_id) AS visit_occurrence_id
FROM raw_device r LEFT JOIN visit_match m ON m.document_id = r.document_id AND m.window_start = r.window_start
     AND m.window_end = r.window_end AND m.window_dates = r.window_dates;
