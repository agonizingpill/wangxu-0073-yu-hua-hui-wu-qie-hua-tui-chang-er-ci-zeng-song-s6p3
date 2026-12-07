CREATE TABLE retired_arrangements (
    code text PRIMARY KEY, venue text NOT NULL,
    variety text NOT NULL CHECK(variety IN ('gerbera','carnation')),
    keeping text NOT NULL CHECK(keeping IN ('cool','room')),
    cleared_at timestamptz NOT NULL
);
CREATE TABLE flower_bundles (
    code text PRIMARY KEY, lot text NOT NULL REFERENCES retired_arrangements(code),
    stems integer NOT NULL CHECK(stems>0), displayable boolean NOT NULL,
    assessed_at timestamptz NOT NULL, checked_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE display_promises (
    code text PRIMARY KEY, recipient text NOT NULL, display_space text NOT NULL,
    pickup_at timestamptz NOT NULL, display_until timestamptz NOT NULL CHECK(display_until>pickup_at),
    stem_limit integer NOT NULL CHECK(stem_limit>0)
);
CREATE TABLE appearance_trials (
    ref text PRIMARY KEY, variety text NOT NULL CHECK(variety IN ('gerbera','carnation')),
    keeping text NOT NULL CHECK(keeping IN ('cool','room')),
    duration_hours double precision NOT NULL CHECK(duration_hours>0),
    lost_display boolean NOT NULL
);
