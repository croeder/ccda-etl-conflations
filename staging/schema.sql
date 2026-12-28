-- A staging layer for five C-CDA sections (Procedures, Results, Vital Signs, Medications, Problems), after Table 1 of Zhang et al., JAMIA 2026 (doi:10.1093/jamia/ocag193).
--
-- "paper" marks a column the paper gives as an example. Every other column was added because
-- converting to OMOP needs it; [Dn] refers to the decision in DECISIONS.md that explains it.

CREATE OR REPLACE TABLE staging_event (
    event_id             BIGINT,      -- paper
    patient_id           VARCHAR,     -- paper
    event_type           VARCHAR,     -- paper; the values are ours [D1]
    start_datetime       TIMESTAMP,   -- paper; the OMOP step can't use it [D4]
    source_format        VARCHAR,     -- paper
    document_id          INTEGER,     -- [D2] the row's document, in staging_document
    parent_event_id      BIGINT,      -- [D12] the panel, medication or concern an entry belongs to
    section              VARCHAR,     -- [D2] procedures | devices | results | vital_signs | medications | problems
    entries_optional     BOOLEAN,     -- [D13] the section has the template that lets it hold no entries
    statement            VARCHAR,     -- [D1] procedure | act | observation | organizer (a panel) |
                                      --      substanceAdministration | supply
    statement_number     INTEGER,     -- [D2] position among the document's staged entries
    source_id_root       VARCHAR,     -- [D3]
    source_id_extension  VARCHAR,     -- [D3]
    mood_code            VARCHAR,     -- [D5]
    status_code          VARCHAR,     -- [D5]
    negated              BOOLEAN,     -- [D6]
    time_value           TIMESTAMP,   -- [D4] effectiveTime/@value
    time_value_known     TIMESTAMP,   -- [D4] the same, from the first effectiveTime not marked unknown
    time_low             TIMESTAMP,   -- [D4] effectiveTime/low
    time_low_known       TIMESTAMP,   -- [D4] the first low not marked unknown
    time_high            TIMESTAMP,   -- [D4] effectiveTime/high
    time_high_known      TIMESTAMP,   -- [D4] the first high not marked unknown
    time_value_day_only  BOOLEAN,     -- [D4] the value gave a day and no time
    time_low_day_only    BOOLEAN,     -- [D4]
    time_low_known_day_only  BOOLEAN, -- [D4]
    time_high_day_only   BOOLEAN,     -- [D4]
    time_high_known_day_only BOOLEAN  -- [D4]
);

CREATE OR REPLACE TABLE staging_event_code (
    event_id      BIGINT,             -- paper
    code_value    VARCHAR,            -- paper
    code_system   VARCHAR,            -- paper
    code_type     VARCHAR,            -- paper; the values are ours: event | device | product | translation |
                                      --        value_ce | value_cd | value_first [D7]
    code_display  VARCHAR             -- paper
);

-- The paper gives one detail table per clinical domain, "routed by event_type", one row per event. An entry's
-- OMOP domain isn't known until its code is mapped, so here an event gets a row in each table it has fields for [D8].
CREATE OR REPLACE TABLE staging_measurement_detail (
    event_id          BIGINT,
    result_value      DOUBLE,         -- paper; the first value typed as a physical quantity (PQ)
    result_unit       VARCHAR,        -- paper
    ref_range         VARCHAR,        -- paper; the package doesn't read it, so it stays empty
    first_value       VARCHAR,        -- [D9] the first value's @value, whatever its type
    first_value_text  VARCHAR         -- [D9] the first value's text
);

CREATE OR REPLACE TABLE staging_device_detail (
    event_id          BIGINT,
    unique_device_id  VARCHAR         -- [D10]
);

CREATE OR REPLACE TABLE staging_medication_detail (
    event_id     BIGINT,
    route_code   VARCHAR,             -- paper
    route_system VARCHAR,             -- [D14] a route code means nothing without its code system
    dose         VARCHAR,             -- paper; as written, because one OMOP table wants a number and another gets text [D14]
    dose_unit    VARCHAR,             -- [D14]
    quantity     VARCHAR              -- [D14] the amount supplied, as written
);

CREATE OR REPLACE TABLE staging_extension (   -- paper; nothing here needed it
    event_id   BIGINT,
    ext_name   VARCHAR,
    ext_value  VARCHAR,
    ext_type   VARCHAR
);

-- Not in the paper: facts that hold for a whole document [D11].
CREATE OR REPLACE TABLE staging_document (
    document_id          INTEGER,
    filename             VARCHAR,
    patient_id           VARCHAR,
    data_partner_id      INTEGER,
    provider_id          BIGINT,      -- set only when the document names exactly one
    visit_occurrence_id  BIGINT       -- set only when the document has exactly one
);
