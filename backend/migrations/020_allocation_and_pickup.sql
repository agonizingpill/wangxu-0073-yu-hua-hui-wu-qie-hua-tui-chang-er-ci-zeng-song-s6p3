CREATE TABLE donation_offers (
    code text PRIMARY KEY, lot text NOT NULL REFERENCES retired_arrangements(code),
    promise text NOT NULL REFERENCES display_promises(code),
    phase text NOT NULL DEFAULT 'queued' CHECK(phase IN ('queued','scored','reserved','handed_over'))
);
CREATE TABLE offered_bundles (
    offer text NOT NULL REFERENCES donation_offers(code), bundle text NOT NULL REFERENCES flower_bundles(code),
    PRIMARY KEY(offer,bundle)
);
CREATE TABLE residual_display (
    offer text PRIMARY KEY REFERENCES donation_offers(code),
    shape double precision NOT NULL CHECK(shape>0), scale_hours double precision NOT NULL CHECK(scale_hours>0),
    probability double precision NOT NULL CHECK(probability BETWEEN 0 AND 1),
    censored_count integer NOT NULL CHECK(censored_count>0),
    trial_count integer NOT NULL CHECK(trial_count>=8),
    training_digest text NOT NULL CHECK(length(training_digest)=64)
);
CREATE TABLE donation_reservations (
    offer text PRIMARY KEY REFERENCES donation_offers(code),
    promise text NOT NULL UNIQUE REFERENCES display_promises(code),
    slip text NOT NULL UNIQUE, approved_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE reserved_bundles (
    bundle text PRIMARY KEY REFERENCES flower_bundles(code), offer text NOT NULL REFERENCES donation_reservations(offer),
    FOREIGN KEY(offer,bundle) REFERENCES offered_bundles(offer,bundle)
);
CREATE TABLE recipient_pickups (
    offer text PRIMARY KEY REFERENCES donation_reservations(offer),
    actual_pickup timestamptz NOT NULL, receipt text NOT NULL UNIQUE,
    verified_by text NOT NULL REFERENCES users(username)
);
