CREATE TABLE IF NOT EXISTS stations (
    short_code        TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    uic_code          INTEGER,
    country_code      TEXT,
    latitude          DOUBLE PRECISION,
    longitude         DOUBLE PRECISION,
    passenger_traffic BOOLEAN
);

CREATE TABLE IF NOT EXISTS cause_codes (
    level SMALLINT NOT NULL,
    code  TEXT NOT NULL,
    name  TEXT,
    PRIMARY KEY (level, code)
);

CREATE TABLE IF NOT EXISTS trains (
    departure_date DATE NOT NULL,
    train_number   INTEGER NOT NULL,
    train_type     TEXT,
    train_category TEXT,
    operator       TEXT,
    commuter_line  TEXT,
    cancelled      BOOLEAN,
    PRIMARY KEY (departure_date, train_number)
);

CREATE TABLE IF NOT EXISTS timetable_rows (
    departure_date     DATE NOT NULL,
    train_number       INTEGER NOT NULL,
    row_index          INTEGER NOT NULL,
    station_code       TEXT NOT NULL,
    row_type           TEXT NOT NULL,
    commercial_stop    BOOLEAN,
    cancelled          BOOLEAN,
    scheduled_time     TIMESTAMPTZ,
    actual_time        TIMESTAMPTZ,
    difference_minutes INTEGER,
    PRIMARY KEY (departure_date, train_number, row_index),
    FOREIGN KEY (departure_date, train_number) REFERENCES trains
);

CREATE TABLE IF NOT EXISTS row_causes (
    departure_date DATE NOT NULL,
    train_number   INTEGER NOT NULL,
    row_index      INTEGER NOT NULL,
    cause_index    INTEGER NOT NULL,
    category_code  TEXT,
    detailed_code  TEXT,
    third_code     TEXT,
    PRIMARY KEY (departure_date, train_number, row_index, cause_index),
    FOREIGN KEY (departure_date, train_number, row_index) REFERENCES timetable_rows
);

CREATE INDEX IF NOT EXISTS idx_rows_station_date
    ON timetable_rows (station_code, departure_date);