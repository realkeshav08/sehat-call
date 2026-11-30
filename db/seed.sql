-- SEHAT CALL seed — synthetic Bikaner clinics only

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE clinics (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  specialty TEXT NOT NULL,
  fee_inr INTEGER,
  area TEXT NOT NULL,
  city TEXT NOT NULL DEFAULT 'Bikaner',
  services TEXT[] NOT NULL DEFAULT '{}',
  active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  clinic_id UUID NOT NULL REFERENCES clinics(id),
  label TEXT NOT NULL,
  mean_consult_minutes INTEGER NOT NULL DEFAULT 12,
  capacity INTEGER NOT NULL DEFAULT 20 CHECK (capacity > 0),
  open BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE callers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone TEXT NOT NULL UNIQUE,
  consent_store BOOLEAN NOT NULL DEFAULT FALSE,
  consent_feedback BOOLEAN NOT NULL DEFAULT FALSE,
  language TEXT NOT NULL DEFAULT 'hi',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE intake (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  caller_id UUID NOT NULL REFERENCES callers(id),
  booking_id UUID,
  crux JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE bookings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  caller_id UUID REFERENCES callers(id),
  clinic_id UUID REFERENCES clinics(id),
  session_id UUID REFERENCES sessions(id),
  phone TEXT NOT NULL,
  language TEXT NOT NULL DEFAULT 'hi',
  state TEXT NOT NULL DEFAULT 'pending'
    CHECK (state IN (
      'pending', 'confirmed', 'expired', 'cancelled',
      'disconnected', 'completed'
    )),
  source TEXT NOT NULL DEFAULT 'phone'
    CHECK (source IN ('phone', 'walkin')),
  idempotency_key TEXT UNIQUE,
  soft_hold_until TIMESTAMPTZ,
  token INTEGER,
  wait_minutes_low INTEGER,
  wait_minutes_high INTEGER,
  intake_crux JSONB NOT NULL DEFAULT '{}',
  disconnect_reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE queue_entries (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES sessions(id),
  booking_id UUID REFERENCES bookings(id),
  source TEXT NOT NULL CHECK (source IN ('phone', 'walkin')),
  display_name TEXT NOT NULL,
  phone TEXT,
  token INTEGER,
  state TEXT NOT NULL DEFAULT 'waiting'
    CHECK (state IN ('soft_hold', 'waiting', 'in_consult', 'done', 'released')),
  position INTEGER,
  intake_crux JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE feedback (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_id UUID NOT NULL REFERENCES bookings(id),
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'completed', 'skipped', 'declined', 'no_answer')),
  rating INTEGER,
  note TEXT,
  scheduled_for TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE history_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  caller_id UUID REFERENCES callers(id),
  phone TEXT NOT NULL,
  booking_id UUID REFERENCES bookings(id),
  event_type TEXT NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_bookings_phone ON bookings(phone);
CREATE INDEX idx_bookings_state ON bookings(state);
CREATE INDEX idx_queue_session ON queue_entries(session_id, state);
CREATE UNIQUE INDEX uq_queue_session_token ON queue_entries(session_id, token) WHERE token IS NOT NULL;
CREATE INDEX idx_history_phone ON history_events(phone);

-- Seed clinics
INSERT INTO clinics (id, name, specialty, fee_inr, area, services) VALUES
  ('11111111-1111-1111-1111-111111111101', 'Skin Care Clinic Bikaner', 'skin', 400, 'Rani Bazar', ARRAY['skin','dermatology']),
  ('11111111-1111-1111-1111-111111111102', 'General OPD Sehat Center', 'general', 300, 'Station Road', ARRAY['general','fever','cough']),
  ('11111111-1111-1111-1111-111111111103', 'Bal Chikitsa Pediatric Clinic', 'pediatric', 350, 'JNV Colony', ARRAY['pediatric','child']);

-- One open session at skin clinic (demo default)
INSERT INTO sessions (id, clinic_id, label, mean_consult_minutes, open) VALUES
  ('22222222-2222-2222-2222-222222222201', '11111111-1111-1111-1111-111111111101', 'Morning OPD 11 AM', 12, TRUE);

-- Open sessions for other clinics too
INSERT INTO sessions (id, clinic_id, label, mean_consult_minutes, open) VALUES
  ('22222222-2222-2222-2222-222222222202', '11111111-1111-1111-1111-111111111102', 'Morning OPD 11 AM', 10, TRUE),
  ('22222222-2222-2222-2222-222222222203', '11111111-1111-1111-1111-111111111103', 'Morning OPD 11 AM', 15, TRUE);

-- Seed a few walk-ins already in skin queue (demo realism)
INSERT INTO queue_entries (session_id, source, display_name, token, state, position, intake_crux) VALUES
  ('22222222-2222-2222-2222-222222222201', 'walkin', 'Walk-in A', 1, 'waiting', 1, '{"note":"seed walk-in"}'),
  ('22222222-2222-2222-2222-222222222201', 'walkin', 'Walk-in B', 2, 'waiting', 2, '{"note":"seed walk-in"}'),
  ('22222222-2222-2222-2222-222222222201', 'walkin', 'Walk-in C', 3, 'waiting', 3, '{"note":"seed walk-in"}'),
  ('22222222-2222-2222-2222-222222222201', 'walkin', 'Walk-in D', 4, 'waiting', 4, '{"note":"seed walk-in"}');
