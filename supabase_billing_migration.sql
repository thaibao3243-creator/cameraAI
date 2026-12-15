-- Migration: Ví tiền, Giao dịch nạp tiền, Gói cước (Tier) & Phân quyền cho Web Portal
-- Hãy chạy file SQL này trong Supabase SQL Editor trước khi test Portal!

-- 1. Bảng Ví người dùng (Wallets)
CREATE TABLE IF NOT EXISTS public.wallets (
    user_id UUID PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE,
    balance BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 2. Bảng Lịch sử giao dịch (Transactions)
CREATE TABLE IF NOT EXISTS public.transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES public.users(id) ON DELETE CASCADE NOT NULL,
    type TEXT CHECK (type IN ('deposit', 'subscription', 'refund')) NOT NULL,
    amount BIGINT NOT NULL,
    status TEXT CHECK (status IN ('pending', 'completed', 'failed')) DEFAULT 'pending' NOT NULL,
    payment_ref TEXT UNIQUE,
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 3. Bảng Đăng ký gói cước (Subscriptions)
CREATE TABLE IF NOT EXISTS public.subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES public.users(id) ON DELETE CASCADE NOT NULL,
    tier TEXT CHECK (tier IN ('free', 'pro', 'enterprise')) NOT NULL,
    price_paid BIGINT NOT NULL DEFAULT 0,
    started_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE,
    is_active BOOLEAN DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_transactions_user_id ON public.transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user_id ON public.subscriptions(user_id);

-- 4. Cấp quyền cho role anon (Supabase REST API) và tắt RLS để khớp cấu hình hiện tại
GRANT SELECT, INSERT, UPDATE, DELETE ON public.users TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.api_keys TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.wallets TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.transactions TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.subscriptions TO anon;

ALTER TABLE public.wallets DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.transactions DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.subscriptions DISABLE ROW LEVEL SECURITY;

-- 5. Khởi tạo ví mặc định cho user test có sẵn
INSERT INTO public.wallets (user_id, balance)
VALUES ('a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11', 500000)
ON CONFLICT (user_id) DO NOTHING;
