-- Cho phép role anon đọc bảng api_keys để xác thực API key từ Edge/Client
GRANT SELECT ON public.api_keys TO anon;
GRANT SELECT, INSERT ON public.cameras TO anon;
GRANT SELECT, INSERT ON public.webhooks TO anon;
GRANT SELECT, INSERT ON public.events TO anon;
GRANT SELECT ON public.users TO anon;
