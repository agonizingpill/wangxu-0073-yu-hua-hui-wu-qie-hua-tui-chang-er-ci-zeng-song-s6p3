-- 前厅提前结束陈列：按原领用回执把仍可陈列的花束交回领花台，
-- 值班逐束复检后再赠下一家。原回执、原赠单与首次陈列时窗只被引用，不被改写。

-- 接收方的“束数上限”是本次二次赠送的容量约束（原有 stem_limit 仍是枝数/花架容量）。
ALTER TABLE display_promises
    ADD COLUMN IF NOT EXISTS bundle_limit integer CHECK (bundle_limit IS NULL OR bundle_limit > 0);

-- 一笔归还登记 = 一次值班提交（客户端单号即幂等键，同一笔重试原样返回）。
CREATE TABLE return_registrations (
    code text PRIMARY KEY,
    receipt text NOT NULL REFERENCES recipient_pickups(receipt),
    original_offer text NOT NULL REFERENCES donation_offers(code),
    submitted_by text NOT NULL REFERENCES users(username),
    note text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX return_registrations_offer ON return_registrations(original_offer);

-- 逐束复检台账。bundle 为主键：同一物理花束在全系统只能有一笔归还登记，
-- 两班并发提交同一束时只有一个事务能落账（配合按回执的咨询锁与唯一约束）。
CREATE TABLE return_rechecks (
    registration text NOT NULL REFERENCES return_registrations(code),
    bundle text PRIMARY KEY REFERENCES flower_bundles(code),
    receipt text NOT NULL REFERENCES recipient_pickups(receipt),
    recheck_displayable boolean NOT NULL,
    rechecked_at timestamptz NOT NULL,
    checked_by text NOT NULL REFERENCES users(username),
    note text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX return_rechecks_registration ON return_rechecks(registration);
CREATE INDEX return_rechecks_receipt ON return_rechecks(receipt);

-- 再次赠送（转给下一家）单：一笔归还登记至多转出一笔再次赠送。
CREATE TABLE regrants (
    code text PRIMARY KEY,
    registration text NOT NULL UNIQUE REFERENCES return_registrations(code),
    promise text NOT NULL REFERENCES display_promises(code),
    recipient text NOT NULL,
    phase text NOT NULL DEFAULT 'committed'
        CHECK (phase IN ('committed', 'approved', 'handed_over', 'cancelled')),
    bundle_count integer NOT NULL CHECK (bundle_count >= 1),
    min_probability double precision NOT NULL CHECK (min_probability BETWEEN 0 AND 1),
    created_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX regrants_promise ON regrants(promise);

-- 每束新承诺终点的条件可陈列概率（锚定首次视觉确认与原退场时刻，时窗口径不变）。
-- bundle 主键保证同一束不能同时挂在两次赠送里（历史首赠在 reserved_bundles 中已落账）。
CREATE TABLE regrant_bundles (
    regrant text NOT NULL REFERENCES regrants(code),
    bundle text PRIMARY KEY REFERENCES flower_bundles(code),
    registration text NOT NULL REFERENCES return_registrations(code),
    start_hours double precision NOT NULL CHECK (start_hours >= 0),
    end_hours double precision NOT NULL CHECK (end_hours > start_hours),
    probability double precision NOT NULL CHECK (probability BETWEEN 0 AND 1),
    shape double precision NOT NULL CHECK (shape > 0),
    scale_hours double precision NOT NULL CHECK (scale_hours > 0),
    censored_count integer NOT NULL CHECK (censored_count > 0),
    trial_count integer NOT NULL CHECK (trial_count >= 8),
    training_digest text NOT NULL CHECK (length(training_digest) = 64),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX regrant_bundles_regrant ON regrant_bundles(regrant);
