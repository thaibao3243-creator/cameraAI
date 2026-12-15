-- Kịch bản phân quyền RLS/GRANT cho Supabase (Chạy trong SQL Editor)
-- Yêu cầu: Đảm bảo các bảng cho phép API Key truy cập qua REST API (anon role)

-- 1. Cấp quyền SELECT trên api_keys và users để xác thực
GRANT SELECT ON public.api_keys TO anon;
GRANT SELECT ON public.users TO anon;

-- 2. Cấp quyền cho phép thao tác bảng cameras, webhooks, events
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cameras TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.webhooks TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.events TO anon;

-- 3. (Tuỳ chọn) Bật hoặc cấu hình RLS nếu muốn bảo mật nâng cao.
-- Nếu không dùng RLS phức tạp, đảm bảo các bảng mở quyền cho anon role.
ALTER TABLE public.api_keys DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.cameras DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.events DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.webhooks DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.users DISABLE ROW LEVEL SECURITY;
