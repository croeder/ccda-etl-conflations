-- Staging to OMOP for C-CDA Procedures, Results and Vital Signs: the vocabulary, the routing and the rules of each OMOP table.
-- Reproduces the records of the conversion package's 14 configurations for these three sections.
--
-- Input: the staging tables and codemap(code_system, code, source_concept_id, domain_id, concept_id).

-- How the package writes values: missing is 'None' inside a hash or a joined value, text is cut at
-- 50 characters, and an id is the first 13 hex digits of an MD5.
CREATE OR REPLACE MACRO py(x) AS coalesce(x::VARCHAR, 'None');
CREATE OR REPLACE MACRO clip(x) AS left(regexp_replace(x, '\n+', ' ', 'g'), 50);
CREATE OR REPLACE MACRO row_id(x) AS ('0x' || left(md5(x), 13))::BIGINT;
CREATE OR REPLACE MACRO end_of_day(t, day_only) AS CASE WHEN day_only THEN t + INTERVAL '23:59:59' ELSE t END;
CREATE OR REPLACE MACRO join_code(a, b) AS left(CASE WHEN a IS NULL AND b IS NULL THEN '' ELSE concat_ws('|', a, b) END, 50);

CREATE OR REPLACE TEMP TABLE event_code AS
SELECT event_id, code_type, clip(code_value) AS code, clip(code_system) AS code_system FROM staging_event_code;

-- One row per event with its code mapped. This join is the whole cost of a vocabulary change.
CREATE OR REPLACE TEMP TABLE event AS
SELECT e.*, d.filename, d.data_partner_id, d.provider_id, d.visit_occurrence_id,
       clip(e.source_id_root) AS id_root, clip(e.source_id_extension) AS id_extension,
       -- the package takes entries of each kind only under these conditions [D5]
       e.mood_code = 'EVN' AND e.status_code IN ('active', 'completed') AS done,
       c.code, c.code_system, m.domain_id, m.concept_id, m.source_concept_id
FROM staging_event e
JOIN staging_document d USING (document_id)
LEFT JOIN event_code c ON c.event_id = e.event_id AND c.code_type = 'event'
LEFT JOIN codemap m ON m.code_system = c.code_system AND m.code = c.code;

CREATE OR REPLACE TEMP TABLE event_value AS
SELECT v.event_id, v.result_value, clip(v.result_unit) AS unit, clip(v.first_value) AS first_value,
       clip(v.first_value_text) AS first_text,
       f.code AS first_code, f.code_system AS first_system, ce.code AS ce_code, ce.code_system AS ce_system,
       cd.code AS cd_code, cd.code_system AS cd_system,
       mf.concept_id AS first_concept_id, coalesce(mce.concept_id, mcd.concept_id, mf.concept_id) AS best_concept_id,
       coalesce(mce.concept_id, mcd.concept_id) AS typed_concept_id,
       mu.concept_id AS unit_concept_id, mr.concept_id AS unit_by_url_concept_id
FROM staging_measurement_detail v
LEFT JOIN event_code f ON f.event_id = v.event_id AND f.code_type = 'value_first'
LEFT JOIN event_code ce ON ce.event_id = v.event_id AND ce.code_type = 'value_ce'
LEFT JOIN event_code cd ON cd.event_id = v.event_id AND cd.code_type = 'value_cd'
LEFT JOIN codemap mf ON mf.code_system = f.code_system AND mf.code = f.code
LEFT JOIN codemap mce ON mce.code_system = ce.code_system AND mce.code = ce.code
LEFT JOIN codemap mcd ON mcd.code_system = cd.code_system AND mcd.code = cd.code
LEFT JOIN codemap mu ON mu.code_system = '2.16.840.1.113883.6.8' AND mu.code = clip(v.result_unit)
-- one configuration, results to observation, looks units up under a URL instead of the OID C-CDA uses
LEFT JOIN codemap mr ON mr.code_system = 'http://unitsofmeasure.org' AND mr.code = clip(v.result_unit);

