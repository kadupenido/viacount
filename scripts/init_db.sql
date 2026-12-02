CREATE TABLE IF NOT EXISTS crossing_events (
    id BIGSERIAL PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    camera_id TEXT NOT NULL DEFAULT 'default',
    counting_mode TEXT NOT NULL,
    direction TEXT NOT NULL,
    direction_label TEXT NOT NULL,
    vehicle_class TEXT NOT NULL,
    track_id INTEGER NOT NULL,
    confidence REAL,
    speed_px_s REAL,
    speed_kmh REAL,
    color_label TEXT,
    color_hsv JSONB
);

CREATE INDEX IF NOT EXISTS idx_crossing_camera_time
    ON crossing_events (camera_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_crossing_class_time
    ON crossing_events (vehicle_class, occurred_at);

CREATE TABLE IF NOT EXISTS traffic_samples (
    id BIGSERIAL PRIMARY KEY,
    sampled_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    camera_id TEXT NOT NULL DEFAULT 'default',
    vehicles_in_roi INTEGER NOT NULL DEFAULT 0,
    stopped_in_roi INTEGER NOT NULL DEFAULT 0,
    avg_speed_px_s REAL,
    congestion_level TEXT NOT NULL DEFAULT 'low'
);

CREATE INDEX IF NOT EXISTS idx_samples_camera_time
    ON traffic_samples (camera_id, sampled_at DESC);