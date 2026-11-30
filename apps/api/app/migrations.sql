-- Applied by the API at startup for existing as well as newly seeded volumes.
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS capacity INTEGER NOT NULL DEFAULT 20;
CREATE UNIQUE INDEX IF NOT EXISTS uq_queue_session_token
  ON queue_entries(session_id, token) WHERE token IS NOT NULL;

-- Ramesh can hear more than one genuine skin option under Rs 500.
INSERT INTO clinics (id, name, specialty, fee_inr, area, services) VALUES
  ('11111111-1111-1111-1111-111111111104', 'Rani Bazar Skin OPD', 'skin', 450, 'Rani Bazar', ARRAY['skin','dermatology']),
  ('11111111-1111-1111-1111-111111111105', 'JNV Skin Clinic', 'skin', 500, 'JNV Colony', ARRAY['skin','dermatology'])
ON CONFLICT (id) DO NOTHING;
INSERT INTO sessions (id, clinic_id, label, mean_consult_minutes, open) VALUES
  ('22222222-2222-2222-2222-222222222204', '11111111-1111-1111-1111-111111111104', 'Morning OPD 11 AM', 12, TRUE),
  ('22222222-2222-2222-2222-222222222205', '11111111-1111-1111-1111-111111111105', 'Morning OPD 11 AM', 12, TRUE)
ON CONFLICT (id) DO NOTHING;