CREATE OR REPLACE TABLE procedure_occurrence AS
WITH p AS (
    -- from Results the package fills in no provider and no source code
    SELECT * REPLACE (CASE section WHEN 'procedures' THEN provider_id END AS provider_id),
           section = 'procedures' AS is_procedures, coalesce(time_value, time_low, time_high) AS t
    FROM event
    WHERE domain_id = 'Procedure' AND ((section = 'procedures' AND done)
           OR (section = 'results' AND (statement = 'observation' OR (statement = 'procedure' AND done))))
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), py(provider_id), py(code), py(code_system), py(t::DATE), py(t),
                        py(id_root), py(id_extension))) AS procedure_occurrence_id,
       patient_id::BIGINT AS person_id, concept_id AS procedure_concept_id, t::DATE AS procedure_date, t AS procedure_datetime,
       32817 AS procedure_type_concept_id, NULL AS modifier_concept_id, NULL AS quantity, provider_id, visit_occurrence_id,
       NULL AS visit_detail_id, CASE WHEN is_procedures THEN join_code(code, code_system) END AS procedure_source_value,
       CASE WHEN is_procedures THEN source_concept_id END AS procedure_source_concept_id,
       CASE WHEN is_procedures THEN '' END AS modifier_source_value, data_partner_id, filename,
       CASE WHEN is_procedures THEN 'PROCEDURE-from-procedure_' ELSE 'PROCEDURE-from-results_' END || statement AS cfg_name, document_id
FROM p;

CREATE OR REPLACE TABLE measurement AS
WITH m AS (
    SELECT e.*, coalesce(time_value, time_low, time_high) AS t, v.* EXCLUDE (event_id),
           concat_ws('|', py(ce_system), py(ce_code), py(cd_system), py(cd_code), py(first_system), py(first_code),
                     py(first_value), py(first_text)) AS value_source_value
    FROM event e LEFT JOIN event_value v USING (event_id)
    WHERE domain_id = 'Measurement' AND ((section = 'procedures' AND (statement = 'procedure' OR (statement = 'act' AND done)))
           OR (section = 'results' AND statement <> 'organizer')
           OR (section = 'vital_signs' AND statement = 'observation'))
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), 'None', py(code), py(code_system), py(t::DATE), py(t), py(result_value),
                        py(best_concept_id), py(id_root), py(id_extension), value_source_value, py(unit))) AS measurement_id,
       patient_id::BIGINT AS person_id, concept_id AS measurement_concept_id, t::DATE AS measurement_date, t AS measurement_datetime,
       '' AS measurement_time, 32827 AS measurement_type_concept_id, '0' AS operator_concept_id, result_value AS value_as_number,
       best_concept_id AS value_as_concept_id, unit_concept_id, NULL AS range_low, NULL AS range_high, NULL AS provider_id,
       visit_occurrence_id, NULL AS visit_detail_id,
       CASE statement WHEN 'act' THEN code ELSE join_code(code, code_system) END AS measurement_source_value,
       CASE statement WHEN 'act' THEN NULL ELSE source_concept_id END AS measurement_source_concept_id,
       unit AS unit_source_value, value_source_value, data_partner_id, filename,
       CASE WHEN section = 'procedures' THEN 'MEASUREMENT-from-procedure_' || statement
            WHEN statement = 'observation' THEN 'MEASUREMENT-from-' || section || '_organizer_observation'
            ELSE 'MEASUREMENT-from-results_procedure' END AS cfg_name, document_id,
       CASE statement WHEN 'act' THEN 'RESULTS' END AS source_section
FROM m;

