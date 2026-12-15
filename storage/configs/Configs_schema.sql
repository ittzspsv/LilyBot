CREATE TABLE IF NOT EXISTS "globals" (`key` TEXT, `value` TEXT);
CREATE TABLE IF NOT EXISTS "data" (`guild_id` INTEGER PRIMARY KEY UNIQUE, prefix TEXT);
CREATE TABLE sqlite_sequence(name,seq);
CREATE TABLE IF NOT EXISTS "permissions" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER REFERENCES data(guild_id),
    role_id INTEGER,
    command TEXT,
    UNIQUE(guild_id, role_id, command)
);
CREATE TABLE IF NOT EXISTS "guild_channels" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER REFERENCES data(guild_id),
    channel_type TEXT,
    channel_id INTEGER,
    UNIQUE(guild_id, channel_type, channel_id)
);
CREATE TABLE IF NOT EXISTS "ticket_views" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    guild_id INTEGER NOT NULL REFERENCES data(guild_id),
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    config_json TEXT NOT NULL,

    UNIQUE(guild_id, channel_id, message_id)
);
CREATE TABLE IF NOT EXISTS "updates" (`next_day_update` TEXT, `next_week_update` TEXT, `next_month_update` TEXT, next_day_quota_update TEXT, next_week_quota_update TEXT, next_month_quota_update TEXT);
CREATE TABLE IF NOT EXISTS "staff_quota" (
    quota_id INTEGER PRIMARY KEY AUTOINCREMENT,

    guild_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,

    min_msg INTEGER,
    min_ms INTEGER,

    on_quota_passed TEXT,
    on_quota_failed TEXT,
    check_by TEXT,

    FOREIGN KEY (guild_id)
        REFERENCES data(guild_id),

    FOREIGN KEY (guild_id, role_id)
        REFERENCES roles(guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS "members" (
    member_id INTEGER,
    guild_id INTEGER, avatar_url TEXT, `name` TEXT, timezone TEXT, prefix TEXT,
    PRIMARY KEY (member_id, guild_id),
    FOREIGN KEY (guild_id) REFERENCES data(guild_id)
);
CREATE TABLE IF NOT EXISTS "staff_roles" (
    staff_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    role_id  INTEGER NOT NULL,

    PRIMARY KEY (staff_id, guild_id, role_id),

    FOREIGN KEY (staff_id, guild_id)
        REFERENCES staffs(staff_id, guild_id),

    FOREIGN KEY (guild_id, role_id)
        REFERENCES roles(guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS "leaves" (
    leave_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id   INTEGER NOT NULL,
    guild_id   INTEGER NOT NULL,
    reason     TEXT,
    days       INTEGER,
    issued_by  INTEGER, `started_on` TEXT, `ended_on` TEXT,

    FOREIGN KEY (issued_by, guild_id)
        REFERENCES staffs(staff_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "rank_updates" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    staff_id    INTEGER NOT NULL,
    updated_by  INTEGER NOT NULL,
    old_role_id INTEGER,
    new_role_id INTEGER,
    update_type TEXT CHECK(update_type IN ('promotion', 'demotion')),
    reason      TEXT,
    timestamp   TEXT DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (guild_id)
        REFERENCES data(guild_id),

    FOREIGN KEY (staff_id, guild_id)
        REFERENCES staffs(staff_id, guild_id),

    FOREIGN KEY (updated_by, guild_id)
        REFERENCES staffs(staff_id, guild_id),

    FOREIGN KEY (guild_id, old_role_id)
        REFERENCES roles(guild_id, role_id),

    FOREIGN KEY (guild_id, new_role_id)
        REFERENCES roles(guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS "strikes" (
    strike_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    issued_by_id INTEGER NOT NULL,
    issued_to_id INTEGER NOT NULL,
    reason      TEXT,
    date        TEXT, `expiry_date` TEXT, `type` TEXT,

    FOREIGN KEY (issued_by_id, guild_id)
        REFERENCES staffs(staff_id, guild_id),

    FOREIGN KEY (issued_to_id, guild_id)
        REFERENCES staffs(staff_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "messages" (
    "member_id"        INTEGER NOT NULL,
    guild_id        INTEGER NOT NULL,
    daily_messages  INTEGER DEFAULT 0,
    weekly_messages INTEGER DEFAULT 0,
    monthly_messages INTEGER DEFAULT 0,
    total_messages  INTEGER DEFAULT 0, total_xp INTEGER DEFAULT 0,

    PRIMARY KEY ("member_id", guild_id),

    FOREIGN KEY ("member_id", guild_id)
        REFERENCES members(member_id, guild_id),

    FOREIGN KEY (guild_id)
        REFERENCES data(guild_id)
);
CREATE TABLE IF NOT EXISTS "ticket_logs" (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,

    guild_id             INTEGER NOT NULL
                             REFERENCES data(guild_id),

    opened_user_id       INTEGER NOT NULL,
    staff_handled        INTEGER,

    reason               TEXT,
    ticket_type          TEXT,
    timestamp            TEXT,
    transcripts_reference INTEGER, logs_channel_id INTEGER,

    FOREIGN KEY (opened_user_id, guild_id)
        REFERENCES members(member_id, guild_id),

    FOREIGN KEY (staff_handled, guild_id)
        REFERENCES staffs(staff_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "staffs" (
    staff_id        INTEGER NOT NULL,
    guild_id        INTEGER NOT NULL,
    name            TEXT    NOT NULL,
    joined_on       TEXT,
    on_loa          INTEGER DEFAULT 0,
    retired         INTEGER DEFAULT 0,
    responsibility  TEXT,
    avatar_url      TEXT, stale INTEGER DEFAULT 0,

    PRIMARY KEY (staff_id, guild_id),

    FOREIGN KEY (staff_id, guild_id)
        REFERENCES members(member_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "modlogs" (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id       INTEGER NOT NULL
                       REFERENCES data(guild_id),
    moderator_id   INTEGER NOT NULL,
    target_user_id INTEGER NOT NULL,
    mod_type       TEXT,
    reason         TEXT,
    timestamp      TEXT, deleted INTEGER DEFAULT 0, metadata JSON
NOT NULL
DEFAULT '{}',

    FOREIGN KEY (moderator_id, guild_id)
        REFERENCES staffs(staff_id, guild_id),

    FOREIGN KEY (target_user_id, guild_id)
        REFERENCES members(member_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "mod_logs_queue" (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id       INTEGER NOT NULL
                       REFERENCES data(guild_id),
    moderator_id   INTEGER NOT NULL,
    target_user_id INTEGER NOT NULL,
    mod_type       TEXT,
    reason         TEXT,
    timestamp      TEXT,
    message_source TEXT,

    FOREIGN KEY (moderator_id, guild_id)
        REFERENCES staffs(staff_id, guild_id),

    FOREIGN KEY (target_user_id, guild_id)
        REFERENCES members(member_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "proofs" (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id         INTEGER NOT NULL
                        REFERENCES modlogs(id),
    proof_reference INTEGER,
    author          INTEGER NOT NULL,
    guild_id        INTEGER NOT NULL,

    FOREIGN KEY (author, guild_id)
        REFERENCES staffs(staff_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "staff_ranks" (
    role_id INTEGER,
    guild_id INTEGER,
    priority INTEGER,
    PRIMARY KEY (guild_id, role_id),
    FOREIGN KEY (guild_id) REFERENCES data(guild_id),
    FOREIGN KEY (guild_id, role_id) REFERENCES roles(guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS "botlogs" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    guild_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL,

    timestamp TEXT,
    log TEXT,

    FOREIGN KEY (guild_id)
        REFERENCES data(guild_id),

    FOREIGN KEY (member_id, guild_id)
        REFERENCES members(member_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "tickets" (
    ticket_id INTEGER PRIMARY KEY,

    guild_id INTEGER NOT NULL
        REFERENCES data(guild_id),

    opened_user_id INTEGER NOT NULL,
    claimer_user_id INTEGER,

    submission_json TEXT,
    ticket_type TEXT,

    log_channel_id INTEGER,
    message_id INTEGER, ticket_details_message_id INTEGER,

    FOREIGN KEY (opened_user_id, guild_id)
        REFERENCES members(member_id, guild_id),

    FOREIGN KEY (claimer_user_id, guild_id)
        REFERENCES members(member_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "role_assignments" (
    guild_id INTEGER,
    role_id INTEGER,
    target_role_id INTEGER,

    PRIMARY KEY (guild_id, role_id, target_role_id),

    FOREIGN KEY (guild_id, role_id)
        REFERENCES roles(guild_id, role_id)
        ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS "roles" (
    guild_id INTEGER REFERENCES data(guild_id),
    role_id INTEGER, `role_name` TEXT,
    ban_limit INTEGER,
    ban_queue INTEGER,
    assignment_scope TEXT CHECK(assignment_scope IN ('all', 'specific', 'except', 'none')),
    role_type TEXT,

    PRIMARY KEY (guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS "leaves_pending" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id INTEGER,
    guild_id INTEGER,
    message_id INTEGER,
    reason TEXT,
    days TEXT,

    FOREIGN KEY (staff_id, guild_id)
        REFERENCES staffs(staff_id, guild_id)
);
CREATE TABLE `guild_webhooks` (`id` INTEGER PRIMARY KEY AUTOINCREMENT, `guild_id` INTEGER REFERENCES `data`(`guild_id`), `channel_type` TEXT, `webhook_url` TEXT);
CREATE TABLE roles_customize (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id INTEGER NOT NULL,
                guild_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,

                UNIQUE (member_id, guild_id, role_id),

                FOREIGN KEY (member_id, guild_id)
                    REFERENCES members(member_id, guild_id)
            );
CREATE TABLE guild_connections (
                primary_guild_id INTEGER REFERENCES data(guild_id) ON DELETE CASCADE,
                secondary_guild_id INTEGER REFERENCES data(guild_id) ON DELETE CASCADE,

                PRIMARY KEY (primary_guild_id, secondary_guild_id),

                CHECK (primary_guild_id != secondary_guild_id)
            );
CREATE TABLE acronyms (
                member_id INTEGER NOT NULL,
                guild_id INTEGER NOT NULL,
                acronyms TEXT NOT NULL DEFAULT '{}',

                PRIMARY KEY (member_id, guild_id),

                FOREIGN KEY (member_id, guild_id)
                    REFERENCES members(member_id, guild_id)
            );
CREATE TABLE application (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER REFERENCES data(guild_id),
    name TEXT,
    description TEXT,
    active INTEGER,
    current_wave INTEGER DEFAULT 0,
    submission_forum_id INTEGER
, submit_btn_label TEXT DEFAULT 'Submit');
CREATE TABLE application_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER REFERENCES data(guild_id),
    name TEXT,
    description TEXT
);
CREATE TABLE application_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER REFERENCES data(guild_id),
    label TEXT,
    description TEXT,
    placeholder TEXT,
    min_length INTEGER,
    max_length INTEGER,
    type TEXT,
    metadata TEXT
);
CREATE TABLE application_group_assignments (
    guild_id INTEGER NOT NULL REFERENCES data(guild_id),
    application_id INTEGER NOT NULL REFERENCES application(id),
    group_id INTEGER NOT NULL REFERENCES application_groups(id),
    position INTEGER NOT NULL,
    PRIMARY KEY (application_id, group_id)
);
CREATE TABLE application_submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    application_id INTEGER NOT NULL REFERENCES application(id),
    member_id INTEGER NOT NULL,
    wave INTEGER,
    submitted_at TEXT NOT NULL DEFAULT (datetime('now')),
    status TEXT DEFAULT 'in_progress',
    verification_status TEXT DEFAULT 'pending', submission_thread_reference INTEGER,
    FOREIGN KEY (member_id, guild_id)
        REFERENCES members(member_id, guild_id),
    UNIQUE(guild_id, application_id, member_id, wave)
);
CREATE TABLE application_submission_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id INTEGER NOT NULL
        REFERENCES application_submissions(id) ON DELETE CASCADE,
    group_id INTEGER REFERENCES application_groups(id),
    question_id INTEGER NOT NULL
        REFERENCES application_questions(id),
    answer_value TEXT,
    UNIQUE (submission_id, question_id)
);
CREATE TABLE application_views (
    guild_id INTEGER REFERENCES data(guild_id),
    channel_id INTEGER NOT NULL,
    application_id INTEGER REFERENCES application(id),
    message_id INTEGER NOT NULL
);
CREATE TABLE application_group_questions (
        guild_id INTEGER NOT NULL REFERENCES data(guild_id),
        group_id INTEGER NOT NULL REFERENCES application_groups(id),
        question_id INTEGER NOT NULL REFERENCES application_questions(id),
        position INTEGER NOT NULL,
        PRIMARY KEY (group_id, question_id)
    );
CREATE TABLE application_blocked_users (
      guild_id INTEGER NOT NULL,
      member_id INTEGER NOT NULL,
      reason TEXT,
      blocked_by INTEGER,
      blocked_at TEXT NOT NULL DEFAULT (datetime('now')),
  
      PRIMARY KEY (guild_id, member_id),
  
      FOREIGN KEY (member_id, guild_id)
          REFERENCES members(member_id, guild_id)
          ON DELETE CASCADE
  );
CREATE TABLE mod_appeal (case_id INTEGER REFERENCES modlogs(id), status TEXT, appeal_thread INTEGER, thread_id INTEGER);
CREATE TABLE mod_appeal_forum (guild_id INTEGER UNIQUE REFERENCES data(guild_id), config TEXT);
CREATE UNIQUE INDEX idx_guild_webhooks_guild_channel
    ON guild_webhooks (guild_id, channel_type)
    ;
CREATE TABLE afk (
      member_id INTEGER,
      guild_id INTEGER,
      timestamp TEXT,
      display_name TEXT,
      reason TEXT,
      PRIMARY KEY (member_id, guild_id),
      FOREIGN KEY (member_id, guild_id) REFERENCES members(member_id, guild_id)
  );
CREATE TABLE apscheduler_jobs (
	id VARCHAR(191) NOT NULL, 
	next_run_time FLOAT, 
	job_state BLOB NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_apscheduler_jobs_next_run_time ON apscheduler_jobs (next_run_time);
CREATE TABLE xp_boosts (
    guild_id   INTEGER NOT NULL,
    role_id    INTEGER NOT NULL,
    multiplier REAL NOT NULL,
    PRIMARY KEY (guild_id, role_id),
    FOREIGN KEY (guild_id) REFERENCES data(guild_id)
);
CREATE TABLE leveling (
    id INTEGER PRIMARY KEY,
    guild_id INTEGER NOT NULL REFERENCES data(guild_id),
    role_id INTEGER NOT NULL,
    level INTEGER NOT NULL CHECK (level >= 1),

    UNIQUE (guild_id, role_id)
);
CREATE TABLE tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    content TEXT,
    created_by INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE ticket_view_settings (
    view_id INTEGER PRIMARY KEY
        REFERENCES ticket_views(id) ON DELETE CASCADE,
    spawn_channel_id INTEGER,
    logging_channel_id INTEGER,
    ticket_type TEXT
);
CREATE TABLE ticket_view_panel (
    view_id INTEGER PRIMARY KEY
        REFERENCES ticket_views(id) ON DELETE CASCADE,
    title TEXT,
    description TEXT,
    footer_text TEXT,
    thumbnail_url TEXT
);
CREATE TABLE ticket_view_staff_roles (
    view_id INTEGER NOT NULL
        REFERENCES ticket_views(id) ON DELETE CASCADE,
    role_id INTEGER NOT NULL,
    PRIMARY KEY (view_id, role_id)
);
CREATE TABLE ticket_view_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    view_id INTEGER NOT NULL
        REFERENCES ticket_views(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    label TEXT NOT NULL,
    description TEXT,
    emoji TEXT,
    channel_id INTEGER,
    channel_emoji TEXT,
    ticket_base_name TEXT NOT NULL,
    fields_json TEXT NOT NULL DEFAULT '[]'
        CHECK (
            json_valid(fields_json)
            AND json_type(fields_json) = 'array'
        ), `configs` INTEGER DEFAULT 0,
    UNIQUE (view_id, position),
    UNIQUE (view_id, ticket_base_name)
);
CREATE TABLE ticket_view_type_ping_roles (
    type_id INTEGER NOT NULL
        REFERENCES ticket_view_types(id) ON DELETE CASCADE,
    role_id INTEGER NOT NULL,
    PRIMARY KEY (type_id, role_id)
);
CREATE INDEX idx_ticket_view_types_view
ON ticket_view_types(view_id);
CREATE TABLE staff_quota_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,

        quota_id INTEGER NOT NULL
            REFERENCES staff_quota(quota_id)
            ON DELETE CASCADE,

        staff_id INTEGER NOT NULL,
        guild_id INTEGER NOT NULL,

        status TEXT NOT NULL
            CHECK (status IN ('pass', 'fail')),

        timestamp TEXT NOT NULL,

        FOREIGN KEY (guild_id, staff_id)
            REFERENCES members(guild_id, member_id)
    );
CREATE TABLE `message_template` (`guild_id` INTEGER REFERENCES `data`(`guild_id`), `name` TEXT UNIQUE, `template` TEXT);
CREATE TABLE IF NOT EXISTS "blocked_users" (
    guild_id   INTEGER NOT NULL,
    member_id  INTEGER NOT NULL,
    blocked_by INTEGER NOT NULL,
    reason     TEXT,
    type       TEXT    NOT NULL,
    blocked_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (guild_id, member_id, type),

    FOREIGN KEY (member_id, guild_id)
        REFERENCES members(member_id, guild_id),

    FOREIGN KEY (blocked_by, guild_id)
        REFERENCES members(member_id, guild_id)
);
CREATE TABLE IF NOT EXISTS "persistent_view" (
    `guild_id` INTEGER NOT NULL,
    `member_id` INTEGER NOT NULL,
    `type` TEXT DEFAULT 'default',
    `config` TEXT,
    `channel_id` INTEGER,
    `message_id` INTEGER,
    `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (`guild_id`, `member_id`, `type`),

    FOREIGN KEY (`guild_id`, `member_id`)
        REFERENCES `members` (`guild_id`, `member_id`),

    CHECK (`config` IS NULL OR json_valid(`config`))
);
CREATE TRIGGER trg_application_close_stash
AFTER UPDATE OF active ON application
WHEN OLD.active = 1 AND NEW.active = 0
BEGIN
    INSERT INTO application_stash (
        guild_id, application_id, application_name,
        submission_id, member_id, wave,
        group_id, group_name, group_position,
        question_id, question_label, question_type, question_position,
        answer_value
    )
    SELECT
        s.guild_id, s.application_id, NEW.name,
        s.id, s.member_id, s.wave,
        ans.group_id, g.name, ga.position,
        ans.question_id, q.label, q.type, gq.position,
        ans.answer_value
    FROM application_submissions s
    JOIN application_submission_answers ans ON ans.submission_id = s.id
    LEFT JOIN application_questions q ON q.id = ans.question_id
    LEFT JOIN application_groups g ON g.id = ans.group_id
    LEFT JOIN application_group_assignments ga
           ON ga.application_id = s.application_id AND ga.group_id = ans.group_id
    LEFT JOIN application_group_questions gq
           ON gq.group_id = ans.group_id AND gq.question_id = ans.question_id
    WHERE s.application_id = NEW.id
    ON CONFLICT (submission_id, question_id)
    DO UPDATE SET answer_value = excluded.answer_value;

    DELETE FROM application_submission_answers
    WHERE submission_id IN (
              SELECT id FROM application_submissions WHERE application_id = NEW.id
          )
      AND EXISTS (
              SELECT 1 FROM application_stash st
              WHERE st.submission_id = application_submission_answers.submission_id
                AND st.question_id   = application_submission_answers.question_id
          );
END;
CREATE TABLE application_stash (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,

    guild_id          INTEGER NOT NULL,
    application_id    INTEGER NOT NULL,
    application_name  TEXT,

    submission_id     INTEGER NOT NULL,
    member_id         INTEGER NOT NULL,
    wave              INTEGER,

    group_id          INTEGER,
    group_name        TEXT,
    group_position    INTEGER,

    question_id       INTEGER NOT NULL,
    question_label    TEXT,
    question_type     TEXT,
    question_position INTEGER,

    answer_value      TEXT,
    stashed_at        TEXT NOT NULL DEFAULT (datetime('now')),

    UNIQUE (submission_id, question_id)
);
