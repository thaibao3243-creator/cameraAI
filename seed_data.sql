-- Tạo dữ liệu mẫu User và API Key cho Smart-Cam AI
-- Hãy chạy câu lệnh này trên Supabase SQL Editor của bạn:

INSERT INTO users (id, email, hashed_password, tier)
VALUES
('a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11', 'test@smartcam.ai', 'hashed_placeholder', 'free')
ON CONFLICT (email) DO NOTHING;

INSERT INTO api_keys (id, user_id, key_hash, prefix, is_active, daily_quota)
VALUES
(
    'b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
    'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
    -- SHA-256 hash của chuỗi: sc_live_test12345
    'cbb092be6929c9db077625c7a4c224a00785cdb842030ed09740cc7d01f5ac71',
    'sc_live_',
    true,
    200
)
ON CONFLICT (key_hash) DO NOTHING;