CREATE OR REPLACE TABLE observation AS
WITH o AS (
    -- from Results the package takes a coded value only if it is typed CE or CD, and writes 0 when there is none
    SELECT e.*, v.* EXCLUDE (event_id) REPLACE (
               CASE section WHEN 'results' THEN coalesce(typed_concept_id, 0) ELSE first_concept_id END AS first_concept_id,
               CASE section WHEN 'results' THEN unit_by_url_concept_id ELSE unit_concept_id END AS unit_concept_id),
           -- for an act the package takes the date from one place and the datetime from three [D4]
           CASE statement WHEN 'act' THEN time_value ELSE coalesce(time_value, time_low, time_high) END::DATE AS d,
           coalesce(time_value, time_low, CASE statement WHEN 'act' THEN end_of_day(time_high, time_high_day_only)
                                                         ELSE time_high END) AS t
    FROM event e LEFT JOIN event_value v USING (event_id)
    WHERE domain_id = 'Observation' AND ((section = 'procedures' AND (statement = 'procedure' OR (statement = 'act' AND done)))
           OR (section = 'results' AND statement = 'observation'))
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), 'None', py(code), py(code_system), py(d), py(t), py(first_text),
                        py(result_value), py(first_concept_id), py(id_extension), py(id_root), py(unit))) AS observation_id,
       patient_id::BIGINT AS person_id, concept_id AS observation_concept_id, d AS observation_date, t AS observation_datetime,
       32827 AS observation_type_concept_id, result_value AS value_as_number, first_text AS value_as_string,
       first_concept_id AS value_as_concept_id, NULL AS qualifier_concept_id, unit_concept_id, NULL AS provider_id,
       CASE statement WHEN 'act' THEN NULL ELSE visit_occurrence_id END AS visit_occurrence_id, NULL AS visit_detail_id,
       CASE section WHEN 'results' THEN join_code(code, code_system)
            ELSE concat_ws('|', py(code), py(code_system), py(first_system), py(first_code), py(first_text), py(first_value)) END
           AS observation_source_value,
       CASE WHEN statement = 'act' OR section = 'results' THEN NULL ELSE source_concept_id END AS observation_source_concept_id,
       unit AS unit_source_value, CASE statement WHEN 'act' THEN NULL ELSE '' END AS qualifier_source_value,
       data_partner_id, filename,
       CASE WHEN section = 'results' THEN 'Observation' WHEN statement = 'act' THEN 'OBSERVATION-from-procedure_act'
            ELSE 'OBSERVATION-from-Procedure' END AS cfg_name,
       document_id
FROM o;

CREATE OR REPLACE TABLE device_exposure AS
WITH d AS (
    SELECT e.* EXCLUDE (code, code_system, domain_id, concept_id, source_concept_id), c.code, c.code_system, m.concept_id,
           m.source_concept_id, clip(x.unique_device_id) AS unique_device_id,
           coalesce(time_low, time_value) AS s,                           -- low first, unlike the other tables [D4]
           time_high_known::DATE AS end_date, end_of_day(time_high_known, time_high_known_day_only) AS end_time
    FROM event e
    JOIN event_code c ON c.event_id = e.event_id AND c.code_type = 'device'
    JOIN codemap m ON m.code_system = c.code_system AND m.code = c.code
    LEFT JOIN staging_device_detail x ON x.event_id = e.event_id
    WHERE section IN ('procedures', 'devices') AND statement = 'procedure' AND m.domain_id = 'Device'
)
SELECT DISTINCT
       row_id(concat_ws('|', py(patient_id), py(provider_id), py(code), py(code_system), py(s::DATE), py(s), py(end_date),
                        py(end_time), py(id_root), py(id_extension))) AS device_exposure_id,
       patient_id::BIGINT AS person_id, concept_id AS device_concept_id, s::DATE AS device_exposure_start_date,
       s AS device_exposure_start_datetime, end_date AS device_exposure_end_date, end_time AS device_exposure_end_datetime,
       32817 AS device_type_concept_id, unique_device_id, NULL AS quantity, provider_id, visit_occurrence_id,
       NULL AS visit_detail_id, join_code(code, code_system) AS device_source_value,
       source_concept_id AS device_source_concept_id, data_partner_id, filename, 'DEVICE-from-procedures' AS cfg_name, document_id
FROM d;