-- Wider demo catalogue: Bikaner + Delhi, eight specialties, fees Rs 100-800.
-- All names are fictional demo data. One clinic has no listed fee ("fee unknown").
INSERT INTO clinics (id, name, specialty, fee_inr, area, city, services) VALUES
  ('11111111-1111-1111-1111-111111111201', 'Kote Gate Family Clinic',         'general',   150,  'Kote Gate',          'Bikaner', ARRAY['general','fever','cough','cold']),
  ('11111111-1111-1111-1111-111111111202', 'Gangashahar Seva OPD',            'general',   100,  'Gangashahar',        'Bikaner', ARRAY['general','fever','cough','cold']),
  ('11111111-1111-1111-1111-111111111203', 'Pawanpuri General Clinic',        'general',   250,  'Pawanpuri',          'Bikaner', ARRAY['general','fever','bp','sugar']),
  ('11111111-1111-1111-1111-111111111204', 'Sadul Ganj Physician Clinic',     'general',   400,  'Sadul Ganj',         'Bikaner', ARRAY['general','fever','bp','sugar']),
  ('11111111-1111-1111-1111-111111111205', 'Gangashahar Skin Point',          'skin',      550,  'Gangashahar',        'Bikaner', ARRAY['skin','dermatology']),
  ('11111111-1111-1111-1111-111111111206', 'Pawanpuri Child Care',            'pediatric', 250,  'Pawanpuri',          'Bikaner', ARRAY['pediatric','child']),
  ('11111111-1111-1111-1111-111111111207', 'Kote Gate Bal Clinic',            'pediatric', 400,  'Kote Gate',          'Bikaner', ARRAY['pediatric','child']),
  ('11111111-1111-1111-1111-111111111208', 'Station Road ENT Centre',         'ent',       350,  'Station Road',       'Bikaner', ARRAY['ent','ear','nose','throat']),
  ('11111111-1111-1111-1111-111111111209', 'Sadul Ganj Kaan Naak Gala Clinic','ent',       250,  'Sadul Ganj',         'Bikaner', ARRAY['ent','ear','nose','throat']),
  ('11111111-1111-1111-1111-111111111210', 'Rani Bazar Netra Clinic',         'eye',       300,  'Rani Bazar',         'Bikaner', ARRAY['eye','vision']),
  ('11111111-1111-1111-1111-111111111211', 'Mukta Prasad Eye OPD',            'eye',       200,  'Mukta Prasad Nagar', 'Bikaner', ARRAY['eye','vision']),
  ('11111111-1111-1111-1111-111111111212', 'JNV Dental Clinic',               'dental',    200,  'JNV Colony',         'Bikaner', ARRAY['dental','teeth']),
  ('11111111-1111-1111-1111-111111111213', 'Station Road Dental Care',        'dental',    350,  'Station Road',       'Bikaner', ARRAY['dental','teeth']),
  ('11111111-1111-1111-1111-111111111214', 'Pawanpuri Mahila Clinic',         'gynae',     400,  'Pawanpuri',          'Bikaner', ARRAY['gynae','women','pregnancy']),
  ('11111111-1111-1111-1111-111111111215', 'Rani Bazar Mahila Swasthya Kendra','gynae',    500,  'Rani Bazar',         'Bikaner', ARRAY['gynae','women','pregnancy']),
  ('11111111-1111-1111-1111-111111111216', 'Sadul Ganj Bone and Joint Clinic','ortho',     450,  'Sadul Ganj',         'Bikaner', ARRAY['ortho','bone','joint']),
  ('11111111-1111-1111-1111-111111111217', 'Gangashahar Ortho OPD',           'ortho',     300,  'Gangashahar',        'Bikaner', ARRAY['ortho','bone','joint']),
  ('11111111-1111-1111-1111-111111111301', 'Lajpat Nagar Family Clinic',      'general',   300,  'Lajpat Nagar',       'Delhi',   ARRAY['general','fever','cough','cold']),
  ('11111111-1111-1111-1111-111111111302', 'Laxmi Nagar Seva Dispensary',     'general',   100,  'Laxmi Nagar',        'Delhi',   ARRAY['general','fever','cough','cold']),
  ('11111111-1111-1111-1111-111111111303', 'Rohini Sector 7 Clinic',          'general',   250,  'Rohini',             'Delhi',   ARRAY['general','fever','bp','sugar']),
  ('11111111-1111-1111-1111-111111111304', 'Dwarka Physician OPD',            'general',   500,  'Dwarka',             'Delhi',   ARRAY['general','fever','bp','sugar']),
  ('11111111-1111-1111-1111-111111111305', 'Dwarka Charitable Clinic',        'general',   NULL, 'Dwarka',             'Delhi',   ARRAY['general','fever']),
  ('11111111-1111-1111-1111-111111111306', 'Karol Bagh Skin Clinic',          'skin',      600,  'Karol Bagh',         'Delhi',   ARRAY['skin','dermatology']),
  ('11111111-1111-1111-1111-111111111307', 'Laxmi Nagar Skin Care',           'skin',      350,  'Laxmi Nagar',        'Delhi',   ARRAY['skin','dermatology']),
  ('11111111-1111-1111-1111-111111111308', 'Saket Dermatology OPD',           'skin',      800,  'Saket',              'Delhi',   ARRAY['skin','dermatology']),
  ('11111111-1111-1111-1111-111111111309', 'Rohini Child Clinic',             'pediatric', 400,  'Rohini',             'Delhi',   ARRAY['pediatric','child']),
  ('11111111-1111-1111-1111-111111111310', 'Janakpuri Bal Chikitsa',          'pediatric', 300,  'Janakpuri',          'Delhi',   ARRAY['pediatric','child']),
  ('11111111-1111-1111-1111-111111111311', 'Chandni Chowk ENT Clinic',        'ent',       250,  'Chandni Chowk',      'Delhi',   ARRAY['ent','ear','nose','throat']),
  ('11111111-1111-1111-1111-111111111312', 'Dwarka ENT Care',                 'ent',       500,  'Dwarka',             'Delhi',   ARRAY['ent','ear','nose','throat']),
  ('11111111-1111-1111-1111-111111111313', 'Karol Bagh Eye OPD',              'eye',       300,  'Karol Bagh',         'Delhi',   ARRAY['eye','vision']),
  ('11111111-1111-1111-1111-111111111314', 'Lajpat Nagar Eye Clinic',         'eye',       450,  'Lajpat Nagar',       'Delhi',   ARRAY['eye','vision']),
  ('11111111-1111-1111-1111-111111111315', 'Laxmi Nagar Dental Clinic',       'dental',    200,  'Laxmi Nagar',        'Delhi',   ARRAY['dental','teeth']),
  ('11111111-1111-1111-1111-111111111316', 'Saket Dental Studio',             'dental',    600,  'Saket',              'Delhi',   ARRAY['dental','teeth']),
  ('11111111-1111-1111-1111-111111111317', 'Janakpuri Mahila Clinic',         'gynae',     500,  'Janakpuri',          'Delhi',   ARRAY['gynae','women','pregnancy']),
  ('11111111-1111-1111-1111-111111111318', 'Rohini Mahila Swasthya OPD',      'gynae',     350,  'Rohini',             'Delhi',   ARRAY['gynae','women','pregnancy']),
  ('11111111-1111-1111-1111-111111111319', 'Lajpat Nagar Ortho Clinic',       'ortho',     600,  'Lajpat Nagar',       'Delhi',   ARRAY['ortho','bone','joint']),
  ('11111111-1111-1111-1111-111111111320', 'Chandni Chowk Haddi Clinic',      'ortho',     300,  'Chandni Chowk',      'Delhi',   ARRAY['ortho','bone','joint'])
ON CONFLICT (id) DO NOTHING;

-- One open OPD session per catalogue clinic (session id shares the clinic id suffix).
INSERT INTO sessions (id, clinic_id, label, mean_consult_minutes, open)
SELECT ('22222222-2222-2222-2222-' || right(c.id::text, 12))::uuid, c.id, 'Morning OPD 10 AM',
       CASE c.specialty WHEN 'dental' THEN 20 WHEN 'eye' THEN 10 WHEN 'general' THEN 10 ELSE 12 END, TRUE
FROM clinics c
WHERE c.id::text LIKE '11111111-1111-1111-1111-1111111112%'
   OR c.id::text LIKE '11111111-1111-1111-1111-1111111113%'
ON CONFLICT (id) DO NOTHING;

-- Keep the Ramesh demo (skin, Rs 500, Bikaner) landing on the clinic with seed walk-ins.
UPDATE clinics SET fee_inr = 550 WHERE id = '11111111-1111-1111-1111-111111111205' AND fee_inr = 300;
